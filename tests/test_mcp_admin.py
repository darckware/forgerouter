"""ForgeRouter administration over MCP (2026-09-28): admin allow-list, and tools that reuse
the /admin/* handlers with the caller's own token."""
import asyncio

import pytest
from fastapi.responses import JSONResponse
from mcp.server.mcpserver.exceptions import ToolError

import app.main as main
from app import admin_policy
from app.mcp_server import (
    add_provider,
    discover_provider_models,
    remove_provider,
    rescan_providers,
    resync_providers,
    sync_pricing,
    validate_provider,
)


class FakeContext:
    def __init__(self, token="athos-key"):
        self.headers = {"authorization": f"Bearer {token}"} if token else {}


def run(coro):
    return asyncio.run(coro)


# --- policy ---------------------------------------------------------------------------------

def test_default_admins_are_athos_and_hephaestus(monkeypatch):
    monkeypatch.delenv(admin_policy.ADMIN_AGENTS_ENV, raising=False)
    assert admin_policy.admin_agent_names() == {"athos", "hephaestus"}
    assert admin_policy.is_admin_agent("Athos") and admin_policy.is_admin_agent("HEPHAESTUS")
    assert not admin_policy.is_admin_agent("Lara")
    assert not admin_policy.is_admin_agent(None)


def test_admins_come_from_the_env_when_set(monkeypatch):
    monkeypatch.setenv(admin_policy.ADMIN_AGENTS_ENV, " Athos , ")
    assert admin_policy.admin_agent_names() == {"athos"}
    monkeypatch.setenv(admin_policy.ADMIN_AGENTS_ENV, "")
    assert admin_policy.admin_agent_names() == set()


def test_is_admin_token_accepts_session_or_admin_agent_only(monkeypatch):
    monkeypatch.delenv(admin_policy.ADMIN_AGENTS_ENV, raising=False)
    monkeypatch.setattr("app.storage.session_user", lambda t: {"username": "marcelo"} if t == "sess" else None)
    monkeypatch.setattr("app.storage.find_agent_by_key", lambda t: {"k-athos": "Athos", "k-lara": "Lara"}.get(t))
    assert admin_policy.is_admin_token("sess")
    assert admin_policy.is_admin_token("k-athos")
    assert not admin_policy.is_admin_token("k-lara")
    assert not admin_policy.is_admin_token("")


def _request(token):
    from starlette.requests import Request

    return Request({"type": "http", "method": "GET", "path": "/admin", "query_string": b"",
                    "headers": [(b"authorization", f"Bearer {token}".encode())]})


def test_require_admin_gives_403_to_a_non_admin_agent(monkeypatch):
    monkeypatch.delenv(admin_policy.ADMIN_AGENTS_ENV, raising=False)
    monkeypatch.setattr(main, "session_user", lambda t: None)
    monkeypatch.setattr(main, "find_agent_by_key", lambda t: {"k-athos": "Athos", "k-lara": "Lara"}.get(t))
    monkeypatch.setattr(main, "has_any_agent", lambda: True)
    assert main.require_admin(_request("k-athos")) is None
    refused = main.require_admin(_request("k-lara"))
    assert refused.status_code == 403
    assert main.require_admin(_request("unknown")).status_code == 401


# --- tools ----------------------------------------------------------------------------------

@pytest.mark.parametrize("call", [
    lambda: rescan_providers(FakeContext("k-lara")),
    lambda: resync_providers(FakeContext("k-lara")),
    lambda: sync_pricing(FakeContext("k-lara")),
    lambda: validate_provider(FakeContext("k-lara"), name="groq"),
    lambda: discover_provider_models(FakeContext("k-lara"), provider_name="groq"),
    lambda: remove_provider(FakeContext("k-lara"), name="groq", confirm=True),
    lambda: add_provider(FakeContext("k-lara"), name="new", base_url="https://x", api_key_env="NEW_KEY"),
])
def test_every_admin_tool_refuses_a_non_admin_agent(call, monkeypatch):
    monkeypatch.setattr("app.admin_policy.is_admin_token", lambda t: t != "k-lara")
    with pytest.raises(ToolError, match="admin agents"):
        run(call())


def test_rescan_calls_the_same_handler_with_the_callers_token(monkeypatch):
    monkeypatch.setattr("app.admin_policy.is_admin_token", lambda t: True)
    seen = {}

    def fake_handler(request):
        seen["auth"] = request.headers.get("authorization")
        return {"summary": {"total": 3, "healthy": 2}}

    monkeypatch.setattr(main, "admin_provider_rescan", fake_handler)
    result = run(rescan_providers(FakeContext("athos-key")))
    assert result == {"summary": {"total": 3, "healthy": 2}}
    assert seen["auth"] == "Bearer athos-key"


def test_handler_error_response_becomes_a_tool_error(monkeypatch):
    monkeypatch.setattr("app.admin_policy.is_admin_token", lambda t: True)
    monkeypatch.setattr(
        main, "admin_provider_validate",
        lambda name, request: JSONResponse(status_code=404, content={"error": {"message": f"Provider not found: {name}"}}),
    )
    with pytest.raises(ToolError, match="404.*Provider not found: ghost"):
        run(validate_provider(FakeContext(), name="ghost"))


def test_add_provider_never_takes_a_key_and_requires_the_env_var(monkeypatch):
    monkeypatch.setattr("app.admin_policy.is_admin_token", lambda t: True)
    monkeypatch.delenv("NEW_PROVIDER_KEY", raising=False)
    with pytest.raises(ToolError, match="not set in ForgeRouter's environment"):
        run(add_provider(FakeContext(), name="new", base_url="https://api.new/v1", api_key_env="NEW_PROVIDER_KEY"))
    with pytest.raises(ToolError, match="api_key_env is required"):
        run(add_provider(FakeContext(), name="new", base_url="https://api.new/v1"))


def test_add_provider_discovers_saves_and_enables_only_healthy(monkeypatch):
    monkeypatch.setattr("app.admin_policy.is_admin_token", lambda t: True)
    monkeypatch.setenv("NEW_PROVIDER_KEY", "sk-test")
    saved = {}
    monkeypatch.setattr(main, "admin_provider_discover_models", lambda payload, request: {
        "models": [
            {"id": "good-1", "capabilities": ["text"], "health": {"status": "healthy"}},
            {"id": "bad-1", "capabilities": ["text"], "health": {"status": "unhealthy"}},
        ],
        "total": 2, "healthy": 1, "excluded_paid": 0,
    })

    def fake_upsert(name, payload, request):
        saved["name"], saved["payload"] = name, payload
        return {"status": "saved", "provider": name}

    monkeypatch.setattr(main, "admin_provider_upsert", fake_upsert)
    result = run(add_provider(FakeContext(), name="new", base_url="https://api.new/v1", api_key_env="NEW_PROVIDER_KEY"))
    assert result["models"] == 2 and result["enabled_models"] == 1
    payload = saved["payload"]
    assert payload.api_key == "" and payload.api_key_env == "NEW_PROVIDER_KEY"
    assert {m.id: m.enabled for m in payload.models} == {"new/good-1": True, "new/bad-1": False}


def test_remove_provider_needs_confirmation(monkeypatch):
    monkeypatch.setattr("app.admin_policy.is_admin_token", lambda t: True)
    called = {}
    monkeypatch.setattr(main, "admin_provider_delete", lambda name, request: called.setdefault("name", name) and {"status": "deleted", "provider": name})
    preview = run(remove_provider(FakeContext(), name="groq"))
    assert preview["status"] == "confirm_required" and "name" not in called
    assert run(remove_provider(FakeContext(), name="groq", confirm=True)) == {"status": "deleted", "provider": "groq"}


def test_muse_can_add_provider_via_vault_secret_id_only(monkeypatch):
    import socket
    import app.main as main

    secret_uuid = "11111111-2222-3333-4444-555555555555"
    monkeypatch.setattr("app.admin_policy.is_admin_token", lambda token: False)
    monkeypatch.setattr("app.admin_policy.can_add_vault_provider_token", lambda token: token == "muse-key")
    monkeypatch.setattr("app.storage.find_agent_by_key", lambda token: "muse" if token == "muse-key" else None)
    monkeypatch.setattr("app.storage.db_providers_with_models", lambda: [
        {"name": "openai", "auth_config": {}},
        {"name": "athos-vault", "auth_config": {"vault_secret_id": secret_uuid, "created_by": "athos"}},
    ])
    monkeypatch.setattr("app.vault_client.reveal_vault_secret", lambda sid: "sk-from-vault-only")

    def fake_getaddrinfo(host, port, *args, **kwargs):
        if host in ("127.1", "0177.0.0.1", "127.0.0.1.nip.io"):
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port))]
        if host == "meta.evil.example":
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("169.254.169.254", port))]
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]

    monkeypatch.setattr("app.mcp_server.socket.getaddrinfo", fake_getaddrinfo)

    captured: dict = {}

    def fake_discover(payload, request):
        assert request.scope.get("forgerouter_internal_vault_provider_add") is True
        captured["discover_api_key"] = payload.api_key
        return {
            "total": 1, "healthy": 1, "excluded_paid": 0,
            "models": [{"id": "llama-3", "capabilities": ["text"], "health": {"status": "healthy"}}],
        }

    def fake_upsert(name, payload, request):
        assert request.scope.get("forgerouter_internal_vault_provider_add") is True
        captured["upsert_auth_config"] = payload.auth_config
        captured["upsert_api_key"] = payload.api_key
        return {"status": "ok", "provider": name}

    monkeypatch.setattr(main, "admin_provider_discover_models", fake_discover)
    monkeypatch.setattr(main, "admin_provider_upsert", fake_upsert)

    muse_ctx = FakeContext(token="muse-key")

    # 1. muse CANNOT use api_key_env (blocks .env probing)
    with pytest.raises(ToolError, match="api_key_env"):
        run(add_provider(muse_ctx, name="newprov", base_url="https://api.example.com/v1", api_key_env="OPENAI_API_KEY"))

    # 2. muse CANNOT overwrite an existing non-vault provider OR an admin-created vault provider
    with pytest.raises(ToolError, match="Only admin agents"):
        run(add_provider(muse_ctx, name="openai", base_url="https://api.groq.com/openai/v1", vault_secret_id=secret_uuid))
    with pytest.raises(ToolError, match="Only admin agents"):
        run(add_provider(muse_ctx, name="athos-vault", base_url="https://api.groq.com/openai/v1", vault_secret_id=secret_uuid))

    # 3. muse CANNOT call remove_provider
    with pytest.raises(ToolError):
        run(remove_provider(muse_ctx, name="openai", confirm=True))

    # 4. Other non-admin agents CANNOT use vault_secret_id
    other_ctx = FakeContext(token="other-agent-key")
    with pytest.raises(ToolError):
        run(add_provider(other_ctx, name="newprov", base_url="https://api.example.com/v1", vault_secret_id=secret_uuid))

    # 4b. muse CANNOT target http://, userinfo, internal hostnames, raw/non-canonical IPs, or DNS->non-global IPs
    for bad_url in (
        "http://api.groq.com/openai/v1",
        "https://user:pass@api.groq.com/openai/v1",
        "https://host.docker.internal:4200/v1",
        "https://127.0.0.1/v1",
        "https://127.1/v1",
        "https://0177.0.0.1/v1",
        "https://127.0.0.1.nip.io/v1",
        "https://meta.evil.example/v1",
        "https://169.254.169.254/latest/meta-data",
    ):
        with pytest.raises(ToolError, match="base_url"):
            run(add_provider(muse_ctx, name="ssrf-test", base_url=bad_url, vault_secret_id=secret_uuid))

    # 5. muse CAN add a new provider via vault_secret_id (never leaks raw key in response)
    res = run(add_provider(muse_ctx, name="groq-muse", base_url="https://api.groq.com/openai/v1", vault_secret_id=secret_uuid))
    assert res["provider"] == "groq-muse"
    assert res["vault_secret_id"] == secret_uuid
    assert res["enabled_models"] == 1
    assert captured["discover_api_key"] == "sk-from-vault-only"
    assert captured["upsert_api_key"] == "sk-from-vault-only"
    assert captured["upsert_auth_config"] == {"vault_secret_id": secret_uuid, "created_by": "muse"}
    assert "sk-from-vault-only" not in str(res)

    # 6. Error-body echo redaction: if upstream echoes the revealed key in an error, redact it
    def fake_discover_echo(payload, request):
        from fastapi.responses import JSONResponse
        return JSONResponse(status_code=401, content={"error": {"message": f"Invalid key: {payload.api_key}"}})

    monkeypatch.setattr(main, "admin_provider_discover_models", fake_discover_echo)
    with pytest.raises(ToolError) as exc_info:
        run(add_provider(muse_ctx, name="groq-muse", base_url="https://api.groq.com/openai/v1", vault_secret_id=secret_uuid))
    assert "sk-from-vault-only" not in str(exc_info.value)
    assert "[REDACTED]" in str(exc_info.value)

    # 7. Fail-closed if db_providers_with_models() fails during non-admin check
    def _boom():
        raise RuntimeError("db down")

    monkeypatch.setattr("app.storage.db_providers_with_models", _boom)
    with pytest.raises(ToolError, match="Unable to verify existing providers"):
        run(add_provider(muse_ctx, name="groq-muse", base_url="https://api.groq.com/openai/v1", vault_secret_id=secret_uuid))
