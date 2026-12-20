# Security Sweep

`build.yml` audits `uv.lock` with `pip-audit` only when something is pushed. An advisory published against a version you already pin stays unseen until the next push. The security sweep (`.github/workflows/security-sweep.yml`) closes that gap. Every day it:

1. Audits every version `dev`'s `uv.lock` pins, including all extras and groups, using the same export `build.yml` uses.
2. Moves each vulnerable package to the **lowest** version that fixes all of its advisories. It stays on the installed major version when a fix exists there.
3. Audits the lock again, then force-pushes `security/sweep` and opens a PR into `dev`. If that PR is already open, it updates it instead.
4. Keeps one issue, **"Security sweep: known vulnerabilities without an automatic fix"**, listing whatever the lock couldn't fix: advisories with no release yet, or versions a constraint holds back. When a run finds `dev` clean, it closes that issue.
5. Once a fix is on `dev`, opens a `dev` → `main` PR labelled `security`. If one is already open, it comments on it instead. A fix reaches `main` only through your review. The PR says whether merging it publishes a release.
6. Decides whether the fix needs a PyPI release, and if it does, prepares one. See [When a fix releases itself](#when-a-fix-releases-itself).

It also runs:
- **By hand:** `gh workflow run security-sweep.yml`.
- **As a dry run on any PR that changes the sweep:** it audits, plans, locks and writes a report to the job summary, but pushes nothing and needs no token.

## Setup (once)

### 1. Create a GitHub App

The sweep can't use the default `GITHUB_TOKEN`. A PR opened with that token triggers no workflows, so `build.yml` would never run on the bot's PR.

You need to be an organization owner, or ask one, for these steps.

1. Go to the organization's **Settings → Developer settings → GitHub Apps → New GitHub App**.
   - **Name:** anything unique, for example `fab-test-security-bot`.
   - **Homepage URL:** the repository URL.
   - **Webhook:** untick **Active**.
2. Under **Repository permissions**, set these and leave everything else at *No access*:

   | Permission | Access | Used for |
   |---|---|---|
   | Contents | Read and write | pushing `security/sweep` |
   | Pull requests | Read and write | the PRs into `dev` and `main` |
   | Issues | Read and write | the issue and the `security` label |

   Leave **Workflows** at *No access*. The bot changes only `uv.lock`, and for a release `pyproject.toml` and `src/fab_test/__init__.py`, so it can never edit a workflow.
3. Under **Where can this GitHub App be installed?**, choose **Only on this account**, then click **Create GitHub App**.
4. On the App's page, copy the **App ID**. Then click **Generate a private key**; a `.pem` file downloads.
5. Click **Install App**, choose the organization, then **Only select repositories** → `fab-test`.

### 2. Give the repository the App's credentials

In the repo, go to **Settings → Secrets and variables → Actions**:

- **Variables** tab: add `SECURITY_BOT_APP_ID` with the App ID.
- **Secrets** tab: add `SECURITY_BOT_PRIVATE_KEY` and paste the whole `.pem` file, including its `BEGIN` and `END` lines.

Then delete the downloaded `.pem`. Each run turns these into a token that expires after an hour.

Until both exist, every scheduled run fails and names them. A security check that silently stops running is worse than a red one.

### 3. Turn on the repository's own scanning

These are free on a public repository. Go to **Settings → Code security**:

- **Dependabot alerts:** on.
- **Secret scanning** and **Push protection:** on.
- **CodeQL analysis:** choose **Default setup**.
- Leave **Dependabot security updates** off. GitHub sends those PRs to `main`, which skips `dev`. The sweep handles that path, and `.github/dependabot.yml` sends weekly version updates to `dev`.

## Should fixes merge into dev by themselves?

By default, the PR into `dev` waits for your review. The sweep turns on auto-merge only when `dev`'s branch rules require status checks, so a fix can't merge before `build.yml` passes. To make it automatic:

1. Go to **Settings → Rules → Rulesets** and create a ruleset for `dev` that requires status checks. Pick the `build.yml` jobs.
2. Go to **Settings → General** and tick **Allow auto-merge**.

The sweep reads rulesets only. Required checks set through classic branch protection (**Settings → Branches**) aren't seen, so with those alone the PR keeps waiting for review.

The next run then enables auto-merge on its PR. No change to the workflow is needed.

## When a fix releases itself

A PyPI install never reads `uv.lock`. It installs whatever versions `pyproject.toml` allows. So a lock fix protects you and CI straight away, but reaches users only once `pyproject.toml` requires the fixed version and a release carries it. The sweep works out which case each fix is (`tools/security_release.py`):

| The fixed package is installed by | The sweep | Release |
|---|---|---|
| Only the `dev` extra (for example `filelock`, via `pre-commit`) | Commits `uv.lock` only | None needed |
| The base dependencies | Adds `>=` the fixed version to `[project].dependencies`, or raises the floor already there | Yes |
| Only a non-`dev` extra (`telemetry`, `playwright`, …) | Adds the floor to that extra, never the base, so installs without the extra don't gain the package | Yes |

A package that is installed only because another one needs it gets its own line, `# security floor (transitive), set by the security sweep`, carrying the lock's platform marker (`; sys_platform == 'win32'`) so no other platform gains it. You can delete that line once an upstream release requires the fixed version.

When a release is needed, the same commit moves `__version__`, but only if PyPI already has the current one (`1.10.0b6` → `1.10.0b7`; a final `1.10.0` → `1.10.1`). If the current version isn't on PyPI yet, the fix ships with it. The PR body states the verdict either way.

Once the fix reaches `main`, `.github/workflows/security-release.yml` runs `publish.yml` for that version, **only if every commit since the last `v*` tag is a sweep fix**. Anything else since that tag (a feature, a doc change, a hand commit) holds the release, and the run summary names the commit. That version then ships with the next release you cut by hand ([RELEASE.md](RELEASE.md)). Merging the `dev` → `main` PR is the review; its body says in advance whether the merge publishes.

`security-release.yml` uses no App token: a run of `publish.yml` started with `GITHUB_TOKEN` is allowed to proceed, and `publish.yml`'s own checks (main only, the version must match the built wheel) still run. A required reviewer on the `pypi` environment still applies.

## When something goes wrong

| You see | Why | What to do |
|---|---|---|
| A red run: "needs its GitHub App" | The variable or the secret is missing | Do Setup step 2 |
| A run log line: "uv lock … failed; it stays in the issue" | A constraint in `pyproject.toml` or another package holds that version back | Loosen the constraint by hand, or wait for a release, using the issue |
| A PR marked **(new major version)** | Only a new major version fixes the advisory | Read the package's changelog before merging; `build.yml` has already run on it |
| The push fails: "refusing to allow a GitHub App to create or update workflow" | `security/sweep` was reset to a `dev` that changed a workflow since the branch's last push, and the App has no Workflows permission | Delete the stale `security/sweep` branch, and turn on **Settings → General → Automatically delete head branches** so merged ones go. If it recurs, give the App **Workflows: Read and write** |
| A notice: "PR #N waits for review" | `dev` doesn't require checks, or auto-merge is off | Review it, or see [Should fixes merge into dev by themselves?](#should-fixes-merge-into-dev-by-themselves) |
| `security-release.yml` summary: "… isn't a security sweep fix, so X waits for a release by hand" | `main` has other changes since the last tag | Cut the release by hand ([RELEASE.md](RELEASE.md)); the fix ships in it |
| "lists no PyPI versions" | PyPI couldn't be reached, so the run won't guess whether a release is needed | Re-run the workflow |

The schedule fires only from the copy of `security-sweep.yml` on `main`, the default branch. The workflow then checks out `dev` and uses `dev`'s `tools/security_sweep.py` and `tools/security_release.py`. So a change to either script's command line must reach `main` together with the workflow change that calls it.
