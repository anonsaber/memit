"""Regression tests for the memory pass (Worker 1102 / isolate RAM).

The MCP SDK and internal API must be imported at entrypoint startup, not
lazily inside a request: on Cloudflare Python Workers the in-request
dynamic import of mcp/pydantic blew the per-request resource limits and
every MCP call failed with 500/503 (scriptThrewException from the
2026-12-11 lazy-mount deploy until it was reverted). Truly optional
modules (PyJWT, sqlite3, pypdf) still stay out of the entry import.
Email tokens are HS256 JWTs signed with stdlib HMAC and must stay
wire-compatible with PyJWT.
"""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap

from wiki.email_tokens import TOKEN_PURPOSE_RESET, issue_email_token, verify_email_token


def test_entry_import_keeps_optional_modules_out() -> None:
    """Entry import loads MCP eagerly but no PyJWT/sqlite3/pypdf."""
    code = textwrap.dedent(
        """
        import sys, types
        stub = types.ModuleType("workers")
        class _W:
            env = None
        class _A:
            @staticmethod
            async def fetch(app, request, env):
                return None
        stub.WorkerEntrypoint = _W
        stub.asgi = _A
        sys.modules["workers"] = stub
        import entry  # noqa: F401
        heavy = ["jwt", "sqlite3", "pypdf"]
        loaded = [name for name in heavy if name in sys.modules]
        print(",".join(loaded))
        """
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
        env={**os.environ, "PYTHONPATH": "src"},
    )
    assert result.stdout.strip() == ""


def test_email_token_is_standard_hs256_jwt() -> None:
    """Stdlib-signed tokens verify under PyJWT and vice versa."""
    import jwt

    secret = "test-secret-for-hs256-interop-0123456789"
    token = issue_email_token(secret, "user@example.com", TOKEN_PURPOSE_RESET, "hash")
    decoded = jwt.decode(token, secret, algorithms=["HS256"])
    assert decoded["email"] == "user@example.com"

    foreign = jwt.encode(
        {"email": "user@example.com", "purpose": TOKEN_PURPOSE_RESET, "exp": 4102444800},
        secret,
        algorithm="HS256",
    )
    payload = verify_email_token(secret, foreign, TOKEN_PURPOSE_RESET)
    assert payload["email"] == "user@example.com"
