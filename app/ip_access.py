"""Fail-closed IP/CIDR access control, anti-spoofing IP extraction, and login rate limiting.

Design goals:
- Prevent external LLM (/v1/*) and MCP (/mcp*) leakage when ForgeRouter is reachable via a
  reverse proxy / Cloudflare Tunnel while keeping server-local apps (127.0.0.1, Docker bridges,
  Tailscale) working seamlessly.
- Never trust forwarded IP headers (CF-Connecting-IP, X-Real-IP, X-Forwarded-For) unless the
  actual TCP peer is a trusted local/Docker proxy.
- Fail closed on malformed forwarded headers or unrecognized policy modes.
- Right-to-left X-Forwarded-For traversal skipping trusted proxies (immune to leftmost spoofing).
- Non-blocking async policy reload + bounded async audit queue so external floods cannot
  freeze the asyncio event loop or exhaust Postgres connections.
"""
from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import dataclass
import hashlib
import ipaddress
import json
import os
import queue
import threading
import time
from typing import Any

IPAddress = ipaddress.IPv4Address | ipaddress.IPv6Address
IPNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network

VALID_SCOPES = ("llm", "mcp", "admin")
VALID_RULE_SCOPES = ("llm", "mcp", "admin", "all")
VALID_MODES = ("allowlist_only", "blocklist_only")
VALID_ACTIONS = ("allow", "deny")

# Server-local & private infrastructure networks allowed when `allow_internal_networks=True`.
INTERNAL_NETWORK_CIDRS: tuple[str, ...] = (
    "127.0.0.1/32",
    "::1/128",
    "172.16.0.0/12",  # Docker bridge networks
    "10.0.0.0/8",     # RFC1918 private LAN/container networks
    "192.168.0.0/16", # RFC1918 private LAN
    "100.64.0.0/10",  # Tailscale CGNAT mesh
)
INTERNAL_NETWORKS: tuple[IPNetwork, ...] = tuple(
    ipaddress.ip_network(cidr, strict=False) for cidr in INTERNAL_NETWORK_CIDRS
)

# Peers allowed to supply CF-Connecting-IP / X-Real-IP / X-Forwarded-For.
# Inside single-host Docker with host-side cloudflared -> 127.0.0.1:2100, docker-proxy NATs
# traffic through the container bridge gateway (can be tightened via FORGEROUTER_TRUSTED_PROXIES_ONLY).
_DEFAULT_TRUSTED_PROXY_CIDRS: tuple[str, ...] = (
    "127.0.0.1/32",
    "::1/128",
    "172.16.0.0/12",
)

DEFAULT_POLICIES: dict[str, dict[str, Any]] = {
    "llm": {"scope": "llm", "mode": "allowlist_only", "allow_internal_networks": True},
    "mcp": {"scope": "mcp", "mode": "allowlist_only", "allow_internal_networks": True},
    "admin": {"scope": "admin", "mode": "blocklist_only", "allow_internal_networks": True},
}


@dataclass(frozen=True)
class AccessDecision:
    allowed: bool
    scope: str
    client_ip: str
    peer_ip: str
    reason: str
    matched_rule_id: int | None = None


def _unmap_ipv4(addr: IPAddress) -> IPAddress:
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        return addr.ipv4_mapped
    return addr


def normalize_cidr(raw: str) -> str:
    """Validate and canonicalize an IPv4/IPv6 address or CIDR block.

    Rejects IPv6 zone IDs (`%...`) and unmaps IPv4-mapped IPv6 addresses (`::ffff:x.x.x.x`)
    so rules always match canonicalized client IPs.
    """
    text = (raw or "").strip()
    if not text:
        raise ValueError("IP or CIDR is required")
    if "%" in text:
        raise ValueError("IPv6 zone identifiers (%) are not allowed")
    if "/" in text:
        ip_part, prefix_part = text.split("/", 1)
        addr = _unmap_ipv4(ipaddress.ip_address(ip_part.strip()))
        # If an IPv4-mapped IPv6 CIDR (e.g. ::ffff:10.0.0.0/104) was supplied, translate prefix
        orig_addr = ipaddress.ip_address(ip_part.strip())
        prefix_int = int(prefix_part.strip())
        if isinstance(orig_addr, ipaddress.IPv6Address) and orig_addr.ipv4_mapped:
            if prefix_int < 96 or prefix_int > 128:
                raise ValueError("Invalid IPv4-mapped IPv6 prefix length")
            prefix_int -= 96
        net = ipaddress.ip_network(f"{addr}/{prefix_int}", strict=False)
        return str(net)
    addr = _unmap_ipv4(ipaddress.ip_address(text))
    prefix = 32 if addr.version == 4 else 128
    net = ipaddress.ip_network(f"{addr}/{prefix}", strict=False)
    return str(net)


def is_loopback_cidr(canonical_cidr: str) -> bool:
    """Return True if a CIDR covers 127.0.0.1 or ::1."""
    net = ipaddress.ip_network(canonical_cidr, strict=False)
    if net.version == 4:
        return ipaddress.ip_address("127.0.0.1") in net
    return ipaddress.ip_address("::1") in net


def _parse_ip(raw: str | None) -> IPAddress | None:
    if not raw:
        return None
    text = raw.strip()
    if not text or "%" in text:
        return None
    # Strictly parse bracketed [ipv6] or [ipv6]:port
    if text.startswith("["):
        end = text.find("]")
        if end <= 1:
            return None
        rest = text[end + 1 :]
        if rest:
            if not rest.startswith(":"):
                return None
            port_str = rest[1:]
            if not port_str.isdigit() or not (1 <= int(port_str) <= 65535):
                return None
        text = text[1:end]
    elif text.count(":") == 1 and "." in text:
        host_part, port_str = text.split(":", 1)
        if not port_str.isdigit() or not (1 <= int(port_str) <= 65535):
            return None
        text = host_part
    try:
        return _unmap_ipv4(ipaddress.ip_address(text))
    except ValueError:
        return None


def _parse_networks(cidrs: list[str] | tuple[str, ...]) -> tuple[IPNetwork, ...]:
    nets: list[IPNetwork] = []
    for item in cidrs:
        text = item.strip()
        if not text:
            continue
        try:
            nets.append(ipaddress.ip_network(text, strict=False))
        except ValueError:
            continue
    return tuple(nets)


def trusted_proxy_networks() -> tuple[IPNetwork, ...]:
    override_only = os.environ.get("FORGEROUTER_TRUSTED_PROXIES_ONLY", "").strip()
    if override_only:
        return _parse_networks([x.strip() for x in override_only.split(",") if x.strip()])
    extra = os.environ.get("FORGEROUTER_TRUSTED_PROXIES", "")
    extra_list = [x.strip() for x in extra.split(",") if x.strip()]
    return _parse_networks(list(_DEFAULT_TRUSTED_PROXY_CIDRS) + extra_list)


def emergency_allowlist_networks() -> tuple[IPNetwork, ...]:
    raw = os.environ.get("FORGEROUTER_IP_ALLOWLIST_OVERRIDE", "")
    if not raw.strip():
        return ()
    return _parse_networks([x.strip() for x in raw.split(",") if x.strip()])


def is_ip_control_disabled() -> bool:
    return os.environ.get("FORGEROUTER_IP_CONTROL_DISABLED", "").strip().lower() in ("1", "true", "yes")


def _ip_in_networks(addr: IPAddress, nets: tuple[IPNetwork, ...]) -> bool:
    for net in nets:
        if addr.version == net.version and addr in net:
            return True
    return False


def join_raw_headers(header_pairs: list[tuple[bytes, bytes]] | list[tuple[str, str]]) -> dict[str, str]:
    """Join duplicate HTTP headers (like multiple X-Forwarded-For lines) with ', '."""
    out: dict[str, str] = {}
    for k, v in header_pairs:
        key = (k.decode("latin-1") if isinstance(k, bytes) else k).lower()
        val = v.decode("latin-1") if isinstance(v, bytes) else v
        if key in out:
            out[key] = f"{out[key]}, {val}"
        else:
            out[key] = val
    return out


def extract_client_and_peer_ip(peer_host: str | None, headers: dict[str, str]) -> tuple[str, str]:
    """Return (effective_client_ip, raw_peer_ip) with anti-spoofing proxy verification.

    Security guarantees:
    - Forwarded headers are honored ONLY when the TCP peer is in `trusted_proxy_networks()`
      (or the synthetic ASGI `testclient`).
    - If a trusted proxy sends a present/non-empty forwarded header that is malformed, we FAIL
      CLOSED (return `"invalid"`) rather than falling back to the trusted proxy's internal IP.
    - For `X-Forwarded-For`, hops are walked RIGHT-TO-LEFT skipping trusted proxies so an
      external attacker cannot spoof a leftmost `127.0.0.1` entry.
    """
    raw_peer = (peer_host or "").strip()
    is_testclient = raw_peer == "testclient"
    peer_addr = ipaddress.ip_address("127.0.0.1") if is_testclient else _parse_ip(raw_peer)
    peer_label = "127.0.0.1" if is_testclient else (str(peer_addr) if peer_addr else (raw_peer or "unknown"))

    proxy_nets = trusted_proxy_networks()
    trusted = is_testclient or (peer_addr is not None and _ip_in_networks(peer_addr, proxy_nets))
    if not trusted:
        return peer_label, peer_label

    low = {k.lower(): v for k, v in headers.items()}

    # 1. Cloudflare Tunnel authoritative header (strict: fail closed if present & malformed)
    raw_cf = low.get("cf-connecting-ip")
    if raw_cf is not None and raw_cf.strip():
        cf_ip = _parse_ip(raw_cf)
        if cf_ip is None:
            return "invalid", peer_label
        return str(cf_ip), peer_label

    # 2. X-Real-IP from trusted reverse proxy (strict: fail closed if present & malformed)
    raw_real = low.get("x-real-ip")
    if raw_real is not None and raw_real.strip():
        real_ip = _parse_ip(raw_real)
        if real_ip is None:
            return "invalid", peer_label
        return str(real_ip), peer_label

    # 3. X-Forwarded-For walked RIGHT-TO-LEFT skipping trusted proxies
    raw_xff = low.get("x-forwarded-for")
    if raw_xff is not None and raw_xff.strip():
        parts = [p.strip() for p in raw_xff.split(",") if p.strip()]
        if not parts:
            return "invalid", peer_label
        parsed_hops: list[IPAddress] = []
        for part in parts:
            hop = _parse_ip(part)
            if hop is None:
                return "invalid", peer_label
            parsed_hops.append(hop)
        # Walk right-to-left: first hop not in trusted proxies is the real external client
        for hop in reversed(parsed_hops):
            if not _ip_in_networks(hop, proxy_nets):
                return str(hop), peer_label
        # All hops were trusted proxies -> return the leftmost hop
        return str(parsed_hops[0]), peer_label

    return peer_label, peer_label


def classify_scope(path: str) -> str | None:
    """Classify HTTP path into security scope: 'llm', 'mcp', 'admin', or None (exempt)."""
    clean = path or "/"
    if clean == "/health":
        return None
    if clean.startswith("/assets/") or clean in ("/favicon.ico", "/favicon.png", "/favicon.svg"):
        return None
    if clean == "/v1" or clean.startswith("/v1/"):
        return "llm"
    if clean == "/mcp" or clean.startswith("/mcp/"):
        return "mcp"
    if clean == "/admin" or clean.startswith("/admin/") or clean == "/auth" or clean.startswith("/auth/"):
        return "admin"
    return None


def evaluate_ip_access(
    *,
    client_ip: str,
    peer_ip: str,
    scope: str,
    policies: dict[str, dict[str, Any]],
    rules: list[dict[str, Any]],
    ignore_env_disable: bool = False,
) -> AccessDecision:
    """Pure, deterministic, fail-closed evaluation of an IP against scope policy and rules."""
    if not ignore_env_disable and is_ip_control_disabled():
        return AccessDecision(True, scope, client_ip, peer_ip, "disabled_by_env")

    addr = _parse_ip(client_ip)
    if addr is None:
        return AccessDecision(False, scope, client_ip, peer_ip, "invalid_client_ip")

    # 1. Emergency override via environment variable
    if _ip_in_networks(addr, emergency_allowlist_networks()):
        return AccessDecision(True, scope, str(addr), peer_ip, "env_override_allow")

    # Filter enabled rules applicable to this scope
    applicable = [
        r for r in rules
        if r.get("enabled", True) and r.get("scope") in (scope, "all")
    ]

    # 2. Explicit DENY rules always win over allow rules & internal networks
    for r in applicable:
        if r.get("action") != "deny":
            continue
        try:
            net = ipaddress.ip_network(r["cidr"], strict=False)
        except ValueError:
            continue
        if addr.version == net.version and addr in net:
            return AccessDecision(
                False,
                scope,
                str(addr),
                peer_ip,
                f"denied_by_rule:{r['cidr']}",
                matched_rule_id=r.get("rule_id"),
            )

    policy = policies.get(scope) or DEFAULT_POLICIES.get(scope) or {
        "scope": scope,
        "mode": "allowlist_only",
        "allow_internal_networks": True,
    }
    mode = policy.get("mode")
    allow_internal = bool(policy.get("allow_internal_networks", True))

    # 3. Allowlist-only mode (default for llm and mcp)
    if mode == "allowlist_only":
        if allow_internal and _ip_in_networks(addr, INTERNAL_NETWORKS):
            return AccessDecision(True, scope, str(addr), peer_ip, "allowed_internal_network")
        for r in applicable:
            if r.get("action") != "allow":
                continue
            try:
                net = ipaddress.ip_network(r["cidr"], strict=False)
            except ValueError:
                continue
            if addr.version == net.version and addr in net:
                return AccessDecision(
                    True,
                    scope,
                    str(addr),
                    peer_ip,
                    f"allowed_by_rule:{r['cidr']}",
                    matched_rule_id=r.get("rule_id"),
                )
        return AccessDecision(False, scope, str(addr), peer_ip, "not_in_allowlist")

    # 4. Blocklist-only mode (explicit check — fail closed on any unknown mode)
    if mode == "blocklist_only":
        return AccessDecision(True, scope, str(addr), peer_ip, "allowed_blocklist_mode")

    return AccessDecision(False, scope, str(addr), peer_ip, "invalid_policy_mode")


# ---------------------------------------------------------------------------
# Cached policy snapshot (TTL 5s, negative-cache backoff on DB failure)
# ---------------------------------------------------------------------------

_CACHE_TTL_SECONDS = 5.0
_CACHE_ERROR_BACKOFF_SECONDS = 5.0
_cache_lock = threading.Lock()
_cache_state: dict[str, Any] = {
    "ts": 0.0,
    "err_ts": 0.0,
    "policies": None,
    "rules": None,
}


def invalidate_ip_policy_cache() -> None:
    with _cache_lock:
        _cache_state["ts"] = 0.0
        _cache_state["err_ts"] = 0.0


def load_cached_policy_snapshot() -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    """Load policies + rules from Postgres with a 5s cache and negative-cache backoff."""
    now = time.monotonic()
    with _cache_lock:
        if (
            _cache_state["policies"] is not None
            and _cache_state["rules"] is not None
            and (now - _cache_state["ts"]) < _CACHE_TTL_SECONDS
        ):
            return _cache_state["policies"], _cache_state["rules"]
        if (now - _cache_state["err_ts"]) < _CACHE_ERROR_BACKOFF_SECONDS:
            if _cache_state["policies"] is not None and _cache_state["rules"] is not None:
                return _cache_state["policies"], _cache_state["rules"]
            return {k: dict(v) for k, v in DEFAULT_POLICIES.items()}, []

    if not os.environ.get("DATABASE_URL"):
        return {k: dict(v) for k, v in DEFAULT_POLICIES.items()}, []

    try:
        from app.storage import list_ip_access_policies, list_ip_access_rules

        policies = list_ip_access_policies()
        rules = list_ip_access_rules()
        with _cache_lock:
            _cache_state["ts"] = time.monotonic()
            _cache_state["err_ts"] = 0.0
            _cache_state["policies"] = policies
            _cache_state["rules"] = rules
        return policies, rules
    except Exception:
        with _cache_lock:
            _cache_state["err_ts"] = time.monotonic()
            if _cache_state["policies"] is not None and _cache_state["rules"] is not None:
                return _cache_state["policies"], _cache_state["rules"]
        return {k: dict(v) for k, v in DEFAULT_POLICIES.items()}, []


async def load_cached_policy_snapshot_async() -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    """Fast-path cache hit on event loop; offload DB refresh to worker thread."""
    now = time.monotonic()
    with _cache_lock:
        if (
            _cache_state["policies"] is not None
            and _cache_state["rules"] is not None
            and (now - _cache_state["ts"]) < _CACHE_TTL_SECONDS
        ):
            return _cache_state["policies"], _cache_state["rules"]
        if (now - _cache_state["err_ts"]) < _CACHE_ERROR_BACKOFF_SECONDS:
            if _cache_state["policies"] is not None and _cache_state["rules"] is not None:
                return _cache_state["policies"], _cache_state["rules"]
            return {k: dict(v) for k, v in DEFAULT_POLICIES.items()}, []
    if not os.environ.get("DATABASE_URL"):
        return {k: dict(v) for k, v in DEFAULT_POLICIES.items()}, []
    return await asyncio.to_thread(load_cached_policy_snapshot)


# ---------------------------------------------------------------------------
# Bounded asynchronous audit event dispatcher (never blocks event loop)
# ---------------------------------------------------------------------------

_AUDIT_QUEUE_MAX = 256
_audit_queue: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=_AUDIT_QUEUE_MAX)
_audit_worker_started = False
_audit_worker_lock = threading.Lock()


def _audit_worker_loop() -> None:
    from app.storage import record_ip_access_event

    while True:
        item = _audit_queue.get()
        try:
            if os.environ.get("DATABASE_URL"):
                record_ip_access_event(**item)
        except Exception:
            pass
        finally:
            _audit_queue.task_done()


def enqueue_ip_access_event(
    *,
    client_ip: str,
    peer_ip: str,
    method: str,
    path: str,
    scope: str,
    reason: str,
    user_agent: str | None = None,
) -> None:
    """Non-blocking enqueue for audit logging; drops safely under flood saturation."""
    if not os.environ.get("DATABASE_URL"):
        return
    global _audit_worker_started
    if not _audit_worker_started:
        with _audit_worker_lock:
            if not _audit_worker_started:
                t = threading.Thread(target=_audit_worker_loop, name="ip-audit-worker", daemon=True)
                t.start()
                _audit_worker_started = True
    try:
        _audit_queue.put_nowait(
            {
                "client_ip": client_ip,
                "peer_ip": peer_ip,
                "method": method,
                "path": path[:256],
                "scope": scope,
                "reason": reason,
                "user_agent": (user_agent or "")[:300],
            }
        )
    except queue.Full:
        pass


# ---------------------------------------------------------------------------
# Bounded sliding-window login brute-force limiter (per IP+user AND per IP)
# ---------------------------------------------------------------------------

_LOGIN_WINDOW_SECONDS = 900.0  # 15 minutes
_LOGIN_MAX_USER_FAILURES = 10
_LOGIN_MAX_IP_FAILURES = 25
_LOGIN_MAX_TRACKED_KEYS = 5000
_login_lock = threading.Lock()
_login_user_failures: dict[str, deque[float]] = {}
_login_ip_failures: dict[str, deque[float]] = {}


def _user_key(client_ip: str, username: str) -> str:
    uname_norm = (username or "").strip().casefold()[:128]
    uname_hash = hashlib.sha256(uname_norm.encode("utf-8")).hexdigest()[:16]
    return f"{client_ip[:64]}|{uname_hash}"


def _prune_buckets(store: dict[str, deque[float]], cutoff: float) -> None:
    empty_keys: list[str] = []
    for k, bucket in store.items():
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if not bucket:
            empty_keys.append(k)
    for k in empty_keys:
        store.pop(k, None)
    # Hard upper cap against random-key memory exhaustion
    if len(store) > _LOGIN_MAX_TRACKED_KEYS:
        excess = len(store) - _LOGIN_MAX_TRACKED_KEYS
        for k in list(store.keys())[:excess]:
            store.pop(k, None)


def check_login_rate_limit(client_ip: str, username: str) -> tuple[bool, int]:
    """Return (is_blocked, retry_after_seconds) checking both (ip, user) and aggregate ip."""
    now = time.monotonic()
    cutoff = now - _LOGIN_WINDOW_SECONDS
    ukey = _user_key(client_ip, username)
    ikey = client_ip[:64]
    with _login_lock:
        for store, key, limit in (
            (_login_user_failures, ukey, _LOGIN_MAX_USER_FAILURES),
            (_login_ip_failures, ikey, _LOGIN_MAX_IP_FAILURES),
        ):
            bucket = store.get(key)
            if not bucket:
                continue
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            if not bucket:
                store.pop(key, None)
                continue
            if len(bucket) >= limit:
                retry = max(1, int(_LOGIN_WINDOW_SECONDS - (now - bucket[0])))
                return True, retry
        return False, 0


def record_login_failure(client_ip: str, username: str) -> int:
    """Record a failed login attempt for both (ip, user) and aggregate ip."""
    now = time.monotonic()
    cutoff = now - _LOGIN_WINDOW_SECONDS
    ukey = _user_key(client_ip, username)
    ikey = client_ip[:64]
    with _login_lock:
        if len(_login_user_failures) > _LOGIN_MAX_TRACKED_KEYS // 2:
            _prune_buckets(_login_user_failures, cutoff)
        if len(_login_ip_failures) > _LOGIN_MAX_TRACKED_KEYS // 2:
            _prune_buckets(_login_ip_failures, cutoff)

        ubucket = _login_user_failures.setdefault(ukey, deque())
        while ubucket and ubucket[0] < cutoff:
            ubucket.popleft()
        ubucket.append(now)

        ibucket = _login_ip_failures.setdefault(ikey, deque())
        while ibucket and ibucket[0] < cutoff:
            ibucket.popleft()
        ibucket.append(now)
        return len(ubucket)


def clear_login_failures(client_ip: str, username: str) -> None:
    ukey = _user_key(client_ip, username)
    with _login_lock:
        _login_user_failures.pop(ukey, None)


def reset_login_rate_limiter() -> None:
    """Test helper to clear all login failure windows."""
    with _login_lock:
        _login_user_failures.clear()
        _login_ip_failures.clear()


# ---------------------------------------------------------------------------
# ASGI Middleware (runs outermost, before FastAPI routing and /mcp mount)
# ---------------------------------------------------------------------------

class IpAccessMiddleware:
    """Enforces fail-closed IP/CIDR policy across /v1/*, /mcp*, /admin/* and /auth/*."""

    def __init__(self, asgi_app: Any):
        self.asgi_app = asgi_app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.asgi_app(scope, receive, send)
            return

        path = scope.get("path", "/")
        sec_scope = classify_scope(path)
        if sec_scope is None:
            await self.asgi_app(scope, receive, send)
            return

        client = scope.get("client")
        peer_host = client[0] if isinstance(client, (list, tuple)) and client else None
        raw_headers = join_raw_headers(list(scope.get("headers") or []))
        client_ip, peer_ip = extract_client_and_peer_ip(peer_host, raw_headers)
        policies, rules = await load_cached_policy_snapshot_async()
        decision = evaluate_ip_access(
            client_ip=client_ip,
            peer_ip=peer_ip,
            scope=sec_scope,
            policies=policies,
            rules=rules,
        )

        if decision.allowed:
            await self.asgi_app(scope, receive, send)
            return

        enqueue_ip_access_event(
            client_ip=decision.client_ip,
            peer_ip=decision.peer_ip,
            method=scope.get("method", "GET"),
            path=path[:256],
            scope=sec_scope,
            reason=decision.reason,
            user_agent=raw_headers.get("user-agent", "")[:300],
        )

        body = json.dumps(
            {
                "error": {
                    "message": "Access denied by ForgeRouter IP security policy",
                    "type": "ip_forbidden",
                    "scope": sec_scope,
                }
            }
        ).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": 403,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode("ascii")),
                    (b"cache-control", b"no-store"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body, "more_body": False})
