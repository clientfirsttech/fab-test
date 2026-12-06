"""Sign-in goes to the run's cloud: authority host and token scope (Cloud Endpoints epic).

The Azure credential classes are faked because a real sign-in needs a tenant; no live test covers
a government cloud (no CI tenant exists for one), so the table's `verified` flag says so. The public
cloud is covered live by tests/test_analyzers_live.py.
"""

from __future__ import annotations

from typing import Any, ClassVar

import pytest

from fab_test.scripts import _clouds, _credentials, _service_export
from fab_test.scripts._clouds import CloudError
from fab_test.scripts.playwright_validation import fabric_service_client as fsc

PUBLIC_SCOPE = "https://analysis.windows.net/powerbi/api/.default"
HIGH_SCOPE = "https://high.analysis.usgovcloudapi.net/powerbi/api/.default"


class _Recorder:
    """Stands in for an azure-identity credential class; records how it was built and asked."""

    built: ClassVar[list[tuple[str, dict[str, Any]]]] = []
    asked: ClassVar[list[str]] = []

    def __init__(self, **kwargs: Any) -> None:
        type(self).built.append((type(self).__name__, kwargs))

    def get_token(self, scope: str) -> Any:
        type(self).asked.append(scope)
        return type("Token", (), {"token": "tok", "expires_on": 0})()


def _fake(monkeypatch: pytest.MonkeyPatch, *names: str) -> type[_Recorder]:
    recorder = type("Recorder", (_Recorder,), {"built": [], "asked": []})
    for name in names:
        monkeypatch.setattr(f"azure.identity.{name}", type(name, (recorder,), {}))
    return recorder


def _sp(cloud: str) -> fsc.ServicePrincipalCredentials:
    return fsc.ServicePrincipalCredentials(tenant_id="t", client_id="c", client_secret="s", cloud=cloud)


@pytest.mark.parametrize("cloud, host, scope", [
    ("public", "login.microsoftonline.com", PUBLIC_SCOPE),
    ("usgov", "login.microsoftonline.com", "https://analysis.usgovcloudapi.net/powerbi/api/.default"),
    ("usgovhigh", "login.microsoftonline.us", HIGH_SCOPE),
])
def test_given_a_service_principal_should_sign_in_at_its_clouds_authority_for_its_scope(
        monkeypatch: pytest.MonkeyPatch, cloud: str, host: str, scope: str) -> None:
    rec = _fake(monkeypatch, "ClientSecretCredential")
    fsc._authenticate_service_principal(_sp(cloud))
    (_, kwargs), = rec.built
    assert kwargs == {"tenant_id": "t", "client_id": "c", "client_secret": "s", "authority": host}
    assert rec.asked == [scope]


@pytest.mark.parametrize("cloud, host, scope", [
    ("public", "login.microsoftonline.com", PUBLIC_SCOPE),
    ("usgovhigh", "login.microsoftonline.us", HIGH_SCOPE),
])
def test_given_an_ambient_sign_in_should_use_the_clouds_authority_and_scope(
        monkeypatch: pytest.MonkeyPatch, cloud: str, host: str, scope: str) -> None:
    rec = _fake(monkeypatch, "DefaultAzureCredential")
    fsc._authenticate_ambient(cloud)
    (_, kwargs), = rec.built
    assert kwargs == {"authority": host}
    assert rec.asked == [scope]


def test_given_a_mistyped_cloud_should_refuse_before_any_sign_in(monkeypatch: pytest.MonkeyPatch) -> None:
    rec = _fake(monkeypatch, "ClientSecretCredential")
    with pytest.raises(CloudError, match="unknown cloud 'usgovv'"):
        fsc._authenticate_service_principal(_sp("usgovv"))
    assert rec.built == [] and rec.asked == []  # nothing was sent anywhere


def test_given_no_cloud_argument_should_build_the_client_for_the_runs_cloud(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    for var in ("FABRIC_TENANT_ID", "FABRIC_CLIENT_ID", "FABRIC_CLIENT_SECRET",
                "FABRIC_SERVICE_PRINCIPAL_ID", "FABRIC_SERVICE_PRINCIPAL_SECRET", "PLAYWRIGHT_CLOUD"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("FABRIC_CLOUD", "usgovhigh")
    rec = _fake(monkeypatch, "DefaultAzureCredential")
    client = fsc.build_fabric_service_client(env_file=tmp_path / "absent.env")
    (_, kwargs), = rec.built
    assert kwargs == {"authority": "login.microsoftonline.us"}
    assert rec.asked == [HIGH_SCOPE]
    assert client._api_root == "https://api.high.powerbigov.us"
    assert client._fabric_api_root == "https://highapi.fabric.microsoft.us"


def test_given_a_cloud_without_a_fabric_api_the_client_should_build_and_refuse_only_a_fabric_call(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    for var in ("FABRIC_TENANT_ID", "FABRIC_CLIENT_ID", "FABRIC_CLIENT_SECRET", "PLAYWRIGHT_CLOUD"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("FABRIC_CLOUD", "usgov")
    _fake(monkeypatch, "DefaultAzureCredential")
    client = fsc.build_fabric_service_client(env_file=tmp_path / "absent.env")  # builds: Power BI API still works
    assert client._api_root == "https://api.powerbigov.us"
    with pytest.raises(CloudError, match=r"usgov.*no Fabric REST API"):
        assert client._fabric_api_root


@pytest.mark.parametrize("cloud, host, scope", [
    ("public", "login.microsoftonline.com", "https://api.fabric.microsoft.com/.default"),
    ("usgovhigh", "login.microsoftonline.us", "https://highapi.fabric.microsoft.us/.default"),
    ("usgov", "login.microsoftonline.com", "https://analysis.usgovcloudapi.net/powerbi/api/.default"),  # no Fabric API
])
def test_given_an_interactive_sign_in_should_use_the_clouds_authority_and_fabric_scope(
        monkeypatch: pytest.MonkeyPatch, cloud: str, host: str, scope: str) -> None:
    rec = _fake(monkeypatch, "InteractiveBrowserCredential")
    monkeypatch.setenv("FABRIC_CLOUD", cloud)
    client = _service_export._interactive_client()
    (_, kwargs), = rec.built
    assert kwargs == {"authority": host}
    assert rec.asked == [scope]
    assert client._cloud == cloud


def test_given_telemetry_credentials_should_not_take_the_runs_cloud(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    """Telemetry writes to the user's own OneLake and Eventhouse endpoints, which need not sit in the run's
    cloud, and the OneLake host is a public-cloud literal (lakehouse_logger). Sending it a government
    token would be the bug this epic removes, so telemetry stays public-only until its host is in the table."""
    for var in ("FABRIC_TENANT_ID", "FABRIC_CLIENT_ID", "FABRIC_CLIENT_SECRET",
                "FABRIC_SERVICE_PRINCIPAL_ID", "FABRIC_SERVICE_PRINCIPAL_SECRET", "PLAYWRIGHT_CLOUD"):
        monkeypatch.delenv(var, raising=False)
    rec = _fake(monkeypatch, "DefaultAzureCredential")
    monkeypatch.setenv("FABRIC_CLOUD", "usgovdod")
    _credentials.build_azure_credential(env_file=tmp_path / "absent.env")
    (_, kwargs), = rec.built
    assert kwargs == {}


def test_given_auth_status_should_sign_in_at_the_runs_cloud(monkeypatch: pytest.MonkeyPatch) -> None:
    """`auth status` verifies the identity a run would use, so it must use the run's authority and audience."""
    from fab_test.scripts import fab_test_admin

    rec = _fake(monkeypatch, "DefaultAzureCredential")
    monkeypatch.delenv("PLAYWRIGHT_CLOUD", raising=False)
    monkeypatch.setenv("FABRIC_CLOUD", "usgovhigh")
    fab_test_admin._verify_ambient_credential()
    (_, kwargs), = rec.built
    assert kwargs == {"authority": "login.microsoftonline.us"}
    assert rec.asked == [HIGH_SCOPE]


def test_given_a_fabric_token_without_a_cloud_should_use_the_runs_cloud(monkeypatch: pytest.MonkeyPatch) -> None:
    """The service-export paths build `FabricToken(access_token)` bare; that must not mean public."""
    from fab_test.scripts.playwright_validation import config, service_client

    monkeypatch.delenv("PLAYWRIGHT_CLOUD", raising=False)
    monkeypatch.setenv("FABRIC_CLOUD", "usgovhigh")
    token = service_client.FabricToken("tok")
    assert config._api_root_for(token.cloud) == "https://api.high.powerbigov.us"
    assert config._fabric_api_root_for(token.cloud) == "https://highapi.fabric.microsoft.us"


def test_given_the_public_cloud_the_scope_helpers_match_what_shipped() -> None:
    """No behaviour change for commercial users: same Fabric scope as before the table."""
    assert _clouds.resolve_cloud("public").fabric_scope == "https://api.fabric.microsoft.com/.default"
    assert _clouds.resolve_cloud("usgov").fabric_scope == _clouds.resolve_cloud("usgov").powerbi_scope


@pytest.mark.parametrize("cloud", ["usgov", "usgovhigh", "usgovdod", "china"])
def test_given_a_non_public_cloud_the_data_agent_should_refuse_before_signing_in(
        monkeypatch: pytest.MonkeyPatch, cloud: str) -> None:
    """Microsoft's GCC High item list has no Data Agent, and no other non-public cloud documents one."""
    import argparse

    from fab_test.scripts import _data_agent_run
    from fab_test.scripts._service_export import ServiceExportError

    rec = _fake(monkeypatch, "DefaultAzureCredential", "ClientSecretCredential")
    monkeypatch.setenv("FABRIC_CLOUD", cloud)
    with pytest.raises(ServiceExportError, match=rf"Data Agent.*'{cloud}'.*FABRIC_CLOUD") as caught:
        _data_agent_run._client(argparse.Namespace())
    assert caught.value.code == 2
    assert rec.built == []  # refused before any sign-in


def test_given_the_data_agent_urls_should_come_from_the_public_row_of_the_table() -> None:
    from fab_test.scripts._data_agent_resolution import data_agent_base_url

    assert data_agent_base_url("w", "i") == (
        f"{_clouds.CLOUDS['public'].fabric_api}/v1/workspaces/w/dataagents/i/aiassistant/openai")
