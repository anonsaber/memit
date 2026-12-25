#!/usr/bin/env python3
"""Cross-client user-level installer for the Memit Agent Skill.

Usage:
    python3 install_skill.py [<base-url>] [--client <name>] [--target <path>] [--all] [--check] [--dry-run]

Clients: claude, antigravity, codex, cursor, opencode, windsurf, generic.
Standard library only (zero third-party dependencies); compatible with Python 3.6 through latest.
"""

import io
import json
import os
import re
import sys
import urllib.error
import urllib.request
import zipfile
from typing import Dict, List, Optional, Tuple


DEFAULT_BASE_URL = "https://memit.motofans.club"
USER_AGENT = "memit-install/1.0"
VALID_CLIENTS = ("claude", "antigravity", "codex", "cursor", "opencode", "windsurf", "generic")
DRIVE_PREFIX_RE = re.compile(r"^[A-Za-z]:")


def home_dir() -> str:
    return os.path.expanduser("~")


def client_target_path(client: str, home: str) -> str:
    if client == "claude":
        return os.path.join(home, ".claude", "skills", "memit")
    if client == "antigravity":
        agy_root = os.path.join(home, ".gemini", "antigravity")
        cfg_skills = os.path.join(home, ".gemini", "config", "skills")
        if os.path.isdir(cfg_skills) and not os.path.isdir(agy_root):
            return os.path.join(cfg_skills, "memit")
        return os.path.join(agy_root, "skills", "memit")
    if client == "codex":
        return os.path.join(home, ".codex", "skills", "memit")
    if client == "cursor":
        return os.path.join(home, ".cursor", "skills", "memit")
    if client == "opencode":
        return os.path.join(home, ".config", "opencode", "skills", "memit")
    if client == "windsurf":
        return os.path.join(home, ".codeium", "windsurf", "skills", "memit")
    return os.path.join(home, ".agents", "skills", "memit")


def detect_active_client(env: Dict[str, str]) -> Optional[str]:
    keys = list(env.keys())
    if env.get("CLAUDECODE") or any(k.startswith("CLAUDE_CODE") and env.get(k) for k in keys):
        return "claude"
    if any(
        (k.startswith("ANTIGRAVITY_") or k.startswith("AGY_") or k.startswith("GEMINI_CLI_"))
        and env.get(k)
        for k in keys
    ):
        return "antigravity"
    if any(k.startswith("CODEX_") and env.get(k) for k in keys):
        return "codex"
    if any(k.startswith("CURSOR_") and env.get(k) for k in keys):
        return "cursor"
    if any(k.startswith("OPENCODE_") and env.get(k) for k in keys):
        return "opencode"
    if any(k.startswith("WINDSURF_") and env.get(k) for k in keys):
        return "windsurf"
    return None


def scan_existing_client_targets(home: str) -> List[str]:
    candidates = [
        (os.path.join(home, ".claude"), os.path.join(home, ".claude", "skills", "memit")),
        (os.path.join(home, ".gemini", "antigravity"), os.path.join(home, ".gemini", "antigravity", "skills", "memit")),
        (os.path.join(home, ".gemini", "config", "skills"), os.path.join(home, ".gemini", "config", "skills", "memit")),
        (os.path.join(home, ".codex"), os.path.join(home, ".codex", "skills", "memit")),
        (os.path.join(home, ".cursor"), os.path.join(home, ".cursor", "skills", "memit")),
        (os.path.join(home, ".config", "opencode"), os.path.join(home, ".config", "opencode", "skills", "memit")),
        (os.path.join(home, ".codeium", "windsurf"), os.path.join(home, ".codeium", "windsurf", "skills", "memit")),
        (os.path.join(home, ".agents"), os.path.join(home, ".agents", "skills", "memit")),
    ]
    found: List[str] = []
    seen = set()
    for root, target in candidates:
        if os.path.isdir(root) and target not in seen:
            found.append(target)
            seen.add(target)
    return found


def resolve_targets(
    home: str,
    env: Dict[str, str],
    explicit_target: Optional[str],
    explicit_client: Optional[str],
    install_all: bool,
) -> Tuple[Optional[str], List[str]]:
    active = detect_active_client(env)
    if explicit_target:
        return active, [os.path.abspath(os.path.expanduser(explicit_target))]
    if explicit_client:
        return active, [client_target_path(explicit_client, home)]
    if active and not install_all:
        return active, [client_target_path(active, home)]

    targets: List[str] = []
    seen = set()
    if active:
        active_path = client_target_path(active, home)
        targets.append(active_path)
        seen.add(active_path)
    for path in scan_existing_client_targets(home):
        if path not in seen:
            targets.append(path)
            seen.add(path)
    if not targets:
        targets.append(client_target_path("generic", home))
    return active, targets


def print_manual_fallback(reason: str, download_url: str, targets: List[str]) -> None:
    print("", file=sys.stderr)
    print("=== Memit Skill Manual Installation Guide ===", file=sys.stderr)
    print("Reason: %s" % reason, file=sys.stderr)
    print("Download URL: %s" % download_url, file=sys.stderr)
    print("Target user-level skill directory(ies):", file=sys.stderr)
    for t in targets:
        print("  - %s" % t, file=sys.stderr)
    primary = targets[0] if targets else os.path.join(home_dir(), ".agents", "skills", "memit")
    print("Manual steps:", file=sys.stderr)
    print("  1. Download %s (browser or curl -fsSL -o memit-skill.zip %s)." % (download_url, download_url), file=sys.stderr)
    print("  2. Unzip memit-skill.zip and place the extracted memit/ contents into:", file=sys.stderr)
    print("       %s" % primary, file=sys.stderr)
    print("  3. Verify these files exist:", file=sys.stderr)
    print("       %s" % os.path.join(primary, "SKILL.md"), file=sys.stderr)
    print("       %s" % os.path.join(primary, "scripts", "upload_asset.py"), file=sys.stderr)


def fetch_url(url: str, timeout: float = 30.0) -> Tuple[int, bytes, Optional[str]]:
    req = urllib.request.Request(
        url,
        method="GET",
        headers={"User-Agent": USER_AGENT, "Accept": "*/*"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read(), None
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(), "HTTP %d" % exc.code
    except Exception as exc:
        return 0, b"", str(exc)


def normalize_zip_member(raw_name: str) -> Optional[str]:
    name = raw_name.replace("\\", "/")
    if not name or name.startswith("/") or DRIVE_PREFIX_RE.match(name):
        raise ValueError("Unsafe ZIP entry path: %r" % raw_name)
    parts = [p for p in name.split("/") if p and p != "."]
    if any(p == ".." for p in parts):
        raise ValueError("Zip Slip path traversal detected: %r" % raw_name)
    if parts and parts[0] in ("memit", "skill"):
        parts = parts[1:]
    if not parts:
        return None
    return "/".join(parts)


def read_safe_zip_entries(zip_bytes: bytes) -> Tuple[List[Tuple[str, bytes]], Dict[str, object]]:
    entries: List[Tuple[str, bytes]] = []
    manifest: Dict[str, object] = {}
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        for info in zf.infolist():
            if info.is_dir():
                normalize_zip_member(info.filename)
                continue
            rel = normalize_zip_member(info.filename)
            if not rel:
                continue
            content = zf.read(info.filename)
            entries.append((rel, content))
            if rel == "skill.json":
                try:
                    parsed = json.loads(content.decode("utf-8"))
                    if isinstance(parsed, dict):
                        manifest = parsed
                except ValueError:
                    pass
    if not any(rel == "SKILL.md" for rel, _ in entries):
        raise ValueError("Downloaded archive is missing SKILL.md.")
    return entries, manifest


def install_entries_to_target(
    target_dir: str,
    entries: List[Tuple[str, bytes]],
    manifest: Dict[str, object],
    source_url: str,
) -> str:
    os.makedirs(target_dir, exist_ok=True)
    real_root = os.path.realpath(target_dir)
    for rel, content in entries:
        dest = os.path.join(target_dir, *rel.split("/"))
        parent = os.path.dirname(dest)
        os.makedirs(parent, exist_ok=True)
        real_dest = os.path.realpath(dest)
        if real_dest != real_root and not real_dest.startswith(real_root + os.sep):
            raise ValueError("Resolved path escapes target directory: %s" % rel)
        with open(dest, "wb") as fh:
            fh.write(content)
        if rel.startswith("scripts/") and rel.endswith(".py"):
            try:
                os.chmod(dest, 0o755)
            except OSError:
                pass

    version = str(manifest.get("version") or "unknown")
    stamp = {
        "version": version,
        "source_url": source_url,
        "schema_version": manifest.get("schema_version"),
        "field_count": manifest.get("field_count"),
    }
    stamp_path = os.path.join(target_dir, ".memit-skill-version")
    with open(stamp_path, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(stamp, ensure_ascii=False, indent=2) + "\n")
    return version


def read_installed_version(target_dir: str) -> Optional[str]:
    skill_md = os.path.join(target_dir, "SKILL.md")
    if not os.path.isfile(skill_md):
        return None
    for fname in (".memit-skill-version", "skill.json"):
        fpath = os.path.join(target_dir, fname)
        if os.path.isfile(fpath):
            try:
                with open(fpath, "r", encoding="utf-8") as fh:
                    data = json.load(fh)
                if isinstance(data, dict) and data.get("version"):
                    return str(data["version"])
            except Exception:
                pass
    return "unknown"


def fetch_remote_version(base_url: str) -> Optional[str]:
    status, body, err = fetch_url(base_url.rstrip("/") + "/", timeout=15.0)
    if err or status != 200:
        return None
    try:
        data = json.loads(body.decode("utf-8"))
        if isinstance(data, dict):
            build = data.get("build")
            if isinstance(build, dict) and build.get("commit_sha"):
                return str(build["commit_sha"])
    except ValueError:
        pass
    return None


def parse_cli_args(
    argv: List[str],
) -> Tuple[str, Optional[str], Optional[str], bool, bool, bool, Optional[str]]:
    base_url = DEFAULT_BASE_URL
    explicit_client: Optional[str] = None
    explicit_target: Optional[str] = None
    install_all = False
    check_only = False
    dry_run = False
    positional: List[str] = []

    i = 1
    while i < len(argv):
        arg = argv[i]
        if arg in ("-h", "--help"):
            return base_url, None, None, False, False, False, "help"
        if arg == "--all":
            install_all = True
            i += 1
            continue
        if arg == "--check":
            check_only = True
            i += 1
            continue
        if arg == "--dry-run":
            dry_run = True
            i += 1
            continue
        if arg == "--client":
            if i + 1 >= len(argv):
                return base_url, None, None, False, False, False, "Missing value for --client"
            explicit_client = argv[i + 1].strip().lower()
            i += 2
            continue
        if arg.startswith("--client="):
            explicit_client = arg.split("=", 1)[1].strip().lower()
            i += 1
            continue
        if arg == "--target":
            if i + 1 >= len(argv):
                return base_url, None, None, False, False, False, "Missing value for --target"
            explicit_target = argv[i + 1].strip()
            i += 2
            continue
        if arg.startswith("--target="):
            explicit_target = arg.split("=", 1)[1].strip()
            i += 1
            continue
        if arg.startswith("-"):
            return base_url, None, None, False, False, False, "Unknown option: " + arg
        positional.append(arg)
        i += 1

    if len(positional) > 1:
        return base_url, None, None, False, False, False, "At most one <base-url> argument is allowed"
    if len(positional) == 1:
        base_url = positional[0].rstrip("/")
    if explicit_client and explicit_client not in VALID_CLIENTS:
        return (
            base_url,
            None,
            None,
            False,
            False,
            False,
            "Unsupported --client %r (choose from: %s)" % (explicit_client, ", ".join(VALID_CLIENTS)),
        )
    return base_url, explicit_client, explicit_target, install_all, check_only, dry_run, None


def main(argv: List[str]) -> int:
    base_url, explicit_client, explicit_target, install_all, check_only, dry_run, err = parse_cli_args(argv)
    if err == "help":
        print(
            "usage: %s [<base-url>] [--client <%s>] [--target <path>] [--all] [--check] [--dry-run]"
            % (argv[0], "|".join(VALID_CLIENTS))
        )
        return 0
    if err:
        print("error: %s" % err, file=sys.stderr)
        return 2

    download_url = base_url.rstrip("/") + "/download/skill.zip"
    active_client, targets = resolve_targets(
        home_dir(),
        dict(os.environ),
        explicit_target,
        explicit_client,
        install_all,
    )

    if dry_run:
        print(
            json.dumps(
                {
                    "ok": True,
                    "dry_run": True,
                    "active_client": active_client,
                    "download_url": download_url,
                    "targets": targets,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    if check_only:
        remote_version = fetch_remote_version(base_url)
        all_ok = True
        results: List[Dict[str, object]] = []
        for target in targets:
            installed_version = read_installed_version(target)
            if installed_version is None:
                status = "missing"
                all_ok = False
            elif remote_version and installed_version != remote_version:
                status = "outdated"
                all_ok = False
            else:
                status = "up_to_date"
            results.append(
                {
                    "target": target,
                    "status": status,
                    "installed_version": installed_version,
                    "remote_version": remote_version,
                }
            )
        print(
            json.dumps(
                {
                    "ok": all_ok,
                    "active_client": active_client,
                    "remote_version": remote_version,
                    "targets": results,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0 if all_ok else 1

    status, zip_bytes, fetch_err = fetch_url(download_url)
    if fetch_err or status != 200:
        reason = "Failed to download %s (%s)" % (download_url, fetch_err or ("HTTP %d" % status))
        print_manual_fallback(reason, download_url, targets)
        return 1

    try:
        entries, manifest = read_safe_zip_entries(zip_bytes)
    except Exception as exc:
        print_manual_fallback("Invalid skill archive: %s" % exc, download_url, targets)
        return 1

    installed_version = "unknown"
    installed_targets: List[str] = []
    for target in targets:
        try:
            installed_version = install_entries_to_target(target, entries, manifest, download_url)
            installed_targets.append(target)
        except Exception as exc:
            print_manual_fallback(
                "Failed to write skill files to %s: %s" % (target, exc),
                download_url,
                targets,
            )
            return 1

    print(
        json.dumps(
            {
                "ok": True,
                "status": "installed",
                "active_client": active_client,
                "version": installed_version,
                "download_url": download_url,
                "targets": installed_targets,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
