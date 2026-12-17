# Fixture: rayfin-todo-2x-app

Rayfin 2.1.0's bundled `todoapp` template (React, flat layout, data and auth on), scaffolded unmodified for the
[Fabric App Static Analysis epic](../../tasks/fabric-app-static-analysis-epic.md). `rayfin-todo-app` is the same template from Rayfin 1.36.2.
Everything in this folder except this file is the scaffolder's output.

## How it was made

| | |
|---|---|
| Date | 2026-12-16 |
| Command | `RAYFIN_TELEMETRY_OPTOUT=1 npx -y @microsoft/create-rayfin@2.1.0 rayfin-todo-2x-app --template todoapp --dialect mssql` |
| Node | 24.21.0 (via `fnm`; create-rayfin 2.1.0 supports Node 20, 22 and 24 only) |
| Platform | Windows 11, `win32-x64` Node |

`node_modules` is not committed. Run `npm ci` here before any check that needs it.
Expected findings are what the rules should report once written; confirm each
when its rule lands, and update this file in the same commit if one differs.

## Tool behavior observed

- `tsc -b`: exit 0.
- `eslint . --format json`: 20 files, 0 errors, 1 warning (`react-refresh/only-export-components`).
- gitleaks (default rules): no leaks.

## Expected findings

| Rule | Why |
|---|---|
| CFG-01 (warning) | `services.auth.password.enabled: true`: the 2.x template still enables email/password auth |
| AUTH-01 (warning) | `src/services/bootstrap.ts:1` still imports `@microsoft/rayfin-local-dev` statically, for `resolveRayfinFunctionsBaseUrl` |
| AUTH-05 (warning) | `bootstrap.ts` reads `VITE_RAYFIN_*` and `VITE_FABRIC_*` directly instead of through `resolveRayfinConfig()` |
| VER-02 (warning) | `@microsoft/rayfin-*` on `^2.1.0` caret ranges |
| VER-04 (warning) | no `engines.node` |
| TS-01 (warning) | `tsconfig.json` sets `strictNullChecks` but never `strict: true`; `rayfin/tsconfig.json` inherits it |
| `eslint:react-refresh/only-export-components` (warning) | the template's own ESLint config |
| BUD-03 (warning) ×8 | one per function over Cx 9; app code: 8 in 5 files (highest: Cx 27 at `src/pages/HomePage.tsx:12`) |
