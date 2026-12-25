from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import os
import platform
import re
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
SEMVER_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$")
RELEASE_HEADER_RE = re.compile(r"^##\s+\[?v?([0-9]+\.[0-9]+\.[0-9]+[^\]]*)\]?(?:\s*-\s*([0-9]{4}-[0-9]{2}-[0-9]{2}))?\s*$")
SECTION_HEADER_RE = re.compile(r"^###\s+(.+?)\s*$")


def _resolve_repo_file(filename: str) -> Path:
    candidate = REPO_ROOT / filename
    if candidate.exists():
        return candidate
    return Path(filename)


def read_version() -> str:
    try:
        value = _resolve_repo_file("VERSION").read_text(encoding="utf-8").strip()
        return value or "unknown"
    except Exception:
        return "unknown"


def list_bundled_migrations() -> list[str]:
    try:
        db_dir = REPO_ROOT / "db"
        if not db_dir.exists():
            db_dir = Path("db")
        return [p.name for p in sorted(db_dir.glob("[0-9][0-9][0-9]_*.sql"))]
    except Exception:
        return []


def latest_bundled_migration() -> str | None:
    migrations = list_bundled_migrations()
    return migrations[-1] if migrations else None


def parse_changelog(limit: int = 20) -> list[dict[str, Any]]:
    """Parse Keep-a-Changelog formatted CHANGELOG.md into structured release dicts."""
    path = _resolve_repo_file("CHANGELOG.md")
    if not path.exists():
        return []
    try:
        raw = path.read_text(encoding="utf-8")
    except Exception:
        return []

    releases: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    current_section: str | None = None

    for raw_line in raw.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        release_match = RELEASE_HEADER_RE.match(line)
        if release_match:
            if current is not None:
                releases.append(current)
                if len(releases) >= limit:
                    current = None
                    break
            current = {
                "version": release_match.group(1).strip(),
                "date": release_match.group(2).strip() if release_match.group(2) else None,
                "sections": [],
            }
            current_section = None
            continue

        if current is None:
            continue

        section_match = SECTION_HEADER_RE.match(line)
        if section_match:
            current_section = section_match.group(1).strip()
            current["sections"].append({"title": current_section, "items": []})
            continue

        if line.startswith(("- ", "* ")):
            item_text = line[2:].strip()
            if not item_text:
                continue
            if not current["sections"]:
                current["sections"].append({"title": "Alterações", "items": []})
            current["sections"][-1]["items"].append(item_text)

    if current is not None and len(releases) < limit:
        releases.append(current)

    return releases


def build_version_payload(
    *,
    app_version: str,
    git_sha: str,
    build_date: str,
    postgres_version: str | None,
    latest_migration: str | None,
    github_repo_url: str,
) -> dict[str, Any]:
    migrations = list_bundled_migrations()
    changelog = parse_changelog(limit=20)
    current_release = next((r for r in changelog if r["version"] == app_version), None)
    release_date = current_release["date"] if current_release else (changelog[0]["date"] if changelog else None)
    environment = os.environ.get("APP_ENV", "production").strip() or "production"
    frontend_dist = REPO_ROOT / "frontend" / "dist" / "index.html"

    components = [
        {
            "id": "backend-api",
            "name": "ForgeRouter API & Gateway",
            "version": f"v{app_version}" if app_version != "unknown" else "unknown",
            "detail": f"FastAPI · Python {platform.python_version()} · /v1 & /mcp",
            "status": "operational",
        },
        {
            "id": "frontend-spa",
            "name": "Painel Administrativo (Web SPA)",
            "version": f"v{app_version}" if app_version != "unknown" else "unknown",
            "detail": "React · Vite · Bundle embutido" if frontend_dist.exists() else "Bundle não compilado",
            "status": "operational" if frontend_dist.exists() else "degraded",
        },
        {
            "id": "postgres-db",
            "name": "Banco de Dados PostgreSQL",
            "version": postgres_version or "indisponível",
            "detail": f"{len(migrations)} migrations empacotadas · última: {latest_migration or 'nenhuma'}",
            "status": "operational" if postgres_version else "degraded",
        },
        {
            "id": "access-security",
            "name": "Módulo de Segurança de Acesso",
            "version": f"v{app_version}" if app_version != "unknown" else "unknown",
            "detail": "Controle IP/CIDR fail-closed · Sessões · Rate-limit · Auditoria",
            "status": "degraded" if os.environ.get("FORGEROUTER_IP_CONTROL_DISABLED", "").strip().lower() in {"1", "true", "yes", "on"} else "operational",
        },
    ]

    return {
        "app_version": app_version,
        "git_sha": git_sha,
        "git_commit_url": f"{github_repo_url}/commit/{git_sha}" if git_sha != "unknown" else None,
        "build_date": build_date,
        "postgres_version": postgres_version,
        "latest_migration_bundled": latest_migration,
        "migrations_bundled_count": len(migrations),
        "github_repo_url": github_repo_url,
        "release_date": release_date,
        "environment": environment,
        "python_version": platform.python_version(),
        "components": components,
        "changelog": changelog,
    }
