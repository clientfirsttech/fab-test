"""Render docs/FABRIC-APP-RULES.md from metadata/rules/fabric-app-rules.json and its prose template.

    python tools/generate_fabric_app_rules_doc.py          # rewrite the doc
    python tools/generate_fabric_app_rules_doc.py --check  # exit 1 if it is stale

The catalog is the source of truth for the rule tables, and tools/fabric-app-rules.template.md for the prose
around them, so neither can drift. tests/test_fabric_app_documentation.py runs the same comparison.
"""

import json
import sys
from pathlib import Path
from urllib.parse import urlparse

REPO = Path(__file__).resolve().parent.parent
CATALOG = REPO / "src" / "fab_test" / "metadata" / "rules" / "fabric-app-rules.json"
TEMPLATE = REPO / "tools" / "fabric-app-rules.template.md"
DOC = REPO / "docs" / "FABRIC-APP-RULES.md"

_LEARN = "https://learn.microsoft.com/fabric/apps/"
_LIFECYCLE = _LEARN + "fabric-apps-lifecycle-management"
_MIGRATE = _LEARN + "migrate-sdk-2"
_NPM = "https://docs.npmjs.com/cli/v11/"
_COMPLEXITY = "https://learn.microsoft.com/visualstudio/code-quality/code-metrics-cyclomatic-complexity"
_ESLINT = "https://eslint.org/docs/latest/rules/"

# The table shows a link's title, not its URL. A new source_url needs a title here; a test says which.
TITLES = {
    _LIFECYCLE + "#production-safeguards": "Lifecycle management, production safeguards",
    _LIFECYCLE + "#secrets-and-configuration": "Lifecycle management, secrets and configuration",
    _LIFECYCLE + "#fabric-deployment-pipelines": "Lifecycle management, deployment pipelines",
    _LIFECYCLE + "#rayfin-cli-the-developer-inner-loop": "Lifecycle management, the developer inner loop",
    _LIFECYCLE + "#versions-and-dependencies": "Lifecycle management, versions and dependencies",
    _LEARN + "authentication#enable-authentication-in-your-project": "Enable authentication in your project",
    _LEARN + "hosting#configure-access-to-hosted-assets": "Configure access to hosted assets",
    _LEARN + "configure-authentication-redirect-uris#keep-the-allow-list-tightly-scoped":
        "Keep the redirect allow list tightly scoped",
    _LEARN + "functions#application-authentication": "Functions, application authentication",
    _LEARN + "connectors#add-a-connector": "Add a connector",
    _LEARN + "connectors#secure-connector-access": "Secure connector access",
    _LEARN + "connectors#configure-an-entity-connector": "Configure an entity connector",
    _LEARN + "fabric-authentication#use-fabric-authentication-in-react": "Use Fabric authentication in React",
    _LEARN + "fabric-authentication#add-sign-in-and-sign-up-to-your-app": "Add sign-in and sign-up to your app",
    _LEARN + "read-write-data-graphql": "Read and write data with GraphQL",
    _LEARN + "project-structure#rayfinenv": "Project structure, rayfin/.env",
    _LEARN + "project-structure#top-level-fields": "Project structure, rayfin.yml top-level fields",
    _LEARN + "manage-function-secrets#configure-secrets-by-environment": "Configure function secrets by environment",
    _MIGRATE + "#move-connector-configuration-into-its-service": "SDK 2.x, move connector configuration",
    _MIGRATE + "#coordinate-functions-contracts": "SDK 2.x, coordinate Functions contracts",
    _MIGRATE + "#preserve-runtime-configuration-and-routing": "SDK 2.x, preserve runtime configuration",
    _MIGRATE + "#upgrade-the-packages-together": "SDK 2.x, upgrade the packages together",
    "https://learn.microsoft.com/javascript/api/@microsoft/rayfin-auth/auth?view=fabric-apps-sdk-javascript-latest"
    "#@microsoft-rayfin-auth-auth-onsessionchange": "Auth.onSessionChange",
    "https://vite.dev/guide/env-and-mode#built-in-constants": "Env variables, built-in constants",
    "https://vite.dev/guide/env-and-mode#env-variables": "Env variables",
    "https://github.com/gitleaks/gitleaks#gitleaksignore": ".gitleaksignore",
    _NPM + "commands/npm-ci": "npm ci",
    _NPM + "configuring-npm/package-lock-json": "package-lock.json",
    _NPM + "configuring-npm/package-json#dependencies": "package.json dependencies",
    _NPM + "configuring-npm/package-json#engines": "package.json engines",
    _NPM + "using-npm/scripts": "scripts",
    "https://semver.org/": "Semantic Versioning 2.0.0",
    "https://www.typescriptlang.org/tsconfig/strict.html": "strict",
    "https://www.typescriptlang.org/docs/handbook/release-notes/typescript-5-0.html#decorators":
        "TypeScript 5.0 decorators",
    "https://www.typescriptlang.org/tsconfig/experimentalDecorators.html": "experimentalDecorators",
    _COMPLEXITY + "#cyclomatic-complexity-and-line-numbers": "Cyclomatic complexity and line numbers",
    _COMPLEXITY + "#the-magic-number": "Cyclomatic complexity, the magic number",
    _ESLINT + "max-lines": "max-lines",
    _ESLINT + "complexity": "complexity",
}

_SITES = {
    "learn.microsoft.com": "MS Learn",
    "vite.dev": "Vite",
    "docs.npmjs.com": "npm",
    "semver.org": "semver",
    "www.typescriptlang.org": "TypeScript",
    "eslint.org": "ESLint",
}


def _site(url: str) -> str:
    host = urlparse(url).netloc
    if host == "github.com":
        return {"gitleaks": "gitleaks"}[urlparse(url).path.split("/")[1]]
    return _SITES[host]


def _sources(rule: dict) -> str:
    """One line per site, its links in catalog order: `MS Learn: [a](u) · [b](u)<br>npm: [c](u)`."""
    by_site: dict[str, list[str]] = {}
    for url in rule.get("source_urls", []):
        by_site.setdefault(_site(url), []).append(f"[{TITLES[url]}]({url})")
    return "<br>".join(f"{site}: {' · '.join(links)}" for site, links in by_site.items())


def _escape(text: str) -> str:
    """A description is table text: a pipe would end the cell, and <AuthGate> would be read as HTML."""
    return text.replace("|", "\\|").replace("<", "&lt;").replace(">", "&gt;")


def _settings(rule: dict) -> str:
    def shown(value: object) -> str:
        return ", ".join(f"`{item}`" for item in value) if isinstance(value, list) else str(value)
    return "<br>".join(f"`{name}`: {shown(value)}" for name, value in rule.get("settings", {}).items())


def _table(rules: list[dict]) -> str:
    rows = [f"| {r['id']} | {r['name']} | {r['severity']} | {_escape(r['description'])} | {_settings(r)} | "
            f"{_sources(r)} |" for r in rules]
    return ("| Rule | Name | Severity | What it checks and the fix | Values | Sources |\n"
            "|------|------|----------|----------------------------|--------|---------|\n" + "\n".join(rows))


def render() -> str:
    rules = json.loads(CATALOG.read_text(encoding="utf-8"))["rules"]
    active = [r for r in rules if r.get("status", "active") == "active"]
    planned = [r for r in rules if r.get("status") == "planned"]
    template = TEMPLATE.read_text(encoding="utf-8")
    return template.replace("{{RULES}}", _table(active)).replace("{{PLANNED}}", _table(planned))


if __name__ == "__main__":
    text = render()
    if "--check" in sys.argv:
        sys.exit(0 if DOC.exists() and DOC.read_text(encoding="utf-8") == text else 1)
    DOC.write_text(text, encoding="utf-8", newline="\n")
