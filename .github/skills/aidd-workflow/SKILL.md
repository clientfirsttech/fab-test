---
name: aidd-workflow
description: Project-specific command resolver for fab-test. Maps user commands to AIDD skill chains for this Python/Fabric/GitHub-Actions project. Load this before any AIDD task in this project.
---

# AIDD Workflow — fab-test

Project-specific command router. Read this file to discover which skills to load for each user command in this Python + Microsoft Fabric project.

## Pre-Flight

Constraints {
  Always read vision.md before executing any task or plan command
  (vision conflict detected) => stop, explain the conflict, ask user to resolve before proceeding
  (project language is Python) => skip JS/TS skills: aidd-javascript, aidd-lit, aidd-react, aidd-autodux, aidd-ecs
  (task writes or reviews Python) => load aidd-python — it is the language skill the JS/TS skills would otherwise have supplied
  (task adds to, or reviews a diff touching, a file over 400 lines) => load aidd-module-budgets
  (task plans, adds, reviews, or changes an analyzer subcommand, invoke_*.py wrapper, its registration, or a rule in a catalog (metadata/rules/*.json)) => load aidd-analyzer-contract; its Constraints are the minimum bar for parity with the other analyzers, and its Rules constraints say how a rule is named and described
  (task plans, adds, reviews, or changes a subcommand, verb, noun, or flag a person types) => load aidd-command-grammar; plan with /command-grammar plan, review with /command-grammar review. Authoring verbs (`<analyzer> <noun> init|lint`) are its scope; the run is aidd-analyzer-contract's
  (discovery for a new analyzer or a new file a person authors) => ask, as a discovery question, which file the person authors, its noun, and where it lives (aidd-command-grammar's Grammar and Files)
  (task reviews a diff that changes what a caller reads or answers: messages, errors, --help, prompts, init questions, explain or doctor output, the HTML report, or a skill an agent reads) => load aidd-polite-review; its findings join the review at aidd-review's levels (blocking, should-fix, nit)
  (task plans, adds, reviews, or changes code that makes an HTTP request, or wraps a tool that does) => load aidd-polite-http; plan with /polite-http plan, review with /polite-http review. Its findings join the review at aidd-review's levels
  (task involves code changes) => use aidd-tdd — write tests before implementation
  (task writes, changes, or reviews a Python test) => load fab-test-pytest; it is what aidd-tdd's JavaScript-specific guidance defers to here
  (planning or executing an epic) => its last task is always "Quality gates" (whole-repo ruff, complexity and module-budget ratchets, coverage floor, CI-env run), per vision.md's Definition of Done; no task follows it
  All skills resolve to: .github/skills/<skill-name>/SKILL.md
  Epic files: tasks/<epic-name>-epic.md
}

## Command Map

| User says | Skills to load | Notes |
|-----------|---------------|-------|
| help, list commands | `aidd-please` | List commands without modifying files |
| plan, what's next, priorities | `aidd-please` | Review plan.md, suggest next steps |
| discover, user journey, user story, feature | `aidd-product-manager`, `aidd-polite-review`, `aidd-please` | Interactive product discovery; `/polite-discover` turns a journey's rude steps into pain points |
| task, create epic, plan task | `aidd-task-creator`, `aidd-please`, `aidd-tdd`, `fab-test-pytest`, `aidd-python`, `aidd-command-grammar` | Plan + TDD execution; grammar rows when the epic adds or changes a command |
| execute epic, run epic | `aidd-task-creator`, `aidd-please` | Execute a previously planned epic |
| review, code review | `aidd-review`, `aidd-python`, `fab-test-pytest`, `aidd-module-budgets`, `aidd-command-grammar`, `aidd-please` | Quality + security review; grammar when the diff adds or changes a command or flag |
| churn, hotspots, refactoring candidates | `aidd-churn`, `aidd-please` | Hotspot ranking by LoC × churn × complexity |
| fix bug, fix, aidd-fix | `aidd-fix`, `aidd-python`, `aidd-please` | Structured bug-fix workflow |
| user test, test script | `aidd-user-testing`, `aidd-please` | Generate human/AI test scripts |
| run test, execute test | `aidd-user-testing`, `aidd-please` | Execute AI agent test |
| log, log changes, changelog | `aidd-log`, `aidd-please` | Document completed work |
| commit, create commit | `aidd-please` | Conventional commit |
| requirements, functional spec, given/should | `aidd-requirements` | Write functional requirements |
| pr, pull request, review comments | `aidd-pr`, `aidd-please` | Triage + address PR review comments |
| parallel, fan out, sub-agents | `aidd-parallel`, `aidd-please` | Delegate to parallel sub-agents |
| pipeline, step-by-step pipeline | `aidd-pipeline`, `aidd-please` | Run a markdown task list as pipeline |
| polite review, politeness, ux review | `aidd-polite-review`, `aidd-please` | Review a command, surface, or transcript for how it treats its callers |
| security, jwt, timing | `aidd-jwt-security` or `aidd-timing-safe-compare` | Security review |
| upskill, create skill | `aidd-upskill`, `aidd-sudolang-syntax` | Author a new AIDD skill |
| document, update docs, sync docs, update readme | `document` | Sync README, QUICK-VALIDATION, and fab-test skill with codebase |

## Project-Specific Skills

| Skill | Purpose |
|-------|------|
| `aidd-workflow` | This file — project command resolver |
| `aidd-python` | Python best practices, simplicity budgets, over-engineering review lens |
| `aidd-module-budgets` | File-level size budgets, split seams for oversized modules |
| `aidd-analyzer-contract` | Minimum requirements for a new or changed analyzer: envelope, exit codes, report, telemetry, registration touch points, and how a catalog rule is named and described |
| `aidd-command-grammar` | One shape for commands that author test files: `<analyzer> <noun> <verb>`, shared flags, file placement, exit codes, output modes |
| `aidd-polite-review` | How considerately a surface treats its three callers: Cooper's polite-software traits, excise, pain points for discovery |
| `fab-test-pytest` | Writing and reviewing pytest tests that would fail on a wrong answer: near-misses, boundaries, reasons, mocks, skips |
| `aidd-polite-http` | How code treats the services it calls: a class for every failure, `Retry-After` as a floor, one retry layer, one sentence for the caller |
| `document` | Sync docs: README, QUICK-VALIDATION, fab-test skill |
| `fab-test` | fab-test CLI reference — subcommands, flags, result locations |

## Loading Protocol

resolveCommand(userInput) {
  1. Read vision.md
  2. Read this file (.github/skills/aidd-workflow/SKILL.md)
  3. Match userInput to the Command Map above
  4. Load the command file at .github/commands/[command-name].md
  5. Load each listed skill from .github/skills/<name>/SKILL.md
  6. Execute the workflow defined in the loaded skills
}
