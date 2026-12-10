"""Password breach checking: HIBP Pwned Passwords (primary) + bundled list (fallback).

A new password is checked against Have I Been Pwned's Pwned Passwords corpus
through its k-anonymity range API, so only the first 5 characters of the
password's SHA-1 hash leave the Worker. When the HIBP service is unreachable
the check falls back to the bundled top-10,000 common-password list, which
catches the most common weak choices without any network call.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
from http import HTTPMethod
from typing import Protocol

# [FIRST_PRINCIPLES]: Prefer a single flat module over a nested provider tree.
HIBP_RANGE_URL = "https://api.pwnedpasswords.com/range/{prefix}"
HIBP_TIMEOUT_SECONDS = 5.0

logger = logging.getLogger(__name__)


class TextGetter(Protocol):
    """Transport abstraction for outbound GET calls returning plain text."""

    async def get_text(self, url: str, timeout_seconds: float) -> tuple[int, str]:
        """Fetch url and return (status_code, body_text)."""
        ...


class HttpxTextGetter:
    """Async httpx GET text transport for local CPython tests and container scripts."""

    async def get_text(self, url: str, timeout_seconds: float) -> tuple[int, str]:
        """Execute an HTTP GET request via httpx and return status and text."""
        import httpx

        async with httpx.AsyncClient(timeout=timeout_seconds) as client:
            resp = await client.get(url)
            return resp.status_code, resp.text


class WorkersFetchTextGetter:
    """Cloudflare Python Workers native fetch GET text transport."""

    async def get_text(self, url: str, timeout_seconds: float) -> tuple[int, str]:
        """Execute an outbound HTTP GET via Cloudflare Workers fetch."""
        from workers import fetch

        resp = await asyncio.wait_for(
            fetch(url, method=HTTPMethod.GET), timeout=timeout_seconds
        )
        return int(resp.status), await resp.text()


def is_common_password(password: str) -> bool:
    """Check the bundled top-10,000 common-password list (offline fallback)."""
    from wiki.common_passwords import COMMON_PASSWORDS  # lazy: 10k-entry set

    return password in COMMON_PASSWORDS


def sha1_prefix_suffix(password: str) -> tuple[str, str]:
    """Split the upper-case SHA-1 hex digest into a 5-char prefix and 35-char suffix.

    SHA-1 is required here as the HIBP range API's lookup key; it is not used
    to protect a secret, so its collision weakness does not apply.
    """
    digest = hashlib.sha1(password.encode("utf-8")).hexdigest().upper()
    return digest[:5], digest[5:]


async def check_hibp_breached(
    password: str, getter: TextGetter, timeout_seconds: float = HIBP_TIMEOUT_SECONDS
) -> bool:
    """Query HIBP Pwned Passwords via k-anonymity; True if the password is breached."""
    prefix, suffix = sha1_prefix_suffix(password)
    status, body = await getter.get_text(
        HIBP_RANGE_URL.format(prefix=prefix), timeout_seconds
    )
    if status != 200:
        raise RuntimeError(f"HIBP range query failed with HTTP {status}")
    for line in body.splitlines():
        parts = line.split(":")
        if len(parts) == 2 and parts[0].strip().upper() == suffix:
            return True
    return False


class PasswordBreachChecker:
    """Check a new password against HIBP (primary), falling back to the bundled list."""

    def __init__(
        self, getter: TextGetter, timeout_seconds: float = HIBP_TIMEOUT_SECONDS
    ) -> None:
        self._getter = getter
        self._timeout_seconds = timeout_seconds

    async def is_breached(self, password: str) -> bool:
        """True if the password is breached (HIBP) or in the bundled list (fallback)."""
        try:
            return await check_hibp_breached(password, self._getter, self._timeout_seconds)
        except Exception as exc:
            logger.warning(
                "HIBP Pwned Passwords check failed (%s); using bundled common-password list",
                exc,
            )
            return is_common_password(password)


async def check_password_not_breached(
    password: str, breach_checker: PasswordBreachChecker | None
) -> None:
    """Raise ValueError when the password is breached; no-op when no checker is set."""
    if breach_checker is None:
        return
    if await breach_checker.is_breached(password):
        raise ValueError(
            "This password has appeared in a data breach. Choose a different password."
        )
