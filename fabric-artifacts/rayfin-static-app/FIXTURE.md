# Fixture: rayfin-static-app

awesome-rayfin's `static-blankapp` template ("Blank App": Vite + TypeScript, **no React**, flat layout), scaffolded unmodified for the
[Fabric App Static Analysis epic](../../tasks/fabric-app-static-analysis-epic.md). It is the fixture for checks that must run without React.
Everything in this folder except this file is the scaffolder's output.

## How it was made

| | |
|---|---|
| Date | 2026-10-11 |
| Command | `RAYFIN_TELEMETRY_OPTOUT=1 npx -y @microsoft/create-rayfin@1.36.2 rayfin-static-app --template https://github.com/microsoft/awesome-rayfin --template-name "Blank App" --dialect mssql` (run from `fabric-artifacts/`) |
| Node / npm | 24.21.0 (via `fnm`; create-rayfin 1.36.2 supports Node 20, 22 and 24 only) / 11.19 |
| Platform | Windows 11, `win32-x64` Node |

`node_modules` is not committed. Run `npm ci` here before any check that needs it.
Expected findings are what the rules should report once written; confirm each
when its rule lands, and update this file in the same commit if one differs.

## Tool behavior observed

- `eslint . --format json`: 12 files, 0 errors, 0 warnings.
- `--template-name` takes the gallery's display name ("Blank App"), not the folder name (`static-blankapp`).
- gitleaks 8.30.1 (default rules) flags `publishable_key: pk-…` in `rayfin/rayfin.yml` as `generic-api-key`; fab-test's gitleaks config must allowlist Rayfin `pk-` keys, which are designed for the client. With that allowlist, gitleaks finds nothing.

## Expected findings

| Rule | Why |
|---|---|
| CFG-01 (warning) | `services.auth.password.enabled: true` |
| CFG-03 (warning) | `staticHosting.assetAccess` is not set |
| CFG-08 (warning) | deprecated top-level `publishable_key` (a `pk-` publishable key, safe for the client, so SEC rules must not fire on it) |
| VER-02 (warning) | `@microsoft/rayfin-*` on mixed caret ranges (`^1.34.0`, `^1.32.0`) |
| VER-04 (warning) | no `engines.node` |
| AUTH-05 (warning) | `src/services/bootstrap.ts:23` reads `VITE_RAYFIN_*` and `VITE_FABRIC_*` directly instead of through `resolveRayfinConfig()`; the static template predates it |
| TS-01 (warning) | `tsconfig.json` sets `strictNullChecks` but never `strict: true`; `rayfin/tsconfig.json` inherits it |
| BUD-03 (warning) ×2 | one per function over Cx 9; app code: 2 in 2 files (highest: Cx 13 at `src/services/bootstrap.ts:22`) |
