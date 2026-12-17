# Fixture: rayfin-semantic-app

A Rayfin 2.1.0 app (universal-app, React, npm workspaces) that reads a Power BI semantic model through a `fabric-semanticmodel` connector, for the
[Fabric App Static Analysis epic](../../tasks/fabric-app-static-analysis-epic.md) and the [Fabric App DAX Review epic](../../tasks/fabric-app-dax-review-epic.md).
It is a real app: `fab_app_capacity`, published in `fab-test-working-area`.

## How it was made

| | |
|---|---|
| Date | 2026-12-16 |
| Source | `fabric-artifacts/fab_app_capacity/` in the `working-area` worktree, scaffolded by Rayfin 2.1.0 with the `analytics` and `connectors` packs and `rayfin connector add` |
| Never copied | `node_modules`, `dist`, `rayfin/.temp`, `*.tsbuildinfo`, `rayfin/.env`, `packages/frontend/.env.local`, `rayfin/.deployments.json` |
| Changed | `rayfin/rayfin.yml`: the connector's `workspaceId` and `itemId` are made-up GUIDs, and the deployed redirect URI's host is made up. `README.md`: the GUID in an example prompt is made up |

`node_modules` is not committed. Run `npm ci` here before any check that needs it.
Expected findings are what the rules should report once written; confirm each
when its rule lands, and update this file in the same commit if one differs.

## Source and deployed shapes

The published item (`fab-app-capacity.AppBackend` on `working-area`) holds a different `rayfin.yml` from this one:

| | Source (here) | Deployed |
|---|---|---|
| `connectors` | a list; each entry has `name` and `type` | a map keyed by name; `connector` holds the type |
| connector `version` | a quoted string, `"1"` | a number, `1` |
| static hosting access | `assetAccess: protected` | `anonymousAccess: false` |
| `data.dialect` | absent while data is off | `''` |

## Tool behavior observed

Node 26.1.0, Windows 11, with no `FABRIC_*` credentials and Node's network calls blocked:

- `tsc -b` from the root: exit 0.
- `eslint . --format json` from `packages/frontend`: 46 files, 0 errors, 0 warnings.
- With `[Number of Characters]` misspelled in `total-characters.dax`, `tsc -b`, ESLint and all 156 Vitest tests still pass: the case for DAX-17.
- gitleaks (default rules): no leaks.

## Expected findings

| Rule | Why |
|---|---|
| VER-02 (warning) | exact `2.1.0` connector packages beside `^2.1.0` for the other `@microsoft/rayfin-*` packages |
| VER-05 (warning) | `engines.node` `>=22.13.0` allows Node 23, 25 and later, which `rayfin-cli` 2.1.0 excludes |
| BUD-01 (warning) | `packages/frontend/src/Welcome.tsx` is 580 lines |
| BUD-02 (error) | `scripts/scaffold.mjs` is 1481 lines: Rayfin's capability-pack tool (`npm run pack:add`), not app code; open for the user |
| BUD-03 (warning) ×29 | one per function over Cx 9; app code: 15 in 12 files (highest: Cx 89 at `packages/frontend/src/Welcome.tsx:144`); Rayfin's `scripts/` tooling: 14 in 2 files (highest: Cx 137 at `scripts/scaffold.mjs:868`) |

No CFG or CON rule should fire.
