# Cloud Endpoints Epic

**Status**: ✅ IMPLEMENTED 2026-12-06 on `fix/cloud-endpoints` (from `origin/dev`), not yet merged. AIDD review done: 2 blocking and 4 should-fix findings fixed (below). Only `public` is confirmed on a live tenant.

**Archived 2026-12-10** at the user's request. Open items in the status above were not verified at archive time.
**Goal**: every fab-test call to Power BI, Fabric or Entra goes to the host and audience of the cloud the run names (commercial, GCC, GCC High, DoD, China), from one table, and a cloud fab-test can't name a host for stops the run with exit 2 instead of sending a token somewhere else.

## Overview

Found 2026-12-06 while designing the [Deployment Configuration Contract](deployment-config-contract-epic.md), whose environments may sit in different clouds. Checked against Microsoft Learn ([US government Power BI](https://learn.microsoft.com/fabric/enterprise/powerbi/service-government-us-overview#allow-connections-to-power-bi), [Fabric GCC High](https://learn.microsoft.com/fabric/enterprise/us-government-community-cloud-high), [Commercial Fabric for GCC](https://learn.microsoft.com/fabric/enterprise/us-government-community-cloud-medium), [embedding in national clouds](https://learn.microsoft.com/power-bi/developer/embedded/embed-sample-for-customers-national-clouds), [national clouds](https://learn.microsoft.com/entra/identity-platform/authentication-national-cloud)).

What is wrong today:

| # | Defect | Where |
|---|---|---|
| 1 | `usgovhigh` and `usgovdod` use GCC's `api.powerbigov.us` / `app.powerbigov.us` (Learn: `api.high.`/`app.high.` and `api.mil.`/`app.mil.`) | `playwright_validation/config.py` `_api_root_for`, `_app_root_for` |
| 2 | Fabric API: `usgov` maps to `api.fabric.microsoft.us` although GCC has no Fabric API; `usgovhigh` should be `highapi.fabric.microsoft.us` | `_fabric_api_root_for` |
| 3 | Token audience is `analysis.windows.net` for every cloud (Learn: `analysis.usgovcloudapi.net`, `high.`/`mil.` forms, `analysis.chinacloudapi.cn`) | `power_bi_api.py`, `fabric_service_client.py` (twice), `_data_agent_run.py`, `fabric_data_agent_provider.py` |
| 4 | GCC signs in at `login.microsoftonline.us`; Learn: GCC uses `login.microsoftonline.com`, GCC High and DoD use `.us` | `power_bi_api.py` `_CLOUD_AUTHORITY` |
| 5 | An unknown cloud silently becomes `public`, so a mistyped `PLAYWRIGHT_CLOUD` sends a government credential to a commercial host; a pinned test asserts it | all three maps, `test_authority_defaults_to_public_for_unknown_cloud` |
| 6 | Several paths ignore the cloud altogether: service export's interactive sign-in (`_FABRIC_SCOPE`), the Data Agent's endpoint and token URL, XMLA's `powerbi://api.powerbi.com` | `_service_export.py`, `_data_agent_resolution.py`, `fabric_data_agent_provider.py`, `xmla_roles.py` |
| 7 | `germany` (Microsoft Cloud Deutschland) closed; Learn says customers migrated to the public cloud | the three maps, `--cloud` choices |

## The table

One frozen record per cloud in `scripts/_clouds.py`, the only place a host or audience is written:

| Cloud (aliases) | Entra authority | Power BI API | Power BI app | Fabric API | Power BI audience |
|---|---|---|---|---|---|
| `public` | login.microsoftonline.com | api.powerbi.com | app.powerbi.com | api.fabric.microsoft.com | analysis.windows.net/powerbi/api |
| `usgov` (GCC) | login.microsoftonline.com | api.powerbigov.us | app.powerbigov.us | none | analysis.usgovcloudapi.net/powerbi/api |
| `usgovhigh` (GCC High) | login.microsoftonline.us | api.high.powerbigov.us | app.high.powerbigov.us | highapi.fabric.microsoft.us | high.analysis.usgovcloudapi.net/powerbi/api |
| `usgovdod` (DoD) | login.microsoftonline.us | api.mil.powerbigov.us | app.mil.powerbigov.us | none | mil.analysis.usgovcloudapi.net/powerbi/api |
| `china` | login.chinacloudapi.cn (kept; see decisions) | api.powerbi.cn | app.powerbi.cn | none | analysis.chinacloudapi.cn/powerbi/api |

A `None` Fabric API means the cloud has none that Microsoft documents. Callers that need it stop with exit 2 naming the cloud and the missing API; they never fall back to another host. Each record carries `verified`, saying whether it was exercised against a live tenant of that cloud, so docs and `doctor` can say which clouds are known good and which are from documentation only (only `public` is live-verified today).

## Decisions (made by default; the user may reverse)

1. **Unknown cloud exits 2**, naming the accepted spellings. Reverses a pinned test and is a behaviour change for anyone relying on the silent fallback; it goes in the CHANGELOG under the security heading.
2. **`germany` is an alias of `public`** with a one-line warning on stderr, since the cloud is closed. Existing configs keep working.
3. **China keeps `login.chinacloudapi.cn`**, which fab-test uses now and Learn's embedding tutorial shows; Learn's national-clouds table lists `login.partner.microsoftonline.cn` for Entra China. Unverified either way; flagged in the table and for the user to confirm.
4. **GCC High/DoD audiences are inferred** from Learn's allow-list hosts (`*.high.analysis.usgovcloudapi.net`, `*.mil.analysis.usgovcloudapi.net`) and the embedding tutorial's `scopeBase`; GCC's `analysis.usgovcloudapi.net` likewise. `verified: false` until a live tenant confirms.
5. Spellings accepted: the lowercase config values (`public`, `usgov`, `usgovhigh`, `usgovdod`, `china`, `germany`) and `--cloud`'s `USGov`/`USGovHigh`/`USGovDoD`/`China`/`Germany`, case-insensitively.

---

## One cloud table

**Requirements**:
- Given each documented cloud and each spelling, should return the table row above, case-insensitively, with GCC High and DoD distinct from GCC.
- Given an unknown cloud, should raise an error naming the accepted spellings, and the callers exit 2.
- Given `germany`, should resolve to `public` and warn once on stderr.
- Given a cloud whose `fabric_api` is `None`, should raise an error naming the cloud and saying it has no Fabric API.

## Wire every caller

**Requirements**:
- Given `config.py`, `power_bi_api.py`, `fabric_service_client.py`, `service_client.py` and `invoke_playwright.py`, should read hosts, authority and audience from the table only; no host literal remains outside `_clouds.py` (a test greps `src/` for them).
- Given service export, the Data Agent resolution and provider, and XMLA roles, should use the run's cloud instead of the commercial host.
- Given a token audience, should request `<audience>/.default` for the cloud.

## Fail loudly and say what's known

**Requirements**:
- Given `fab-test doctor` with a non-public cloud, should say whether its row is `verified` and which APIs it lacks, naming the flag or variable that sets the cloud.
- Given the docs and the fab-test skill, should list the clouds, spellings and what each lacks.

## AIDD review (2026-12-06, independent reader)

Blocking, fixed: `auth status` signed in at the commercial authority whatever the cloud; the telemetry credential was re-pointed at the run's authority though its OneLake host is a public literal and its destinations are the user's own, so the change was reverted and telemetry is documented public-only. Should-fix, fixed: `FabricToken`, `ServicePrincipalCredentials`, `_authenticate_ambient`, `power_bi_api` and `invoke_playwright` defaulted to `"public"` (now the run's cloud), including two bare `FabricToken(...)` calls in `_service_export.py` the reviewer missed; the grep test now covers `fabric.microsoft.` and `onelake.dfs` with a three-entry reasoned allowlist; the CloudError message names an action; CHANGELOG states the Germany effect; flags.md gained the cloud note. Noted, not changed: `--format json` prints a cloud error on stderr only (as `ScanError` does); `--cloud` on `auth login` stays a separate setting.

## Quality Gates

**Requirements**:
- Given the vision's Definition of Done, should pass whole-repo ruff, both ratchets, the coverage floor on the full suite and a CI-env run, with the CHANGELOG, README, skill and flags.md updated, and the AIDD review's blocking and should-fix findings resolved.
