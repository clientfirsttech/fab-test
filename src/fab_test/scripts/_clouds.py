"""The one table of Azure clouds: where each one's APIs, sign-in and tokens live.

Every host and token audience fab-test sends a request or a credential to is
written here and nowhere else (``tests/test_clouds.py`` greps ``src/`` for
strays). Values come from Microsoft Learn (see ``tasks/archive/2026-12-10-cloud-endpoints-epic.md``
for the pages); ``verified`` says whether a live tenant of that cloud has
confirmed them, so a documentation-only row is never presented as proven.

An unknown cloud is an error, never ``public``: a mistyped cloud would
otherwise send a government credential to a commercial host.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import urlsplit

# Microsoft Cloud Deutschland closed; its customers moved to the public cloud.
_RETIRED = {"germany": "public"}
_WARNED: set[str] = set()


class CloudError(ValueError):
    """A cloud name fab-test can't use; the CLI turns it into exit code 2."""


@dataclass(frozen=True)
class Cloud:
    name: str
    authority: str  # Microsoft Entra sign-in
    powerbi_api: str
    powerbi_app: str
    fabric_api: str | None  # None: Microsoft documents no Fabric REST API in this cloud
    powerbi_audience: str  # token audience for the Power BI API; fab-test also uses it for Fabric calls
    verified: bool  # confirmed against a live tenant of this cloud

    @property
    def powerbi_scope(self) -> str:
        return f"{self.powerbi_audience}/.default"

    @property
    def fabric_scope(self) -> str:
        """Scope for the Fabric REST API; a cloud with none falls back to the Power BI scope."""
        return f"{self.fabric_api}/.default" if self.fabric_api else self.powerbi_scope

    @property
    def authority_host(self) -> str:
        """The authority as the bare host azure-identity's ``authority=`` takes."""
        return urlsplit(self.authority).netloc


CLOUDS: dict[str, Cloud] = {
    "public": Cloud(
        "public", "https://login.microsoftonline.com", "https://api.powerbi.com", "https://app.powerbi.com",
        "https://api.fabric.microsoft.com", "https://analysis.windows.net/powerbi/api", verified=True),
    # GCC signs in through commercial Entra; GCC High and DoD use Entra for US Government.
    "usgov": Cloud(
        "usgov", "https://login.microsoftonline.com", "https://api.powerbigov.us", "https://app.powerbigov.us",
        None, "https://analysis.usgovcloudapi.net/powerbi/api", verified=False),
    "usgovhigh": Cloud(
        "usgovhigh", "https://login.microsoftonline.us", "https://api.high.powerbigov.us",
        "https://app.high.powerbigov.us", "https://highapi.fabric.microsoft.us",
        "https://high.analysis.usgovcloudapi.net/powerbi/api", verified=False),
    "usgovdod": Cloud(
        "usgovdod", "https://login.microsoftonline.us", "https://api.mil.powerbigov.us",
        "https://app.mil.powerbigov.us", None, "https://mil.analysis.usgovcloudapi.net/powerbi/api",
        verified=False),
    "china": Cloud(
        "china", "https://login.chinacloudapi.cn", "https://api.powerbi.cn", "https://app.powerbi.cn",
        None, "https://analysis.chinacloudapi.cn/powerbi/api", verified=False),
}


def resolve_cloud(spelling: str) -> Cloud:
    """The cloud a config value or ``--cloud`` spelling names, case-insensitively."""
    key = (spelling or "").strip().lower()
    if key in _RETIRED:
        if key not in _WARNED:
            _WARNED.add(key)
            print(f"warning: cloud '{key}' (Microsoft Cloud Deutschland) is closed; using '{_RETIRED[key]}'",
                  file=sys.stderr)
        key = _RETIRED[key]
    try:
        return CLOUDS[key]
    except KeyError:
        raise CloudError(f"unknown cloud '{spelling}'; accepted: {', '.join(CLOUDS)}") from None


def cloud_for(spelling: str | None) -> Cloud:
    """The named cloud, or the run's cloud (`run_cloud`) when none is named; never a silent ``public``."""
    return resolve_cloud(spelling) if spelling else run_cloud()


def fabric_api_root(cloud: Cloud) -> str:
    """The Fabric REST API root, or an error when the cloud has none."""
    if cloud.fabric_api is None:
        raise CloudError(f"cloud '{cloud.name}' has no Fabric REST API that Microsoft documents; "
                         "this check needs one")
    return cloud.fabric_api


def run_cloud(environ: Mapping[str, str] | None = None) -> Cloud:
    """The cloud a run targets: ``FABRIC_CLOUD``, else Playwright's older ``PLAYWRIGHT_CLOUD``, else public."""
    env = os.environ if environ is None else environ
    return resolve_cloud(env.get("FABRIC_CLOUD") or env.get("PLAYWRIGHT_CLOUD") or "public")


def cloud_note(environ: Mapping[str, str] | None = None) -> str:
    """One clause for `doctor` about the run's cloud; empty for plain public, which needs no comment."""
    try:
        cloud = run_cloud(environ)
    except CloudError as exc:
        return f"cloud: {exc}; set FABRIC_CLOUD to one of those"
    if cloud.name == "public":
        return ""
    parts = [f"cloud: {cloud.name}"]
    if not cloud.verified:
        parts.append("hosts from Microsoft's documentation, not yet confirmed against a live tenant")
    if cloud.fabric_api is None:
        parts.append("no Fabric REST API, so anything that lists or exports Fabric items can't run here")
    return "; ".join(parts)
