"""ForgeAuth OIDC client for ForgeRouter (Authorization Code + PKCE S256 + RS256 JWKS).

Security guarantees:
- PKCE S256 mandatory; state, nonce, and code_verifier live exclusively in a
  signed HttpOnly SameSite=Lax cookie signed with a domain-separated HMAC key.
- Back-channel HTTPS calls set follow_redirects=False and enforce HTTPS outside
  explicit development/test environments.
- ID token validation pins RS256, requires exp/iat/sub, verifies iss, aud,
  token_use='id_token', user_type != 'agent', constant-time nonce, and UUID sub.
- JWKS is cached in memory (5 min) behind a lock with a 15s cooldown on unknown kid.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlencode, urlsplit

import httpx
import jwt
from jwt.algorithms import RSAAlgorithm

OIDC_TX_COOKIE = "forgerouter_oidc_tx"
OIDC_TX_PURPOSE = "forgerouter_oidc_tx"
OIDC_TX_TTL_SECONDS = 300
_JWKS_CACHE_TTL_SECONDS = 300
_JWKS_REFRESH_COOLDOWN_SECONDS = 15
_DEV_TEST_ENVS = frozenset({"development", "dev", "test"})
_PROCESS_FALLBACK_KEY = secrets.token_hex(32)


class ForgeAuthOidcError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


@dataclass(frozen=True)
class VerifiedOidcIdentity:
    identity_id: uuid.UUID
    username: str | None
    email: str | None
    role: str | None


class _JwksCache:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._keys: dict[str, Any] = {}
        self._expires_at: float = 0.0
        self._last_refresh_at: float = 0.0
        self._issuer: str = ""

    def clear(self) -> None:
        with self._lock:
            self._keys = {}
            self._expires_at = 0.0
            self._last_refresh_at = 0.0
            self._issuer = ""

    def get_key(self, issuer: str, kid: str) -> Any | None:
        with self._lock:
            if self._issuer != issuer or time.monotonic() >= self._expires_at:
                return None
            return self._keys.get(kid)

    def can_refresh_now(self, issuer: str) -> bool:
        if self._issuer != issuer or time.monotonic() >= self._expires_at:
            return True
        return (time.monotonic() - self._last_refresh_at) >= _JWKS_REFRESH_COOLDOWN_SECONDS

    def put_keys(self, issuer: str, keys: list[dict[str, Any]]) -> None:
        parsed: dict[str, Any] = {}
        for k in keys:
            if not isinstance(k, dict):
                continue
            kid = k.get("kid")
            use = k.get("use")
            alg = k.get("alg")
            if (
                isinstance(kid, str)
                and kid
                and k.get("kty") == "RSA"
                and (use is None or use == "sig")
                and (alg is None or alg == "RS256")
            ):
                try:
                    parsed[kid] = RSAAlgorithm.from_jwk(json.dumps(k))
                except Exception:
                    continue
        now = time.monotonic()
        self._keys = parsed
        self._issuer = issuer
        self._expires_at = now + _JWKS_CACHE_TTL_SECONDS
        self._last_refresh_at = now


_jwks_cache = _JwksCache()


def is_sso_enabled() -> bool:
    return os.environ.get("FORGEAUTH_SSO_ENABLED", "").strip().lower() in ("1", "true", "yes")


def _is_dev_or_test() -> bool:
    env = os.environ.get("FORGEROUTER_ENV", os.environ.get("ENVIRONMENT", "")).strip().lower()
    return env in _DEV_TEST_ENVS or bool(os.environ.get("PYTEST_CURRENT_TEST"))


def _oidc_tx_signing_key() -> str:
    base = (
        os.environ.get("FORGEAUTH_TX_SECRET", "").strip()
        or os.environ.get("FORGEHUB_SSO_SECRET", "").strip()
        or _PROCESS_FALLBACK_KEY
    )
    return hashlib.sha256(f"forgerouter:oidc_tx:v1:{base}".encode("utf-8")).hexdigest()


def _base64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _pkce_s256_challenge(verifier: str) -> str:
    return _base64url(hashlib.sha256(verifier.encode("ascii")).digest())


def _is_allowed_oidc_url(url: str) -> bool:
    parts = urlsplit(url)
    if parts.username or parts.password or parts.fragment or parts.query:
        return False
    if parts.scheme == "https" and bool(parts.hostname):
        return True
    if _is_dev_or_test() and parts.scheme == "http" and parts.hostname in ("127.0.0.1", "localhost", "::1"):
        return True
    return False


def _validated_oidc_config() -> tuple[str, str, str]:
    issuer = os.environ.get("FORGEAUTH_ISSUER", "https://forgeauth.darckware.net").strip().rstrip("/")
    client_id = os.environ.get("FORGEAUTH_CLIENT_ID", "FORGEROUTER").strip()
    redirect_uri = os.environ.get(
        "FORGEAUTH_REDIRECT_URI", "https://forgerouter.darckware.net/auth/forgeauth/callback"
    ).strip()
    if not issuer or not _is_allowed_oidc_url(issuer):
        raise ForgeAuthOidcError("oidc_misconfigured", "ForgeAuth issuer inválido ou não configurado.", 503)
    if not client_id or not redirect_uri or not _is_allowed_oidc_url(redirect_uri):
        raise ForgeAuthOidcError("oidc_misconfigured", "Configuração OIDC do ForgeAuth incompleta.", 503)
    return issuer, client_id, redirect_uri


def configured_issuer() -> str | None:
    if not is_sso_enabled():
        return None
    issuer, _, _ = _validated_oidc_config()
    return issuer


def expected_app_origin() -> str:
    _, _, redirect_uri = _validated_oidc_config()
    parts = urlsplit(redirect_uri)
    return f"{parts.scheme}://{parts.netloc}".lower()


def create_authorize_transaction() -> tuple[str, str]:
    issuer, client_id, redirect_uri = _validated_oidc_config()

    state = _base64url(secrets.token_bytes(32))
    nonce = _base64url(secrets.token_bytes(32))
    code_verifier = _base64url(secrets.token_bytes(48))
    code_challenge = _pkce_s256_challenge(code_verifier)

    now = datetime.now(timezone.utc)
    tx_token = jwt.encode(
        {
            "purpose": OIDC_TX_PURPOSE,
            "state": state,
            "nonce": nonce,
            "code_verifier": code_verifier,
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(seconds=OIDC_TX_TTL_SECONDS)).timestamp()),
        },
        _oidc_tx_signing_key(),
        algorithm="HS256",
    )

    query = urlencode(
        {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "openid profile email",
            "state": state,
            "nonce": nonce,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
    )
    return f"{issuer}/oauth/authorize?{query}", tx_token


def decode_authorize_transaction(tx_cookie: str | None) -> dict[str, Any]:
    if not tx_cookie:
        raise ForgeAuthOidcError("oidc_tx_missing", "Sessão de autenticação SSO expirada ou ausente. Tente novamente.", 400)
    try:
        payload = jwt.decode(
            tx_cookie,
            _oidc_tx_signing_key(),
            algorithms=["HS256"],
            options={"require": ["exp", "iat"]},
        )
    except jwt.PyJWTError as exc:
        raise ForgeAuthOidcError("oidc_tx_invalid", "Sessão de autenticação SSO expirada ou inválida.", 400) from exc

    if payload.get("purpose") != OIDC_TX_PURPOSE:
        raise ForgeAuthOidcError("oidc_tx_invalid", "Transação SSO inválida.", 400)
    for field in ("state", "nonce", "code_verifier"):
        if not isinstance(payload.get(field), str) or not payload[field]:
            raise ForgeAuthOidcError("oidc_tx_invalid", "Transação SSO corrompida.", 400)
    return payload


def _fetch_jwks(issuer: str) -> None:
    jwks_url = f"{issuer}/.well-known/jwks.json"
    try:
        with httpx.Client(timeout=10.0, follow_redirects=False) as client:
            resp = client.get(jwks_url, headers={"Accept": "application/json"})
    except httpx.HTTPError as exc:
        raise ForgeAuthOidcError("oidc_provider_unreachable", "Não foi possível consultar as chaves públicas do ForgeAuth.", 502) from exc

    if resp.status_code != 200:
        raise ForgeAuthOidcError("oidc_jwks_failed", "Falha ao obter JWKS do ForgeAuth.", 502)

    try:
        data = resp.json()
    except ValueError as exc:
        raise ForgeAuthOidcError("oidc_jwks_invalid", "Resposta JWKS inválida do ForgeAuth.", 502) from exc

    keys = data.get("keys") if isinstance(data, dict) else None
    if not isinstance(keys, list) or not keys:
        raise ForgeAuthOidcError("oidc_jwks_empty", "JWKS do ForgeAuth sem chaves públicas válidas.", 502)
    _jwks_cache.put_keys(issuer, keys)


def _resolve_signing_key(issuer: str, kid: str) -> Any:
    cached = _jwks_cache.get_key(issuer, kid)
    if cached is not None:
        return cached
    with _jwks_cache._lock:
        if _jwks_cache._issuer == issuer and time.monotonic() < _jwks_cache._expires_at and kid in _jwks_cache._keys:
            return _jwks_cache._keys[kid]
        if not _jwks_cache.can_refresh_now(issuer):
            raise ForgeAuthOidcError("oidc_unknown_kid", "Chave de assinatura do ForgeAuth não reconhecida.", 401)
        _fetch_jwks(issuer)
        refreshed = _jwks_cache._keys.get(kid)
        if refreshed is None:
            raise ForgeAuthOidcError("oidc_unknown_kid", "Chave de assinatura do ForgeAuth não reconhecida.", 401)
        return refreshed


def exchange_code_and_verify(*, code: str, state: str, tx_cookie: str | None) -> VerifiedOidcIdentity:
    issuer, client_id, redirect_uri = _validated_oidc_config()

    tx = decode_authorize_transaction(tx_cookie)
    expected_state = str(tx["state"])
    expected_nonce = str(tx["nonce"])
    code_verifier = str(tx["code_verifier"])

    if not code or len(code) > 256 or not state or not hmac.compare_digest(state, expected_state):
        raise ForgeAuthOidcError("oidc_state_mismatch", "Validação anti-CSRF (state) do login SSO falhou.", 400)

    token_url = f"{issuer}/api/v1/oidc/token"
    try:
        with httpx.Client(timeout=10.0, follow_redirects=False) as client:
            resp = client.post(
                token_url,
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "client_id": client_id,
                    "redirect_uri": redirect_uri,
                    "code_verifier": code_verifier,
                },
                headers={"Accept": "application/json"},
            )
    except httpx.HTTPError as exc:
        raise ForgeAuthOidcError("oidc_provider_unreachable", "ForgeAuth indisponível durante a validação do login.", 502) from exc

    if resp.status_code != 200:
        raise ForgeAuthOidcError("oidc_token_exchange_failed", "Código de autorização inválido, expirado ou já utilizado.", 401)

    try:
        token_body = resp.json()
    except ValueError as exc:
        raise ForgeAuthOidcError("oidc_invalid_response", "Resposta inválida do ForgeAuth.", 502) from exc

    id_token = token_body.get("id_token") if isinstance(token_body, dict) else None
    if not isinstance(id_token, str) or not id_token:
        raise ForgeAuthOidcError("oidc_missing_id_token", "ForgeAuth não retornou id_token.", 502)

    try:
        header = jwt.get_unverified_header(id_token)
    except jwt.PyJWTError as exc:
        raise ForgeAuthOidcError("oidc_invalid_id_token", "Cabeçalho do id_token inválido.", 401) from exc

    if header.get("alg") != "RS256" or not isinstance(header.get("kid"), str) or not header["kid"]:
        raise ForgeAuthOidcError("oidc_invalid_id_token", "Algoritmo ou kid do id_token inválido.", 401)

    pub_key = _resolve_signing_key(issuer, header["kid"])
    try:
        claims = jwt.decode(
            id_token,
            pub_key,
            algorithms=["RS256"],
            audience=client_id,
            issuer=issuer,
            options={"require": ["exp", "iat", "sub"]},
        )
    except jwt.PyJWTError as exc:
        raise ForgeAuthOidcError("oidc_invalid_id_token", "Assinatura ou validade do id_token inválida.", 401) from exc

    if claims.get("token_use") != "id_token":
        raise ForgeAuthOidcError("oidc_invalid_id_token", "Tipo de token inválido.", 401)

    aud_claim = claims.get("aud")
    if isinstance(aud_claim, list) and len(aud_claim) > 1 and claims.get("azp") != client_id:
        raise ForgeAuthOidcError("oidc_invalid_id_token", "Authorized party (azp) incompatível.", 401)

    if str(claims.get("user_type") or "").strip().lower() == "agent":
        raise ForgeAuthOidcError("oidc_agent_forbidden", "Contas de agente não podem autenticar via SSO humano.", 403)

    token_nonce = claims.get("nonce")
    if not isinstance(token_nonce, str) or not hmac.compare_digest(token_nonce, expected_nonce):
        raise ForgeAuthOidcError("oidc_nonce_mismatch", "Falha na validação de nonce do login SSO.", 401)

    raw_sub = claims.get("sub")
    try:
        identity_id = uuid.UUID(str(raw_sub))
    except (ValueError, TypeError) as exc:
        raise ForgeAuthOidcError("oidc_invalid_sub", "Identificador de identidade OIDC inválido.", 401) from exc

    return VerifiedOidcIdentity(
        identity_id=identity_id,
        username=claims.get("preferred_username") if isinstance(claims.get("preferred_username"), str) else None,
        email=claims.get("email") if isinstance(claims.get("email"), str) else None,
        role=claims.get("role") if isinstance(claims.get("role"), str) else None,
    )
