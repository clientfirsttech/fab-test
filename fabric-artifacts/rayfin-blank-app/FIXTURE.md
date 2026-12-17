# Fixture: rayfin-blank-app

Rayfin's default template (`blankapp` → universal-app: React 19 + Vite, npm
workspaces), scaffolded unmodified for the
[Fabric App Static Analysis epic](../../tasks/fabric-app-static-analysis-epic.md).
Everything in this folder except this file is the scaffolder's output.

## How it was made

| | |
|---|---|
| Date | 2026-10-10 |
| Command | `RAYFIN_TELEMETRY_OPTOUT=1 npx -y @microsoft/create-rayfin@1.36.2 rayfin-blank-app --template blankapp --dialect mssql` (run from `fabric-artifacts/`) |
| Node / npm | 24.21.0 (via `fnm`; create-rayfin 1.36.2 supports Node 20, 22 and 24 only) / 10.9 |
| Platform | Windows 11, `win32-x64` Node |

`node_modules` is not committed. Run `npm ci` here before any check that needs it.

## Tool behavior observed

- `eslint . --format json` from `packages/frontend`: 29 files, 0 errors, 0 warnings.
- `tsc -b --noEmit` from the root: exit 2, `TS6310` ("Referenced project … may not disable emit") for `packages/data` and `packages/frontend`, and it writes `.tsbuildinfo` into all three packages. Build mode cannot type-check this template without emitting.

## Expected findings

The template as scaffolded is the clean baseline. It is expected to trip only:

| Rule | Why |
|---|---|
| VER-02 (warning) | `@microsoft/rayfin-cli` and `@microsoft/rayfin-guide` are `^1.36.0-alpha` caret ranges, not one exact version |
| VER-04 (warning) | `package.json` declares no `engines.node` |
| BUD-01 (warning) | `packages/frontend/src/Welcome.tsx` is 477 lines |
| BUD-02 (error) | `scripts/scaffold.mjs` is 1378 lines: Rayfin's capability-pack tool (`npm run pack:add`), not app code; open for the user |
| BUD-03 (warning) ×22 | one per function over Cx 9; app code: 9 in 6 files (highest: Cx 75 at `packages/frontend/src/Welcome.tsx:89`); Rayfin's `scripts/` tooling: 13 in 2 files (highest: Cx 127 at `scripts/scaffold.mjs:789`) |
