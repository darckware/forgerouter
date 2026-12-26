#!/usr/bin/env bash
# Standard build entrypoint — use this instead of a bare `docker compose build`.
#
# Rebuilds frontend/dist cleanly (verifying VITE_RECAPTCHA_SITE_KEY when
# RECAPTCHA_SECRET_KEY is configured so reCAPTCHA is never accidentally dropped
# during worktree builds), bakes the current commit into the image (readable at
# runtime via GET /health), and tags the result with VERSION + latest.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

VERSION="$(cat VERSION)"
GIT_SHA="$(git rev-parse --short HEAD 2>/dev/null || echo unknown)"
BUILD_DATE="$(date -u +%Y-%m-%dT%H:%M:%SZ)"

# Guard against building frontend/dist without VITE_RECAPTCHA_SITE_KEY when the backend
# has RECAPTCHA_SECRET_KEY enabled (prevents silent login breakage on worktree builds).
if [ -f .env ] && grep -qE '^RECAPTCHA_SECRET_KEY=.+' .env; then
  SITE_KEY="${VITE_RECAPTCHA_SITE_KEY:-}"
  if [ -z "$SITE_KEY" ] && [ -f frontend/.env ]; then
    SITE_KEY="$((grep -E '^VITE_RECAPTCHA_SITE_KEY=' frontend/.env || true) | head -n 1 | cut -d= -f2- | tr -d '[:space:]"'\''')"
  fi
  if [ -z "$SITE_KEY" ]; then
    echo "ERROR: RECAPTCHA_SECRET_KEY is set in .env but VITE_RECAPTCHA_SITE_KEY is missing (check frontend/.env)." >&2
    exit 1
  fi
  export VITE_RECAPTCHA_SITE_KEY="$SITE_KEY"
fi

if [ "${SKIP_FRONTEND_BUILD:-0}" != "1" ]; then
  (cd frontend && npm run build)
fi

docker compose build --build-arg "GIT_SHA=${GIT_SHA}" --build-arg "BUILD_DATE=${BUILD_DATE}"

docker tag forgerouter-forgerouter:latest "forgerouter:${VERSION}"
docker tag forgerouter-forgerouter:latest forgerouter:latest

echo "Built forgerouter:${VERSION} (latest) @ ${GIT_SHA}"
