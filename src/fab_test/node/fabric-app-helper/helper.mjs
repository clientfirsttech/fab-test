// fab-test's Fabric App helper. Reads {"files": [absolute paths]} as JSON on
// stdin and writes {"version": 1, "files": {path: result}} as JSON on stdout.
// A result is {"functions": [{"line", "complexity"}]} or {"error": "..."}.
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

const SCRIPT_TARGET_LATEST = 99; // ts.ScriptTarget.Latest, as aidd passes it

const own = (node) =>
  (node.complexity ?? 0) +
  (node.children ?? []).filter((child) => !child.visible).reduce((sum, child) => sum + own(child), 0);

const functions = (node, found = []) => {
  if (node.visible) found.push({ line: node.line, complexity: own(node) });
  for (const child of node.children ?? []) functions(child, found);
  return found;
};

const measure = (file) => {
  try {
    const text = readFileSync(file, "utf8");
    const result = MetricsParser.getMetricsFromText(file, text, MetricsConfiguration, SCRIPT_TARGET_LATEST);
    return { functions: functions(result.metrics) };
  } catch (error) {
    return { error: String(error?.message ?? error).split("\n")[0] };
  }
};

const chunks = [];
for await (const chunk of process.stdin) chunks.push(chunk);
const request = JSON.parse(Buffer.concat(chunks).toString("utf8"));
const files = Object.fromEntries(request.files.map((file) => [file, measure(file)]));
process.stdout.write(JSON.stringify({ version: 1, files }));
