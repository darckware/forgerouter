from __future__ import annotations

from fastapi.testclient import TestClient

from app.ip_access import (
    DEFAULT_POLICIES,
    classify_scope,
    evaluate_ip_access,
    extract_client_and_peer_ip,
    invalidate_ip_policy_cache,
    normalize_cidr,
    reset_login_rate_limiter,
)
from app.main import app

client = TestClient(app)


def test_normalize_cidr_ipv4_and_ipv6():
    assert normalize_cidr("95.111.252.124") == "95.111.252.124/32"
    assert normalize_cidr("100.64.0.5/10") == "100.64.0.0/10"
    assert normalize_cidr("::1") == "::1/128"


def test_extract_client_ip_blocks_spoofing_from_untrusted_peer():
    # Direct untrusted internet peer trying to spoof localhost via forwarded headers
    eff, peer = extract_client_and_peer_ip(
        "198.51.100.7",
        {"cf-connecting-ip": "127.0.0.1", "x-forwarded-for": "127.0.0.1", "x-real-ip": "127.0.0.1"},
    )
    assert eff == "198.51.100.7"
    assert peer == "198.51.100.7"


def test_extract_client_ip_honors_cf_connecting_ip_from_docker_gateway():
    # Traffic arriving from Cloudflare Tunnel via docker-proxy gateway 172.19.0.1
    eff, peer = extract_client_and_peer_ip(
        "172.19.0.1",
        {"cf-connecting-ip": "203.0.113.55", "x-forwarded-for": "203.0.113.55, 10.0.0.1"},
    )
    assert eff == "203.0.113.55"
    assert peer == "172.19.0.1"


def test_extract_client_ip_local_docker_without_forwarded_headers():
    eff, peer = extract_client_and_peer_ip("172.19.0.1", {})
    assert eff == "172.19.0.1"
    assert peer == "172.19.0.1"


def test_classify_scope_routes():
    assert classify_scope("/health") is None
    assert classify_scope("/assets/index.js") is None
    assert classify_scope("/v1/chat/completions") == "llm"
    assert classify_scope("/v1/models") == "llm"
    assert classify_scope("/mcp") == "mcp"
    assert classify_scope("/mcp/") == "mcp"
    assert classify_scope("/admin/security/ip-policy") == "admin"
    assert classify_scope("/auth/login") == "admin"


def test_evaluate_default_blocks_external_on_llm_and_mcp_allows_internal():
    # External IP blocked on llm & mcp by default
    d_llm = evaluate_ip_access(client_ip="203.0.113.55", peer_ip="172.19.0.1", scope="llm", policies=DEFAULT_POLICIES, rules=[])
    assert not d_llm.allowed
    assert d_llm.reason == "not_in_allowlist"

    d_mcp = evaluate_ip_access(client_ip="203.0.113.55", peer_ip="172.19.0.1", scope="mcp", policies=DEFAULT_POLICIES, rules=[])
    assert not d_mcp.allowed

    # Admin stays open in blocklist_only mode unless denied
    d_adm = evaluate_ip_access(client_ip="203.0.113.55", peer_ip="172.19.0.1", scope="admin", policies=DEFAULT_POLICIES, rules=[])
    assert d_adm.allowed

    # Server-local, Docker, and Tailscale allowed on llm & mcp
    for internal_ip in ("127.0.0.1", "172.19.0.1", "100.105.235.114", "::1"):
        res = evaluate_ip_access(client_ip=internal_ip, peer_ip="172.19.0.1", scope="llm", policies=DEFAULT_POLICIES, rules=[])
        assert res.allowed, f"Expected internal IP {internal_ip} to be allowed"


def test_evaluate_deny_precedence_over_allow_and_internal():
    rules = [
        {"rule_id": 1, "cidr": "203.0.113.0/24", "action": "allow", "scope": "llm", "enabled": True},
        {"rule_id": 2, "cidr": "203.0.113.55/32", "action": "deny", "scope": "all", "enabled": True},
    ]
    d_denied = evaluate_ip_access(client_ip="203.0.113.55", peer_ip="172.19.0.1", scope="llm", policies=DEFAULT_POLICIES, rules=rules)
    assert not d_denied.allowed
    assert d_denied.matched_rule_id == 2

    d_allowed = evaluate_ip_access(client_ip="203.0.113.56", peer_ip="172.19.0.1", scope="llm", policies=DEFAULT_POLICIES, rules=rules)
    assert d_allowed.allowed
    assert d_allowed.matched_rule_id == 1


def test_middleware_blocks_external_llm_and_mcp_requests(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    invalidate_ip_policy_cache()

    resp_llm = client.get("/v1/models", headers={"CF-Connecting-IP": "203.0.113.55"})
    assert resp_llm.status_code == 403
    assert resp_llm.json()["error"]["type"] == "ip_forbidden"
    assert resp_llm.json()["error"]["scope"] == "llm"

    resp_mcp = client.post("/mcp", headers={"CF-Connecting-IP": "203.0.113.55"})
    assert resp_mcp.status_code == 403
    assert resp_mcp.json()["error"]["type"] == "ip_forbidden"
    assert resp_mcp.json()["error"]["scope"] == "mcp"

    # /health stays exempt even from external IPs
    resp_health = client.get("/health", headers={"CF-Connecting-IP": "203.0.113.55"})
    assert resp_health.status_code == 200


def test_admin_security_endpoints_require_admin_session(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setattr("app.main.session_user", lambda tok: {"user_id": 2, "username": "viewer", "is_admin": False} if tok == "viewer-tok" else None)

    for method, path in [
        ("GET", "/admin/security/ip-policy"),
        ("GET", "/admin/security/ip-events"),
        ("GET", "/admin/security/sessions"),
        ("POST", "/admin/security/ip-test"),
    ]:
        resp = client.request(method, path, headers={"Authorization": "Bearer viewer-tok"}, json={"ip": "127.0.0.1", "scope": "llm"})
        assert resp.status_code == 403
        assert resp.json()["error"]["type"] == "admin_required"


def test_admin_security_self_lockout_and_loopback_guards(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    invalidate_ip_policy_cache()
    monkeypatch.setattr("app.main.session_user", lambda tok: {"user_id": 1, "username": "admin", "is_admin": True} if tok == "adm" else None)
    headers = {"Authorization": "Bearer adm", "CF-Connecting-IP": "198.51.100.42"}

    # Switching admin to allowlist_only without allowing caller's public IP must be rejected
    r_lock = client.put(
        "/admin/security/ip-policy/scope",
        headers=headers,
        json={"scope": "admin", "mode": "allowlist_only", "allow_internal_networks": True},
    )
    assert r_lock.status_code == 400
    assert r_lock.json()["error"]["type"] == "self_lockout_prevented"

    # Denying localhost loopback must be rejected
    r_loop = client.post(
        "/admin/security/ip-rules",
        headers=headers,
        json={"cidr": "127.0.0.0/8", "action": "deny", "scope": "llm", "description": "bad"},
    )
    assert r_loop.status_code == 400
    assert r_loop.json()["error"]["type"] == "loopback_protected"

    # Denying caller's own IP on admin must be rejected
    r_self = client.post(
        "/admin/security/ip-rules",
        headers=headers,
        json={"cidr": "198.51.100.42", "action": "deny", "scope": "admin", "description": "self"},
    )
    assert r_self.status_code == 400
    assert r_self.json()["error"]["type"] == "self_lockout_prevented"

    # Simulator works for admin
    r_sim = client.post(
        "/admin/security/ip-test",
        headers=headers,
        json={"ip": "203.0.113.55", "scope": "llm"},
    )
    assert r_sim.status_code == 200
    assert r_sim.json()["allowed"] is False


def test_sessions_listing_never_exposes_token(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://unused/unused")
    monkeypatch.setattr("app.main.session_user", lambda tok: {"user_id": 1, "username": "admin", "is_admin": True} if tok == "adm-secret-tok" else None)
    monkeypatch.setattr("app.main.touch_session_activity", lambda *a, **k: None)
    monkeypatch.setattr(
        "app.main.list_active_sessions",
        lambda current_token=None: [
            {
                "session_id": 10,
                "user_id": 1,
                "username": "admin",
                "full_name": "Marcelo",
                "is_admin": True,
                "profile_name": "",
                "ip_address": "198.51.100.1",
                "last_ip": "198.51.100.99",
                "ip_changed": True,
                "user_agent": "Mozilla/5.0 Chrome/130",
                "created_at": "2026-12-25T10:00:00+00:00",
                "last_seen_at": "2026-12-25T14:00:00+00:00",
                "expires_at": "2027-01-01T10:00:00+00:00",
                "is_current": True,
            }
        ],
    )
    resp = client.get("/admin/security/sessions", headers={"Authorization": "Bearer adm-secret-tok"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["stats"]["ip_changed_alerts"] == 1
    assert "token" not in body["sessions"][0]
    assert "adm-secret-tok" not in resp.text


def test_login_rate_limiter_triggers_429_after_10_failures(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    reset_login_rate_limiter()
    monkeypatch.setattr("app.main.ensure_default_user", lambda: None)
    monkeypatch.setattr("app.main.authenticate_user", lambda u, p: None)

    headers = {"CF-Connecting-IP": "198.51.100.88"}
    for _ in range(10):
        r = client.post("/auth/login", headers=headers, json={"username": "admin", "password": "wrong"})
        assert r.status_code == 401

    r11 = client.post("/auth/login", headers=headers, json={"username": "admin", "password": "wrong"})
    assert r11.status_code == 429
    assert r11.json()["error"]["type"] == "rate_limited"
    assert int(r11.headers["Retry-After"]) >= 1
    reset_login_rate_limiter()


def test_malformed_forwarded_header_from_trusted_proxy_fails_closed():
    eff, peer = extract_client_and_peer_ip("172.19.0.1", {"cf-connecting-ip": "not-an-ip"})
    assert eff == "invalid"
    assert peer == "172.19.0.1"

    decision = evaluate_ip_access(client_ip=eff, peer_ip=peer, scope="llm", policies=DEFAULT_POLICIES, rules=[])
    assert not decision.allowed
    assert decision.reason == "invalid_client_ip"


def test_xff_right_to_left_blocks_leftmost_spoofing():
    # External attacker sends X-Forwarded-For: 127.0.0.1; reverse proxy appends real client 203.0.113.77
    eff, _ = extract_client_and_peer_ip(
        "172.19.0.1",
        {"x-forwarded-for": "127.0.0.1, 203.0.113.77, 172.19.0.2"},
    )
    assert eff == "203.0.113.77"

    # Malformed XFF entry fails closed
    eff_bad, _ = extract_client_and_peer_ip("172.19.0.1", {"x-forwarded-for": "127.0.0.1, garbage"})
    assert eff_bad == "invalid"


def test_unrecognized_policy_mode_fails_closed():
    corrupt_policies = {"llm": {"scope": "llm", "mode": "corrupted_mode", "allow_internal_networks": True}}
    decision = evaluate_ip_access(client_ip="127.0.0.1", peer_ip="127.0.0.1", scope="llm", policies=corrupt_policies, rules=[])
    assert not decision.allowed
    assert decision.reason == "invalid_policy_mode"


def test_normalize_cidr_unmaps_ipv4_mapped_ipv6_and_rejects_zone_id():
    assert normalize_cidr("::ffff:203.0.113.55") == "203.0.113.55/32"
    assert normalize_cidr("::ffff:127.0.0.1") == "127.0.0.1/32"
    try:
        normalize_cidr("fe80::1%eth0")
        assert False, "Expected ValueError on zone ID"
    except ValueError:
        pass


def test_login_rate_limiter_blocks_password_spraying_per_ip(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    reset_login_rate_limiter()
    monkeypatch.setattr("app.main.ensure_default_user", lambda: None)
    monkeypatch.setattr("app.main.authenticate_user", lambda u, p: None)

    headers = {"CF-Connecting-IP": "198.51.100.99"}
    # 25 failed attempts across 25 different usernames from one IP
    for i in range(25):
        r = client.post("/auth/login", headers=headers, json={"username": f"user_{i}", "password": "wrong"})
        assert r.status_code == 401

    # 26th attempt with a brand-new username is still blocked by per-IP cap
    r26 = client.post("/auth/login", headers=headers, json={"username": "brand_new_user", "password": "wrong"})
    assert r26.status_code == 429
    reset_login_rate_limiter()


def test_self_lockout_guard_still_enforced_when_env_disable_is_set(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("FORGEROUTER_IP_CONTROL_DISABLED", "1")
    invalidate_ip_policy_cache()
    monkeypatch.setattr("app.main.session_user", lambda tok: {"user_id": 1, "username": "admin", "is_admin": True} if tok == "adm" else None)

    r = client.put(
        "/admin/security/ip-policy/scope",
        headers={"Authorization": "Bearer adm", "CF-Connecting-IP": "198.51.100.42"},
        json={"scope": "admin", "mode": "allowlist_only", "allow_internal_networks": True},
    )
    assert r.status_code == 400
    assert r.json()["error"]["type"] == "self_lockout_prevented"
