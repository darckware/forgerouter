"""Isolated tests for ForgeRouter ForgeAuth OIDC SSO (PKCE S256 + RS256 JWKS).

Uses ephemeral RSA-2048 keys, mocked httpx, and mocked storage — never touches production DB.
"""
from __future__ import annotations

import base64
import hashlib
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

import app.forgeauth_oidc as oidc
import app.main as main_mod


def _b64url_uint(n: int) -> str:
    b = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode("ascii")


def _generate_rsa_pair():
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub = priv.public_key().public_numbers()
    pem = priv.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    kid = "fr-test-kid-1"
    jwk = {
        "kty": "RSA",
        "use": "sig",
        "alg": "RS256",
        "kid": kid,
        "n": _b64url_uint(pub.n),
        "e": _b64url_uint(pub.e),
    }
    return pem, kid, jwk


def _patch_httpx(
    monkeypatch,
    *,
    priv_pem: bytes,
    kid: str,
    jwk: dict,
    sub: str,
    nonce_override: str | None = None,
    user_type: str = "admin",
    token_use: str = "id_token",
    extra_jwks: list[dict] | None = None,
    raw_id_token: str | None = None,
):
    captured: dict = {"jwks_calls": 0}

    class MockClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url, **kwargs):
            if url.endswith("/.well-known/jwks.json"):
                captured["jwks_calls"] += 1
                keys = list(extra_jwks or []) + [jwk]
                return httpx.Response(200, json={"keys": keys})
            return httpx.Response(404)

        def post(self, url, data=None, **kwargs):
            captured["token_request"] = dict(data or {})
            if raw_id_token is not None:
                return httpx.Response(200, json={"access_token": "tok", "token_type": "Bearer", "expires_in": 600, "id_token": raw_id_token})
            now = datetime.now(timezone.utc)
            nonce = nonce_override if nonce_override is not None else captured["expected_nonce"]
            id_token = jwt.encode(
                {
                    "iss": "https://forgeauth.darckware.net",
                    "sub": sub,
                    "aud": "FORGEROUTER",
                    "nonce": nonce,
                    "iat": int(now.timestamp()),
                    "exp": int((now + timedelta(minutes=5)).timestamp()),
                    "preferred_username": "marcelodarck",
                    "email": "marcelodarck@gmail.com",
                    "role": "admin",
                    "user_type": user_type,
                    "token_use": token_use,
                },
                priv_pem,
                algorithm="RS256",
                headers={"kid": kid},
            )
            return httpx.Response(200, json={"access_token": "tok", "token_type": "Bearer", "expires_in": 600, "id_token": id_token})

    monkeypatch.setattr(oidc.httpx, "Client", MockClient)
    return captured


def _enable_sso(monkeypatch):
    monkeypatch.setenv("FORGEAUTH_SSO_ENABLED", "true")
    monkeypatch.setenv("FORGEAUTH_ISSUER", "https://forgeauth.darckware.net")
    monkeypatch.setenv("FORGEAUTH_CLIENT_ID", "FORGEROUTER")
    monkeypatch.setenv("FORGEAUTH_REDIRECT_URI", "https://forgerouter.darckware.net/auth/forgeauth/callback")
    monkeypatch.setenv("RECAPTCHA_SECRET_KEY", "test-secret")
    monkeypatch.setenv("RECAPTCHA_SITE_KEY", "6Ld95bAtAAAAAMBOpGUnmijPkU9VgOEdd-SedWZQ")
    oidc._jwks_cache.clear()


def test_forgerouter_sso_config_start_and_happy_exchange(monkeypatch):
    _enable_sso(monkeypatch)
    identity_id = str(uuid.uuid4())
    priv_pem, kid, jwk = _generate_rsa_pair()
    captured = _patch_httpx(
        monkeypatch,
        priv_pem=priv_pem,
        kid=kid,
        jwk=jwk,
        sub=identity_id,
        extra_jwks=[{"kty": "RSA", "use": "enc", "alg": "RS256", "kid": "ignored-enc"}],
    )

    monkeypatch.setattr(
        main_mod,
        "find_user_by_forgeauth_identity_id",
        lambda uid: {
            "user_id": 1,
            "username": "marcelodarck",
            "must_change_password": False,
            "is_admin": True,
            "full_name": "Marcelo Darck",
            "profile_id": None,
            "avatar_data_url": None,
            "email": "marcelodarck@gmail.com",
        } if uid == identity_id else None,
    )
    monkeypatch.setattr(main_mod, "create_session", lambda uid, **kw: "session-token-123")
    monkeypatch.setattr(main_mod, "user_permissions", lambda u: {"agents": {"can_view": True}})

    client = TestClient(main_mod.app, base_url="https://forgerouter.darckware.net")
    headers = {"Origin": "https://forgerouter.darckware.net", "Sec-Fetch-Site": "same-origin"}

    cfg = client.get("/auth/forgeauth/config")
    assert cfg.status_code == 200
    assert cfg.json()["enabled"] is True
    assert cfg.json()["issuer"] == "https://forgeauth.darckware.net"
    assert cfg.json()["recaptcha_site_key"] == "6Ld95bAtAAAAAMBOpGUnmijPkU9VgOEdd-SedWZQ"

    start = client.post("/auth/forgeauth/start", headers=headers)
    assert start.status_code == 200
    assert start.headers.get("cache-control") == "no-store"
    auth_url = start.json()["authorize_url"]
    qs = parse_qs(urlsplit(auth_url).query)
    assert qs["client_id"] == ["FORGEROUTER"]
    assert qs["code_challenge_method"] == ["S256"]
    captured["expected_nonce"] = qs["nonce"][0]

    ex = client.post(
        "/auth/forgeauth/exchange",
        json={"code": "x" * 43, "state": qs["state"][0]},
        headers=headers,
    )
    assert ex.status_code == 200, ex.text
    assert ex.json()["token"] == "session-token-123"
    assert ex.json()["username"] == "marcelodarck"
    assert ex.headers.get("cache-control") == "no-store"
    assert any("forgerouter_oidc_tx=" in h and "Max-Age=0" in h for h in ex.headers.get_list("set-cookie"))
    # Non-sig JWK was filtered out
    assert oidc._jwks_cache.get_key("https://forgeauth.darckware.net", "ignored-enc") is None

    verifier = captured["token_request"]["code_verifier"]
    expected_challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
    assert expected_challenge == qs["code_challenge"][0]


def test_forgerouter_sso_security_rejections_and_cookie_deletion(monkeypatch):
    _enable_sso(monkeypatch)
    priv_pem, kid, jwk = _generate_rsa_pair()
    client = TestClient(main_mod.app, base_url="https://forgerouter.darckware.net")
    headers = {"Origin": "https://forgerouter.darckware.net", "Sec-Fetch-Site": "same-origin"}

    # 1) Cross-origin & same-site Login-CSRF rejected with 403 + no-store on /start and /exchange
    csrf_start = client.post(
        "/auth/forgeauth/start",
        headers={"Origin": "https://evil.example", "Sec-Fetch-Site": "cross-site"},
    )
    assert csrf_start.status_code == 403
    assert csrf_start.headers.get("cache-control") == "no-store"

    same_site = client.post(
        "/auth/forgeauth/start",
        headers={"Origin": "https://forgerouter.darckware.net", "Sec-Fetch-Site": "same-site"},
    )
    assert same_site.status_code == 403

    csrf_ex = client.post(
        "/auth/forgeauth/exchange",
        json={"code": "a" * 43, "state": "state12345678"},
        headers={"Origin": "https://evil.example", "Sec-Fetch-Site": "cross-site"},
    )
    assert csrf_ex.status_code == 403
    assert any("forgerouter_oidc_tx=" in h and "Max-Age=0" in h for h in csrf_ex.headers.get_list("set-cookie"))

    # 2) Strict production origin check rejects missing Origin
    monkeypatch.setenv("FORGEROUTER_FORCE_STRICT_ORIGIN", "1")
    no_origin = client.post("/auth/forgeauth/start")
    assert no_origin.status_code == 403
    monkeypatch.delenv("FORGEROUTER_FORCE_STRICT_ORIGIN", raising=False)

    # 3) Malformed/short code on /exchange still clears tx cookie + no-store (never 422 bypass)
    client.post("/auth/forgeauth/start", headers=headers)
    short_code = client.post("/auth/forgeauth/exchange", json={"code": "short", "state": "x"}, headers=headers)
    assert short_code.status_code == 400
    assert any("forgerouter_oidc_tx=" in h and "Max-Age=0" in h for h in short_code.headers.get_list("set-cookie"))
    assert short_code.headers.get("cache-control") == "no-store"

    # 4) State mismatch rejected with 400 AND clears transaction cookie
    client.post("/auth/forgeauth/start", headers=headers)
    bad_state = client.post(
        "/auth/forgeauth/exchange",
        json={"code": "y" * 43, "state": "wrong-state-123456"},
        headers=headers,
    )
    assert bad_state.status_code == 400
    assert any("forgerouter_oidc_tx=" in h and "Max-Age=0" in h for h in bad_state.headers.get_list("set-cookie"))

    # 5) Nonce mismatch -> 401
    captured = _patch_httpx(monkeypatch, priv_pem=priv_pem, kid=kid, jwk=jwk, sub=str(uuid.uuid4()), nonce_override="tampered-nonce")
    s_nonce = client.post("/auth/forgeauth/start", headers=headers)
    qs_n = parse_qs(urlsplit(s_nonce.json()["authorize_url"]).query)
    captured["expected_nonce"] = qs_n["nonce"][0]
    bad_nonce = client.post("/auth/forgeauth/exchange", json={"code": "n" * 43, "state": qs_n["state"][0]}, headers=headers)
    assert bad_nonce.status_code == 401

    # 6) Wrong token_use -> 401
    captured = _patch_httpx(monkeypatch, priv_pem=priv_pem, kid=kid, jwk=jwk, sub=str(uuid.uuid4()), token_use="access_token")
    s_tu = client.post("/auth/forgeauth/start", headers=headers)
    qs_tu = parse_qs(urlsplit(s_tu.json()["authorize_url"]).query)
    captured["expected_nonce"] = qs_tu["nonce"][0]
    bad_tu = client.post("/auth/forgeauth/exchange", json={"code": "t" * 43, "state": qs_tu["state"][0]}, headers=headers)
    assert bad_tu.status_code == 401

    # 7) Non-RS256 alg -> 401
    hs_tok = jwt.encode({"sub": str(uuid.uuid4()), "exp": 9999999999, "iat": 1}, "secret", algorithm="HS256", headers={"kid": kid})
    _patch_httpx(monkeypatch, priv_pem=priv_pem, kid=kid, jwk=jwk, sub=str(uuid.uuid4()), raw_id_token=hs_tok)
    s_alg = client.post("/auth/forgeauth/start", headers=headers)
    qs_alg = parse_qs(urlsplit(s_alg.json()["authorize_url"]).query)
    bad_alg = client.post("/auth/forgeauth/exchange", json={"code": "h" * 43, "state": qs_alg["state"][0]}, headers=headers)
    assert bad_alg.status_code == 401

    # 8) Unlinked user -> 403 + cookie cleared
    captured = _patch_httpx(monkeypatch, priv_pem=priv_pem, kid=kid, jwk=jwk, sub=str(uuid.uuid4()))
    monkeypatch.setattr(main_mod, "find_user_by_forgeauth_identity_id", lambda uid: None)
    start2 = client.post("/auth/forgeauth/start", headers=headers)
    qs2 = parse_qs(urlsplit(start2.json()["authorize_url"]).query)
    captured["expected_nonce"] = qs2["nonce"][0]
    unlinked = client.post("/auth/forgeauth/exchange", json={"code": "z" * 43, "state": qs2["state"][0]}, headers=headers)
    assert unlinked.status_code == 403
    assert any("forgerouter_oidc_tx=" in h and "Max-Age=0" in h for h in unlinked.headers.get_list("set-cookie"))

    # 9) Agent user_type & lia-agente local account rejected with 403
    lia_id = str(uuid.uuid4())
    captured = _patch_httpx(monkeypatch, priv_pem=priv_pem, kid=kid, jwk=jwk, sub=lia_id, user_type="user")
    monkeypatch.setattr(
        main_mod,
        "find_user_by_forgeauth_identity_id",
        lambda uid: {"user_id": 5, "username": "Lia-Agente", "must_change_password": False, "is_admin": False},
    )
    start3 = client.post("/auth/forgeauth/start", headers=headers)
    qs3 = parse_qs(urlsplit(start3.json()["authorize_url"]).query)
    captured["expected_nonce"] = qs3["nonce"][0]
    lia_resp = client.post("/auth/forgeauth/exchange", json={"code": "l" * 43, "state": qs3["state"][0]}, headers=headers)
    assert lia_resp.status_code == 403

    # 10) Callback GET route serves SPA HTML with Cache-Control: no-store & Referrer-Policy: no-referrer
    cb_page = client.get("/auth/forgeauth/callback?code=abc&state=xyz")
    assert cb_page.status_code == 200
    assert cb_page.headers.get("cache-control") == "no-store"
    assert cb_page.headers.get("referrer-policy") == "no-referrer"
