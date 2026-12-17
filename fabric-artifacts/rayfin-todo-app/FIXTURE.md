# Fixture: rayfin-todo-app

Rayfin's bundled `todoapp` template (React, flat layout: `src/` at the root, no npm workspaces), scaffolded unmodified for the
[Fabric App Static Analysis epic](../../tasks/fabric-app-static-analysis-epic.md).
Everything in this folder except this file is the scaffolder's output.

## How it was made

| | |
|---|---|
| Date | 2026-10-11 |
| Command | `RAYFIN_TELEMETRY_OPTOUT=1 npx -y @microsoft/create-rayfin@1.36.2 rayfin-todo-app --template todoapp --dialect mssql` (run from `fabric-artifacts/`) |
| Node / npm | 24.21.0 (via `fnm`; create-rayfin 1.36.2 supports Node 20, 22 and 24 only) / 11.19 |
| Platform | Windows 11, `win32-x64` Node |

`node_modules` is not committed. Run `npm ci` here before any check that needs it.
Expected findings are what the rules should report once written; confirm each
when its rule lands, and update this file in the same commit if one differs.

## Tool behavior observed

- `eslint . --format json`: 20 files, 0 errors, 1 warning (`react-refresh/only-export-components`).

## Expected findings

| Rule | Why |
|---|---|
| CFG-01 (warning) | `services.auth.password.enabled: true` — the template enables email/password auth |
| AUTH-01 (warning) | `src/services/bootstrap.ts:1` imports `@microsoft/rayfin-local-dev` statically, outside an `import.meta.env.DEV` branch |
| AUTH-05 (warning) | `bootstrap.ts` builds the client from `VITE_RAYFIN_*` and requires `VITE_FABRIC_*` variables |
| VER-02 (warning) | `@microsoft/rayfin-*` on `^1.36.2` caret ranges |
| VER-04 (warning) | no `engines.node` |
| TS-01 (warning) | `tsconfig.json` sets `strictNullChecks` but never `strict: true`; `rayfin/tsconfig.json` inherits it |
| `eslint:react-refresh/only-export-components` (warning) | the template's own ESLint config |
| BUD-03 (warning) ×5 | Cx 27 `src/pages/HomePage.tsx`, 16 `src/components/AuthPage.tsx`, 14 `src/App.tsx`, 13 `src/services/bootstrap.ts`, 10 `src/services/MockAuthService.ts` |
