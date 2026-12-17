// fab-test's Fabric App helper. Reads {"files": [absolute paths]} as JSON on
// stdin and writes {"version": 1, "files": {path: result}} as JSON on stdout.
// A result is {"functions": [{"line", "complexity"}], "auth": [fact]} or
// {"error": "..."}. Auth facts are what the AUTH rules judge (fab-test decides
// which fire): {"kind", "line", ...} with kind one of
//   local-dev  an import of @microsoft/rayfin-local-dev: module, how
//              (static|type|dynamic|require), dev_guarded
//   auth-import  an import of @microsoft/rayfin-auth*: module
//   gate       a JSX element named like a sign-in gate: name
//   sign-in    an ensureSignedInWithFabric() call: where (top-level|effect|function)
//   call       a call to a superseded API: name
//   env        an import.meta.env.VITE_RAYFIN_* or VITE_FABRIC_* read: name, in_resolve
//   graphql-fetch  a fetch() whose literal URL has a /graphql path
//
// It reads each file as text and parses it; it never imports, requires or
// runs project code (Fabric App Static Analysis epic, decision 4).
//
// Complexity is computed exactly as `aidd churn` 3.1.0 computes it
// (lib/file-metrics-collector.js): tsmetrics-core over TypeScript 4.9.5, and a
// function's score is its own node plus every non-visible descendant. A
// file's churn score is the maximum over its functions, or 1 with none.

import { readFileSync } from "node:fs";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { MetricsConfiguration, MetricsParser } = require("tsmetrics-core");
const ts = require("typescript");

const SCRIPT_TARGET_LATEST = 99; // ts.ScriptTarget.Latest, as aidd passes it

const own = (node) =>
  (node.complexity ?? 0) +
  (node.children ?? []).filter((child) => !child.visible).reduce((sum, child) => sum + own(child), 0);

const functions = (node, found = []) => {
  if (node.visible) found.push({ line: node.line, complexity: own(node) });
  for (const child of node.children ?? []) functions(child, found);
  return found;
};

const LOCAL_DEV = "@microsoft/rayfin-local-dev";
const AUTH_MODULE = /^@microsoft\/rayfin-auth(?:[-/]|$)/;
const SUPERSEDED = new Set(["onAuthStateChange", "findByPk", "getToken", "getSecret"]);
const EFFECTS = new Set(["useEffect", "useLayoutEffect"]);
const ENV_NAME = /^VITE_(?:RAYFIN|FABRIC)_/;
const GATE = /(?:Gate|Guard)$|^(?:RequireAuth|ProtectedRoute|PrivateRoute)$/;
const GRAPHQL = /\/graphql(?:[/?#]|$)/i;
const FETCH_HOSTS = new Set(["window", "globalThis", "self"]);

const unwrap = (node) => (ts.isParenthesizedExpression(node) ? unwrap(node.expression) : node);

const calleeName = (call) => {
  const callee = unwrap(call.expression);
  if (ts.isIdentifier(callee)) return callee.text;
  if (ts.isPropertyAccessExpression(callee)) return callee.name.text;
  return "";
};

const isEnv = (node) => ts.isPropertyAccessExpression(node) && node.name.text === "env" &&
  ts.isMetaProperty(node.expression) && node.expression.name.text === "meta";

// import.meta.env.DEV, alone or as one side of &&.
const isDevFlag = (node) => {
  node = unwrap(node);
  if (ts.isBinaryExpression(node) && node.operatorToken.kind === ts.SyntaxKind.AmpersandAmpersandToken)
    return isDevFlag(node.left) || isDevFlag(node.right);
  return ts.isPropertyAccessExpression(node) && node.name.text === "DEV" && isEnv(node.expression);
};

// Inside the true branch of `if (import.meta.env.DEV)`, `DEV ? … : …` or `DEV && …`.
const devGuarded = (node) => {
  for (let child = node, parent = node.parent; parent; child = parent, parent = parent.parent) {
    if (ts.isIfStatement(parent) && child === parent.thenStatement && isDevFlag(parent.expression)) return true;
    if (ts.isConditionalExpression(parent) && child === parent.whenTrue && isDevFlag(parent.condition)) return true;
    if (ts.isBinaryExpression(parent) && child === parent.right &&
        parent.operatorToken.kind === ts.SyntaxKind.AmpersandAmpersandToken && isDevFlag(parent.left)) return true;
  }
  return false;
};

const signInWhere = (node) => {
  let inFunction = false;
  for (let parent = node.parent; parent; parent = parent.parent) {
    if (!ts.isFunctionLike(parent)) continue;
    inFunction = true;
    const call = parent.parent;
    if (call && ts.isCallExpression(call) && call.arguments[0] === parent && EFFECTS.has(calleeName(call)))
      return "effect";
  }
  return inFunction ? "function" : "top-level";
};

const inResolve = (node) => {
  for (let child = node, parent = node.parent; parent; child = parent, parent = parent.parent)
    if (ts.isCallExpression(parent) && child !== parent.expression && calleeName(parent) === "resolveRayfinConfig")
      return true;
  return false;
};

const literalText = (node) => {
  if (!node) return null;
  if (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) return node.text;
  if (ts.isTemplateExpression(node)) return node.head.text + node.templateSpans.map((s) => s.literal.text).join("");
  return null;
};

const isFetch = (call) => {
  const callee = unwrap(call.expression);
  if (ts.isIdentifier(callee)) return callee.text === "fetch";
  return ts.isPropertyAccessExpression(callee) && callee.name.text === "fetch" &&
    ts.isIdentifier(callee.expression) && FETCH_HOSTS.has(callee.expression.text);
};

const authFacts = (file, text) => {
  const source = ts.createSourceFile(file, text, ts.ScriptTarget.Latest, true);
  const facts = [];
  const add = (node, fact) =>
    facts.push({ ...fact, line: source.getLineAndCharacterOfPosition(node.getStart(source)).line + 1 });
  const imported = (node, module, how) => {
    if (module === LOCAL_DEV || module.startsWith(`${LOCAL_DEV}/`))
      add(node, { kind: "local-dev", module, how, dev_guarded: how === "dynamic" || how === "require"
        ? devGuarded(node) : false });
    else if (AUTH_MODULE.test(module)) add(node, { kind: "auth-import", module });
  };
  const visit = (node) => {
    if ((ts.isImportDeclaration(node) || ts.isExportDeclaration(node)) && node.moduleSpecifier &&
        ts.isStringLiteral(node.moduleSpecifier)) {
      const typeOnly = ts.isImportDeclaration(node) ? node.importClause?.isTypeOnly : node.isTypeOnly;
      imported(node, node.moduleSpecifier.text, typeOnly ? "type" : "static");
    } else if (ts.isCallExpression(node)) {
      const first = literalText(node.arguments[0]);
      const name = calleeName(node);
      if (node.expression.kind === ts.SyntaxKind.ImportKeyword && first !== null) imported(node, first, "dynamic");
      else if (ts.isIdentifier(node.expression) && name === "require" && first !== null)
        imported(node, first, "require");
      else if (name === "ensureSignedInWithFabric") add(node, { kind: "sign-in", where: signInWhere(node) });
      else if (SUPERSEDED.has(name)) add(node, { kind: "call", name });
      else if (isFetch(node) && first !== null && GRAPHQL.test(first)) {
        add(node, { kind: "graphql-fetch" });
      }
    } else if (ts.isPropertyAccessExpression(node) && isEnv(node.expression) && ENV_NAME.test(node.name.text)) {
      add(node, { kind: "env", name: node.name.text, in_resolve: inResolve(node) });
    } else if (ts.isElementAccessExpression(node) && isEnv(node.expression) &&
               ENV_NAME.test(literalText(node.argumentExpression) ?? "")) {
      add(node, { kind: "env", name: literalText(node.argumentExpression), in_resolve: inResolve(node) });
    } else if (ts.isJsxOpeningElement(node) || ts.isJsxSelfClosingElement(node)) {
      const name = node.tagName.getText(source).split(".").pop();
      if (GATE.test(name)) add(node, { kind: "gate", name });
    }
    ts.forEachChild(node, visit);
  };
  visit(source);
  return facts;
};

const measure = (file) => {
  try {
    const text = readFileSync(file, "utf8");
    const result = MetricsParser.getMetricsFromText(file, text, MetricsConfiguration, SCRIPT_TARGET_LATEST);
    return { functions: functions(result.metrics), auth: authFacts(file, text) };
  } catch (error) {
    return { error: String(error?.message ?? error).split("\n")[0] };
  }
};

const chunks = [];
for await (const chunk of process.stdin) chunks.push(chunk);
const request = JSON.parse(Buffer.concat(chunks).toString("utf8"));
const files = Object.fromEntries(request.files.map((file) => [file, measure(file)]));
process.stdout.write(JSON.stringify({ version: 1, files }));
