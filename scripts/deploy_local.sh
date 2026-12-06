#!/usr/bin/env bash
# Deploy Memit locally using overrides from .env without leaving dirty changes in wrangler.jsonc.
set -euo pipefail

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
import os
import re
import shutil
import subprocess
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

child_env = {**os.environ, "CLOUDFLARE_API_TOKEN": env_map["CLOUDFLARE_API_TOKEN"], "CLOUDFLARE_ACCOUNT_ID": env_map["CLOUDFLARE_ACCOUNT_ID"]}
subprocess.run(["uv", "run", "python", "scripts/write_build_info.py"], env=child_env, check=True)
subprocess.run(["uv", "run", "pywrangler", "sync"], env=child_env, check=True)
deploy_cmd = ["wrangler", "deploy"] if shutil.which("wrangler") else ["npx", "--yes", "wrangler@4.171.0", "deploy"]
subprocess.run(deploy_cmd, env=child_env, check=True)
PY
