# Fixture: rayfin-biome-app

Rayfin's default `blankapp` template (universal-app, React, npm workspaces) with **Biome replacing ESLint** in `packages/frontend`, for the
[Fabric App Static Analysis epic](../../tasks/fabric-app-static-analysis-epic.md).
Everything in this folder except this file is the scaffolder's output, except the ESLint-to-Biome swap described below.

## How it was made

| | |
|---|---|
| Date | 2026-10-11 |
| Command | `RAYFIN_TELEMETRY_OPTOUT=1 npx -y @microsoft/create-rayfin@1.36.2 rayfin-biome-app --template blankapp --dialect mssql` (run from `fabric-artifacts/`) |
| Node / npm | 24.21.0 (via `fnm`; create-rayfin 1.36.2 supports Node 20, 22 and 24 only) / 11.19 |
| Platform | Windows 11, `win32-x64` Node |

`node_modules` is not committed. Run `npm ci` here before any check that needs it.
Expected findings are what the rules should report once written; confirm each
when its rule lands, and update this file in the same commit if one differs.

## Tool behavior observed

The swap, in `packages/frontend`: deleted `eslint.config.js`; `npm uninstall -w @rayfin-app/frontend @eslint/js eslint eslint-plugin-react-hooks eslint-plugin-react-refresh globals typescript-eslint`; `npm install -D -E -w @rayfin-app/frontend @biomejs/biome@2.5.15`; added `biome.json` (`preset: recommended`, Tailwind directives on); `lint` script is `biome lint .`.

- `biome lint . --reporter=sarif`: SARIF 2.1.0, 28 results, exit 1, **byte-identical across two runs**. Use SARIF: Biome marks its `json` reporter experimental ("may change in patch releases").
- `vcs.useIgnoreFile: true` fails in a workspace package (no `.gitignore` there) with plain text on stderr and exit 1, not JSON — a config error the wrapper must turn into one error finding.
- The deprecated `rules.recommended: true` is an `info` diagnostic in Biome 2.5; `rules.preset: "recommended"` replaces it.
- Without `css.parser.tailwindDirectives`, Biome reports Tailwind's `@` directives in `global.css` as `parse` errors.
- npm 11.19 (bundled with Node 24.21) blocks dependency install scripts by default (`npm install-scripts approve`), relevant to DEP-06.

## Expected findings

| Rule | Why |
|---|---|
| `biome:lint/a11y/useButtonType` (error) | `src/ErrorFallback.tsx:30` — a `<button>` without `type`, in Rayfin's template code |
| `biome:lint/a11y/useSemanticElements` (error) | `src/Welcome.tsx:432` — a `role` that should be `<fieldset>` |
| Biome warnings and notes (26) | style and complexity rules, chiefly `noDescendingSpecificity` (16) in CSS |
| VER-02 (warning) | `^1.36.0-alpha` caret ranges |
| VER-04 (warning) | no `engines.node` |
| BUD-01 (warning) | `packages/frontend/src/Welcome.tsx` is 477 lines |
| BUD-02 (error) | `scripts/scaffold.mjs` is 1378 lines: Rayfin's capability-pack tool (`npm run pack:add`), not app code; open for the user |
| BUD-03 (warning) ×22 | one per function over Cx 9; app code: 9 in 6 files (highest: Cx 75 at `packages/frontend/src/Welcome.tsx:89`); Rayfin's `scripts/` tooling: 13 in 2 files (highest: Cx 127 at `scripts/scaffold.mjs:789`) |
