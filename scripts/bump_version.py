#!/usr/bin/env python3
"""Synchronize ForgeRouter semantic version across VERSION, pyproject.toml,
frontend/package.json, and CHANGELOG.md.

Usage:
    python3 scripts/bump_version.py patch --note "Descrição da alteração"
    python3 scripts/bump_version.py minor --section Adicionado --note "Novo recurso"
    python3 scripts/bump_version.py 0.3.0 --note "Release 0.3.0"
    python3 scripts/bump_version.py --check
"""
from __future__ import annotations

import argparse
from datetime import date
import json
from pathlib import Path
import re
import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
VERSION_FILE = REPO_ROOT / "VERSION"
PYPROJECT_FILE = REPO_ROOT / "pyproject.toml"
PACKAGE_JSON_FILE = REPO_ROOT / "frontend" / "package.json"
CHANGELOG_FILE = REPO_ROOT / "CHANGELOG.md"

SEMVER_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
PYPROJECT_VERSION_RE = re.compile(r'^(version\s*=\s*")([^"]+)(")', re.MULTILINE)


def read_current_version() -> str:
    return VERSION_FILE.read_text(encoding="utf-8").strip()


def compute_next_version(current: str, target: str) -> str:
    m = SEMVER_RE.match(current)
    if not m:
        raise ValueError(f"Current VERSION '{current}' is not valid X.Y.Z SemVer")
    major, minor, patch = (int(m.group(1)), int(m.group(2)), int(m.group(3)))
    if target == "major":
        return f"{major + 1}.0.0"
    if target == "minor":
        return f"{major}.{minor + 1}.0"
    if target == "patch":
        return f"{major}.{minor}.{patch + 1}"
    if not SEMVER_RE.match(target):
        raise ValueError(f"Invalid target version '{target}'. Use patch, minor, major, or X.Y.Z.")
    return target


def check_sync() -> int:
    v_file = read_current_version()
    py_match = PYPROJECT_VERSION_RE.search(PYPROJECT_FILE.read_text(encoding="utf-8"))
    v_py = py_match.group(2) if py_match else "missing"
    pkg = json.loads(PACKAGE_JSON_FILE.read_text(encoding="utf-8"))
    v_pkg = str(pkg.get("version", "missing"))
    changelog_text = CHANGELOG_FILE.read_text(encoding="utf-8") if CHANGELOG_FILE.exists() else ""
    in_changelog = f"## [{v_file}]" in changelog_text

    ok = (v_file == v_py == v_pkg) and in_changelog
    print(f"VERSION={v_file} | pyproject.toml={v_py} | frontend/package.json={v_pkg} | CHANGELOG.md={'ok' if in_changelog else 'MISSING'}")
    return 0 if ok else 1


def apply_bump(next_version: str, *, section: str, notes: list[str], release_date: str, dry_run: bool) -> None:
    pyproject_raw = PYPROJECT_FILE.read_text(encoding="utf-8")
    if not PYPROJECT_VERSION_RE.search(pyproject_raw):
        raise RuntimeError("Could not find version = \"...\" in pyproject.toml")
    pyproject_new = PYPROJECT_VERSION_RE.sub(rf'\g<1>{next_version}\g<3>', pyproject_raw, count=1)

    pkg = json.loads(PACKAGE_JSON_FILE.read_text(encoding="utf-8"))
    pkg["version"] = next_version
    pkg_new = json.dumps(pkg, indent=2, ensure_ascii=False) + "\n"

    changelog_raw = CHANGELOG_FILE.read_text(encoding="utf-8") if CHANGELOG_FILE.exists() else "# Changelog — ForgeRouter\n\n"
    bullets = "\n".join(f"- {note.strip()}" for note in (notes or ["Atualização de versão."]))
    new_block = f"## [{next_version}] - {release_date}\n\n### {section}\n{bullets}\n\n"

    first_release = re.search(r"^## \[", changelog_raw, re.MULTILINE)
    if first_release:
        idx = first_release.start()
        changelog_new = changelog_raw[:idx] + new_block + changelog_raw[idx:]
    else:
        changelog_new = changelog_raw.rstrip() + "\n\n" + new_block

    if dry_run:
        print(f"[dry-run] Would bump to {next_version} ({release_date})")
        print(new_block.strip())
        return

    VERSION_FILE.write_text(f"{next_version}\n", encoding="utf-8")
    PYPROJECT_FILE.write_text(pyproject_new, encoding="utf-8")
    PACKAGE_JSON_FILE.write_text(pkg_new, encoding="utf-8")
    CHANGELOG_FILE.write_text(changelog_new, encoding="utf-8")
    print(f"Bumped ForgeRouter to v{next_version} ({release_date})")
    print("Next step: cd frontend && npm run build")


def main() -> int:
    parser = argparse.ArgumentParser(description="ForgeRouter version synchronization and release helper")
    parser.add_argument("target", nargs="?", help="patch | minor | major | X.Y.Z")
    parser.add_argument("--check", action="store_true", help="Verify all version files are in sync")
    parser.add_argument("--section", default="Alterado", choices=["Adicionado", "Alterado", "Corrigido", "Segurança", "Removido"])
    parser.add_argument("--note", action="append", default=[], help="Changelog bullet item (repeatable)")
    parser.add_argument("--date", default=date.today().isoformat(), help="Release date YYYY-MM-DD")
    parser.add_argument("--dry-run", action="store_true", help="Preview without modifying files")
    args = parser.parse_args()

    if args.check:
        return check_sync()
    if not args.target:
        parser.error("Specify target (patch|minor|major|X.Y.Z) or --check")

    current = read_current_version()
    next_version = compute_next_version(current, args.target)
    apply_bump(next_version, section=args.section, notes=args.note, release_date=args.date, dry_run=args.dry_run)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
