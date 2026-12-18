// fab-test's Fabric App helper. Reads {"files": [absolute paths]} as JSON on
// stdin and writes {"version": 1, "files": {path: result}} as JSON on stdout.
// A result is {"functions": [{"line", "complexity"}], "facts": [fact]} or
// {"error": "..."}. Facts are what the AUTH and CON rules judge (fab-test
// decides which fire): {"kind", "line", ...} with kind one of
//   local-dev  an import of @microsoft/rayfin-local-dev: module, how
//              (static|type|dynamic|require), dev_guarded
//   auth-import  an import of @microsoft/rayfin-auth*: module
//   gate       a JSX element named like a sign-in gate: name
//   sign-in    an ensureSignedInWithFabric() call: where (top-level|effect|render|function)
//   call       a call to a superseded API: name
//   env        an import.meta.env.VITE_RAYFIN_* or VITE_FABRIC_* read: name, in_resolve
//   graphql-fetch  a fetch() whose literal URL has a /graphql path
//   wiring     AppConnectorsSchema, connectorConfigs or connectorRuntimes: name,
//              keys, resolved (false when a key or the shape can't be read)
//   glob       an import.meta.glob() call: pattern
//   guid       a GUID inside a string literal: value, property (the key it's
//              the value of, or null)
//   connection a connection name the code queries (a `connection:` value in
//              query options, an object that also has `query` or is
//              useSemanticModelQuery's argument, or querySemanticModel's
//              first argument): value, or import
//              {module, name}, or neither when it can't be known
//   const-export  a module-level `export const NAME = 'text'`: name, value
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
const WIRING = new Set(["AppConnectorsSchema", "connectorConfigs", "connectorRuntimes"]);
const GUID = /[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/gi;
const QUERY_CALLS = new Set(["querySemanticModel"]);
const QUERY_HOOKS = new Set(["useSemanticModelQuery"]);

const unwrap = (node) => (ts.isParenthesizedExpression(node) ? unwrap(node.expression) : node);

// `x as const`, `x satisfies T`, `<T>x` and parentheses, down to x.
const bare = (node) => {
  while (node && (ts.isParenthesizedExpression(node) || ts.isAsExpression(node) || ts.isTypeAssertionExpression(node) ||
                  (ts.isSatisfiesExpression && ts.isSatisfiesExpression(node))))
    node = node.expression;
  return node;
};

const keyName = (name) => {
  if (ts.isIdentifier(name) || ts.isStringLiteral(name) || ts.isNumericLiteral(name)) return name.text;
  if (ts.isComputedPropertyName(name)) return literalText(name.expression);
  return null;
};

// The keys of an object literal or type literal, or null when one can't be read.
const keysOf = (node) => {
  node = bare(node);
  const members = node && (ts.isObjectLiteralExpression(node) ? node.properties
    : ts.isTypeLiteralNode(node) ? node.members : null);
  if (!members) return null;
  const keys = [];
  for (const member of members) {
    const key = member.name ? keyName(member.name) : null;
    if (key === null || ts.isSpreadAssignment(member)) return null;
    keys.push(key);
  }
  return keys;
};

// Rayfin's query options: `{ connection, query }`, or whatever object a query hook is given. Never an HTTP header.
const isQueryOptions = (object) => {
  if (!ts.isObjectLiteralExpression(object)) return false;
  if (object.properties.some((member) => member.name && keyName(member.name) === "query")) return true;
  let argument = object;
  while (argument.parent && (ts.isParenthesizedExpression(argument.parent) || ts.isAsExpression(argument.parent)))
    argument = argument.parent;
  const call = argument.parent;
  return ts.isCallExpression(call) && call.arguments[0] === argument && QUERY_HOOKS.has(calleeName(call));
};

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

const PROMISE_STEPS = new Set(["then", "catch", "finally"]);

// What holds a function: the node above its parentheses, and the expression that sits in that node.
const holderOf = (fn) => {
  let child = fn;
  while (child.parent && ts.isParenthesizedExpression(child.parent)) child = child.parent;
  return { holder: child.parent, child };
};

const isComponent = (fn, holder) => {
  const name = ts.isFunctionDeclaration(fn) ? fn.name?.text
    : holder && ts.isVariableDeclaration(holder) && ts.isIdentifier(holder.name) ? holder.name.text : "";
  return /^[A-Z]/.test(name ?? "");
};

// When a call runs, judged by the nearest function: an effect's callback runs on load, as does a component's own
// body, a promise step or a function called where it's written; a function handed to anything else (onClick,
// addEventListener) runs when that decides. A named helper is followed up only to find an effect it sits in.
const signInWhere = (node) => {
  let named = false;
  for (let fn = node.parent; fn; fn = fn.parent) {
    if (!ts.isFunctionLike(fn)) continue;
    const { holder, child } = holderOf(fn);
    const call = holder && ts.isCallExpression(holder) ? holder : null;
    if (call && call.arguments[0] === child && EFFECTS.has(calleeName(call))) return "effect";
    if (call && (call.expression === child || (call.arguments.includes(child) && PROMISE_STEPS.has(calleeName(call)))))
      continue;
    if (!named && isComponent(fn, holder)) return "render";
    if (holder && ts.isVariableDeclaration(holder) || ts.isFunctionDeclaration(fn)) {
      named = true;
      continue;
    }
    return "function";
  }
  return named ? "function" : "top-level";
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

// The module-level `const NAME = 'text'` declarations, and what each imported name comes from.
const moduleScope = (source) => {
  const consts = new Map();
  const imports = new Map();
  for (const statement of source.statements) {
    if (ts.isVariableStatement(statement) && statement.declarationList.flags & ts.NodeFlags.Const) {
      const exported = statement.modifiers?.some((m) => m.kind === ts.SyntaxKind.ExportKeyword) ?? false;
      for (const declaration of statement.declarationList.declarations) {
        const value = ts.isIdentifier(declaration.name) ? literalText(bare(declaration.initializer)) : null;
        if (value !== null && !ts.isTemplateExpression(bare(declaration.initializer)))
          consts.set(declaration.name.text, { value, exported, node: declaration });
      }
    } else if (ts.isImportDeclaration(statement) && ts.isStringLiteral(statement.moduleSpecifier)) {
      const bindings = statement.importClause?.namedBindings;
      if (bindings && ts.isNamedImports(bindings))
        for (const element of bindings.elements)
          imports.set(element.name.text, { module: statement.moduleSpecifier.text,
            name: (element.propertyName ?? element.name).text });
    }
  }
  return { consts, imports };
};

// What a queried connection name is: a literal, a module-level constant, an imported name, or unknown.
const connectionOf = (node, scope) => {
  node = bare(node);
  if (!node) return {};
  if (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) return { value: node.text };
  if (ts.isIdentifier(node)) {
    if (scope.consts.has(node.text)) return { value: scope.consts.get(node.text).value };
    if (scope.imports.has(node.text)) return { import: scope.imports.get(node.text) };
  }
  return {};
};

const sourceFacts = (file, text) => {
  const source = ts.createSourceFile(file, text, ts.ScriptTarget.Latest, true);
  const scope = moduleScope(source);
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
    connectorFacts(node);
    ts.forEachChild(node, visit);
  };
  const connectorFacts = (node) => {
    if ((ts.isVariableDeclaration(node) || ts.isTypeAliasDeclaration(node) || ts.isInterfaceDeclaration(node)) &&
        ts.isIdentifier(node.name) && WIRING.has(node.name.text)) {
      const keys = ts.isInterfaceDeclaration(node) ? keysOf(ts.factory.createTypeLiteralNode(node.members))
        : keysOf(ts.isVariableDeclaration(node) ? node.initializer : node.type);
      add(node, { kind: "wiring", name: node.name.text, keys: keys ?? [], resolved: keys !== null });
    } else if (ts.isCallExpression(node) && ts.isPropertyAccessExpression(node.expression) &&
               node.expression.name.text === "glob" && ts.isMetaProperty(node.expression.expression)) {
      add(node, { kind: "glob", pattern: literalText(node.arguments[0]) ?? "" });
    } else if ((ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) &&
               !ts.isImportDeclaration(node.parent) && !ts.isExportDeclaration(node.parent)) {
      const parent = node.parent;
      const property = ts.isPropertyAssignment(parent) && parent.initializer === node ? keyName(parent.name) : null;
      for (const value of node.text.match(GUID) ?? []) add(node, { kind: "guid", value: value.toLowerCase(), property });
    }
    if (ts.isPropertyAssignment(node) && keyName(node.name) === "connection" && isQueryOptions(node.parent))
      add(node, { kind: "connection", ...connectionOf(node.initializer, scope) });
    else if (ts.isShorthandPropertyAssignment(node) && node.name.text === "connection" && isQueryOptions(node.parent))
      add(node, { kind: "connection", ...connectionOf(node.name, scope) });
    else if (ts.isCallExpression(node) && QUERY_CALLS.has(calleeName(node)) && node.arguments.length)
      add(node, { kind: "connection", ...connectionOf(node.arguments[0], scope) });
  };
  visit(source);
  for (const [name, { value, exported, node }] of scope.consts)
    if (exported) add(node, { kind: "const-export", name, value });
  return facts;
};

const measure = (file) => {
  try {
    const text = readFileSync(file, "utf8");
    const result = MetricsParser.getMetricsFromText(file, text, MetricsConfiguration, SCRIPT_TARGET_LATEST);
    return { functions: functions(result.metrics), facts: sourceFacts(file, text) };
  } catch (error) {
    return { error: String(error?.message ?? error).split("\n")[0] };
  }
};

const chunks = [];
for await (const chunk of process.stdin) chunks.push(chunk);
const request = JSON.parse(Buffer.concat(chunks).toString("utf8"));
const files = Object.fromEntries(request.files.map((file) => [file, measure(file)]));
process.stdout.write(JSON.stringify({ version: 1, files }));
