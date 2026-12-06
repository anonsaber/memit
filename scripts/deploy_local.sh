#!/usr/bin/env bash
# Opt-in manual local deployment script using .env overrides.
#
# DEFAULT POLICY:
# - Remote GitHub Actions CI (.github/workflows/deploy.yml) is the default
#   deployment path whenever CLOUDFLARE_API_TOKEN is configured in GitHub Secrets
#   (with production overrides stored in GitHub Actions Variables).
# - Do NOT use this script for routine releases unless explicitly requested.
# - Requires passing `--confirm` to avoid accidental local deploys overriding CI.
set -euo pipefail

if [[ "${1:-}" != "--confirm" ]]; then
  echo "Remote GitHub Actions CI is the default deployment path." >&2
  echo "Pass --confirm only when explicitly performing a manual local deploy: $0 --confirm" >&2
  exit 2
fi

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if [[ ! -f .env ]]; then
  echo "Missing .env in $ROOT_DIR" >&2
  exit 1
fi

WRANGLER_BACKUP="$(mktemp)"
cp wrangler.jsonc "$WRANGLER_BACKUP"
cleanup() {
  cp "$WRANGLER_BACKUP" wrangler.jsonc
  rm -f "$WRANGLER_BACKUP"
}
trap cleanup EXIT

python3 - <<'PY'
import json
import re
from pathlib import Path

env_map = {}
for raw_line in Path(".env").read_text(encoding="utf-8").splitlines():
    line = raw_line.strip()
    if not line or line.startswith("#") or "=" not in line:
        continue
    k, v = line.split("=", 1)
    env_map[k.strip()] = v.strip().strip('"').strip("'")

for req_key in ("CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID"):
    if not env_map.get(req_key):
        raise SystemExit(f"{req_key} must be set in .env")

keys = (
    "LLM_BASE_URL",
    "LLM_MODEL",
    "ALLOW_SELF_REGISTRATION",
    "FORCE_HTTPS_REDIRECT",
    "EMAIL_ALLOWED_SENDERS",
    "PUBLIC_BASE_URL",
)
overrides = {k: env_map[k] for k in keys if k in env_map}
path = Path("wrangler.jsonc")
raw = re.sub(r"(?m)^\s*//.*$", "", path.read_text(encoding="utf-8"))
cfg = json.loads(raw)
cfg.setdefault("vars", {}).update(overrides)
path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
print("Applied .env overrides to temporary wrangler.jsonc:", sorted(overrides))
PY

python3 scripts/write_build_info.py
./scripts/dev-container.sh exec bash -c \
  "rm -rf .venv-workers && uv run --no-sync pywrangler sync && wrangler deploy"
