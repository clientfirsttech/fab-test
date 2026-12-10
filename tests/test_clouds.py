"""The one cloud table (Cloud Endpoints epic): hosts, sign-in authority and token audience per cloud."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from fab_test.scripts import _clouds
from fab_test.scripts._clouds import CloudError, fabric_api_root, resolve_cloud

# Microsoft Learn, 2026-12-06 (see tasks/archive/2026-12-10-cloud-endpoints-epic.md for the pages).
EXPECTED = {
    "public": ("https://login.microsoftonline.com", "https://api.powerbi.com", "https://app.powerbi.com",
               "https://api.fabric.microsoft.com", "https://analysis.windows.net/powerbi/api"),
    "usgov": ("https://login.microsoftonline.com", "https://api.powerbigov.us", "https://app.powerbigov.us",
              None, "https://analysis.usgovcloudapi.net/powerbi/api"),
    "usgovhigh": ("https://login.microsoftonline.us", "https://api.high.powerbigov.us", "https://app.high.powerbigov.us",
                  "https://highapi.fabric.microsoft.us", "https://high.analysis.usgovcloudapi.net/powerbi/api"),
    "usgovdod": ("https://login.microsoftonline.us", "https://api.mil.powerbigov.us", "https://app.mil.powerbigov.us",
                 None, "https://mil.analysis.usgovcloudapi.net/powerbi/api"),
    "china": ("https://login.chinacloudapi.cn", "https://api.powerbi.cn", "https://app.powerbi.cn",
              None, "https://analysis.chinacloudapi.cn/powerbi/api"),
}


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_given_a_cloud_should_return_its_documented_hosts(name: str) -> None:
    authority, api, app, fabric, audience = EXPECTED[name]
    cloud = resolve_cloud(name)
    actual = (cloud.name, cloud.authority, cloud.powerbi_api, cloud.powerbi_app, cloud.fabric_api,
              cloud.powerbi_audience)
    assert actual == (name, authority, api, app, fabric, audience)


@pytest.mark.parametrize("spelling, name", [
    ("USGov", "usgov"), ("USGovHigh", "usgovhigh"), ("USGovDoD", "usgovdod"), ("China", "china"),
    ("PUBLIC", "public"), (" usgovhigh ", "usgovhigh"),
])
def test_given_any_accepted_spelling_should_resolve_the_same_cloud(spelling: str, name: str) -> None:
    assert resolve_cloud(spelling).name == name


def test_given_government_clouds_should_not_share_a_host() -> None:
    """GCC, GCC High and DoD were one host before; each field differs between every pair."""
    clouds = [resolve_cloud(n) for n in ("usgov", "usgovhigh", "usgovdod")]
    for field in ("powerbi_api", "powerbi_app", "powerbi_audience"):
        assert len({getattr(c, field) for c in clouds}) == 3, field


@pytest.mark.parametrize("spelling", ["unknown", "", "usgovernment", "public2"])
def test_given_an_unknown_cloud_should_refuse_naming_the_accepted_spellings(spelling: str) -> None:
    with pytest.raises(CloudError, match=r"unknown cloud.*public.*usgov.*usgovhigh.*usgovdod.*china"):
        resolve_cloud(spelling)


def test_given_germany_should_resolve_to_public_and_warn_once(capsys: pytest.CaptureFixture[str]) -> None:
    _clouds._WARNED.clear()  # the once-per-process memory, reset so this test sees the first warning
    assert resolve_cloud("germany").name == "public"
    assert resolve_cloud("Germany").name == "public"
    err = capsys.readouterr().err
    assert err.count("Microsoft Cloud Deutschland") == 1
    assert "public" in err


@pytest.mark.parametrize("name", ["usgov", "usgovdod", "china"])
def test_given_a_cloud_without_a_fabric_api_should_refuse_naming_the_cloud(name: str) -> None:
    with pytest.raises(CloudError, match=rf"{name}.*no Fabric REST API"):
        fabric_api_root(resolve_cloud(name))


def test_given_a_cloud_with_a_fabric_api_should_return_it() -> None:
    assert fabric_api_root(resolve_cloud("usgovhigh")) == "https://highapi.fabric.microsoft.us"


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_given_each_cloud_should_say_whether_a_live_tenant_confirmed_it(name: str) -> None:
    """Only public has run against a real tenant; the rest come from documentation."""
    assert resolve_cloud(name).verified is (name == "public")


def test_given_the_source_tree_should_hold_no_cloud_host_outside_the_table() -> None:
    """A host written elsewhere is how GCC High kept sending to GCC's API."""
    root = Path(__file__).resolve().parents[1] / "src" / "fab_test"
    pattern = re.compile(
        r"(analysis\.windows\.net|analysis\.usgovcloudapi|analysis\.chinacloudapi|login\.microsoftonline|"
        r"login\.chinacloudapi|api\.powerbi\.|app\.powerbi\.|powerbigov\.us|fabric\.microsoft\.|onelake\.dfs)")
    # Public-only destinations that are not the run's cloud, each with the reason it stays a literal.
    allowed = {
        "scripts/lakehouse_logger.py": "telemetry's OneLake endpoint is the user's own, public-only until tabled",
        "scripts/fabric_data_agent_provider.py": "a public-cloud allow-list of hosts a Data Agent token may reach",
        "scripts/fab_test_init.py": "a comment showing an Eventhouse URI",
    }
    offenders = sorted(
        f"{path.relative_to(root)}:{n}"
        for path in root.rglob("*.py")
        if path.name != "_clouds.py" and path.relative_to(root).as_posix() not in allowed
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if pattern.search(line) and not line.lstrip().startswith(("#", '"""', ">>>"))
    )
    assert offenders == [], f"hosts outside _clouds.py: {offenders}"


@pytest.mark.parametrize("env, name", [
    ({}, "public"),
    ({"PLAYWRIGHT_CLOUD": "usgov"}, "usgov"),
    ({"FABRIC_CLOUD": "usgovhigh"}, "usgovhigh"),
    ({"FABRIC_CLOUD": "usgovhigh", "PLAYWRIGHT_CLOUD": "usgov"}, "usgovhigh"),  # the general name wins
    ({"FABRIC_CLOUD": "", "PLAYWRIGHT_CLOUD": "china"}, "china"),  # an empty value is not an answer
])
def test_given_the_environment_should_name_the_runs_cloud(env: dict[str, str], name: str) -> None:
    assert _clouds.run_cloud(env).name == name


def test_given_a_mistyped_run_cloud_should_refuse_rather_than_use_public() -> None:
    with pytest.raises(CloudError, match="unknown cloud 'usgovv'"):
        _clouds.run_cloud({"FABRIC_CLOUD": "usgovv"})


@pytest.mark.parametrize("name, host", [
    ("public", "login.microsoftonline.com"), ("usgov", "login.microsoftonline.com"),
    ("usgovhigh", "login.microsoftonline.us"), ("china", "login.chinacloudapi.cn"),
])
def test_given_a_cloud_should_give_azure_identitys_authority_as_a_bare_host(name: str, host: str) -> None:
    """azure-identity takes `authority` as a host; a scheme in it breaks the sign-in URL."""
    assert resolve_cloud(name).authority_host == host
