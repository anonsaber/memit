#!/usr/bin/env bash
# Deploy Memit locally using overrides from .env without leaving dirty changes in wrangler.jsonc.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if [[ ! -f .env ]]; then
  echo "Missing .env in $ROOT_DIR" >&2
  exit 1
fi

set -a
# shellcheck disable=SC1091
source .env
set +a

: "${CLOUDFLARE_API_TOKEN:?CLOUDFLARE_API_TOKEN must be set in .env}"
: "${CLOUDFLARE_ACCOUNT_ID:?CLOUDFLARE_ACCOUNT_ID must be set in .env}"

WRANGLER_BACKUP="$(mktemp)"
cp wrangler.jsonc "$WRANGLER_BACKUP"
cleanup() {
  cp "$WRANGLER_BACKUP" wrangler.jsonc
  rm -f "$WRANGLER_BACKUP"
}
trap cleanup EXIT

python3 - <<'PY'
import json
import os
import re
from pathlib import Path

keys = (
    "LLM_BASE_URL",
    "LLM_MODEL",
    "ALLOW_SELF_REGISTRATION",
    "FORCE_HTTPS_REDIRECT",
    "EMAIL_ALLOWED_SENDERS",
    "PUBLIC_BASE_URL",
)
overrides = {k: os.environ[k] for k in keys if k in os.environ}
path = Path("wrangler.jsonc")
raw = re.sub(r"(?m)^\s*//.*$", "", path.read_text(encoding="utf-8"))
cfg = json.loads(raw)
cfg.setdefault("vars", {}).update(overrides)
path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
print("Applied .env overrides to temporary wrangler.jsonc:", sorted(overrides))
PY

uv run python scripts/write_build_info.py
uv run pywrangler sync

if command -v wrangler >/dev/null 2>&1; then
  wrangler deploy
else
  npx --yes wrangler@4.171.0 deploy
fi
