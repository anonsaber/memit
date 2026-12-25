#!/usr/bin/env python3
"""Upload a local file (image, PDF, log, config, archive) to Memit R2 via POST /api/v1/assets.

Usage:
    python3 upload_asset.py <base-url> <file-path> [--token <token>] [--media-type <mime>]

Reads MEMIT_TOKEN from the environment if --token is omitted. Never prints the token.
Standard library only (zero third-party dependencies); compatible with Python 3.6 through latest.
"""

import json
import os
import sys
import urllib.error
import urllib.request
from typing import Dict, List, Optional, Tuple


USER_AGENT = "memit-upload/1.0"

EXT_TO_MIME: Dict[str, str] = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".svg": "image/svg+xml",
    ".pdf": "application/pdf",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".log": "text/plain",
    ".json": "application/json",
    ".yaml": "text/yaml",
    ".yml": "text/yaml",
    ".toml": "text/plain",
    ".ini": "text/plain",
    ".conf": "text/plain",
    ".csv": "text/csv",
    ".tsv": "text/tab-separated-values",
    ".xml": "application/xml",
    ".zip": "application/zip",
    ".gz": "application/gzip",
    ".tar": "application/x-tar",
}


def guess_media_type(file_path: str, explicit_media_type: Optional[str]) -> str:
    if explicit_media_type:
        return explicit_media_type.strip()
    _, ext = os.path.splitext(file_path)
    return EXT_TO_MIME.get(ext.lower(), "application/octet-stream")


def parse_args(argv: List[str]) -> Tuple[Optional[str], Optional[str], str, str, Optional[str]]:
    positional: List[str] = []
    token = ""
    media_type = ""
    i = 1
    while i < len(argv):
        arg = argv[i]
        if arg in ("-h", "--help"):
            return None, None, "", "", "help"
        if arg == "--token":
            if i + 1 >= len(argv):
                return None, None, "", "", "Missing value for --token"
            token = argv[i + 1]
            i += 2
            continue
        if arg.startswith("--token="):
            token = arg.split("=", 1)[1]
            i += 1
            continue
        if arg == "--media-type":
            if i + 1 >= len(argv):
                return None, None, "", "", "Missing value for --media-type"
            media_type = argv[i + 1]
            i += 2
            continue
        if arg.startswith("--media-type="):
            media_type = arg.split("=", 1)[1]
            i += 1
            continue
        if arg.startswith("-"):
            return None, None, "", "", "Unknown option: " + arg
        positional.append(arg)
        i += 1
    if len(positional) != 2:
        return None, None, "", "", "Expected <base-url> and <file-path>"
    return positional[0], positional[1], token, media_type, None


def upload_file(
    base_url: str,
    file_path: str,
    token: str,
    media_type: str,
    timeout: float = 60.0,
) -> Tuple[int, bytes]:
    url = base_url.rstrip("/") + "/api/v1/assets"
    filename = os.path.basename(file_path)
    with open(file_path, "rb") as fh:
        data = fh.read()

    headers: Dict[str, str] = {
        "User-Agent": USER_AGENT,
        "Content-Type": media_type,
        "X-Filename": filename,
        "Accept": "application/json",
    }
    if token:
        headers["Authorization"] = "Bearer " + token

    req = urllib.request.Request(url, data=data, method="POST", headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()
    except Exception as exc:
        err_payload = json.dumps(
            {"ok": False, "status": "network_error", "message": str(exc)},
            ensure_ascii=False,
        ).encode("utf-8")
        return 0, err_payload


def main(argv: List[str]) -> int:
    base_url, file_path, arg_token, arg_media_type, err = parse_args(argv)
    if err == "help":
        print("usage: %s <base-url> <file-path> [--token <token>] [--media-type <mime>]" % argv[0])
        return 0
    if err or not base_url or not file_path:
        print("error: %s" % err, file=sys.stderr)
        print("usage: %s <base-url> <file-path> [--token <token>] [--media-type <mime>]" % argv[0], file=sys.stderr)
        return 2

    if not os.path.isfile(file_path):
        print(
            json.dumps(
                {
                    "ok": False,
                    "status": "file_not_found",
                    "message": "Local file does not exist: " + file_path,
                },
                ensure_ascii=False,
            ),
            file=sys.stderr,
        )
        return 1

    token = (arg_token or os.environ.get("MEMIT_TOKEN", "")).strip()
    media_type = guess_media_type(file_path, arg_media_type or None)
    status, body = upload_file(base_url, file_path, token, media_type)

    text = body.decode("utf-8", errors="replace")
    parsed = None
    try:
        parsed = json.loads(text)
    except ValueError:
        parsed = None

    if status in (200, 201):
        if parsed is not None:
            print(json.dumps(parsed, ensure_ascii=False, indent=2))
        else:
            print(text)
        return 0

    if parsed is not None:
        print(json.dumps(parsed, ensure_ascii=False, indent=2), file=sys.stderr)
        msg = parsed.get("message")
        guidance = parsed.get("guidance")
        if msg:
            print("Error: " + str(msg), file=sys.stderr)
        if guidance:
            print("Guidance: " + str(guidance), file=sys.stderr)
    else:
        print("Upload failed (HTTP %d): %s" % (status, text[:400]), file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
