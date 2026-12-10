"""Flat site settings store and runtime configuration resolver.

Persists /admin setup and configuration values in D1/SQLite while honoring
Cloudflare Secrets precedence for LLM_API_KEY.

# [PLANS]: 8. Support runtime site settings managed through the /admin setup wizard.
# [ACCEPTANCE]: 8. Cloudflare free-tier resources are preferred. The LLM endpoint and model are configurable through an OpenAI-compatible interface.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:  # sqlite3 loads only for local/SQLite paths, not D1 Workers.
    import sqlite3

from wiki.auth import resolve_min_password_length
from wiki.storage.bootstrap import ensure_d1_schema, ensure_sqlite_schema

SETTING_KEYS: frozenset[str] = frozenset(
    {
        "llm_base_url",
        "llm_model",
        "llm_api_key",
        "allow_self_registration",
        "email_allowed_senders",
        "public_base_url",
        "memit_email_token_secret",
        "jmap_session_url",
        "jmap_username",
        "jmap_password",
        "jmap_from_email",
        "password_min_length",
        "force_https_redirect",
        "oidc_issuer",
        "oidc_audience",
        "oidc_jwks_url",
        "oidc_algorithms",
        "oidc_actor_claim",
        "oidc_roles_claim",
        "oidc_provider_name",
    }
)


@dataclass(frozen=True, slots=True)
class EnvConfigDefaults:
    """Snapshot of Worker environment/secret values used as fallback when D1 is unset."""

    llm_base_url: str
    llm_model: str
    llm_api_key: str
    allow_self_registration: bool
    email_allowed_senders: tuple[str, ...]
    public_base_url: str
    memit_email_token_secret: str = ""
    jmap_session_url: str = ""
    jmap_username: str = ""
    jmap_password: str = ""
    jmap_from_email: str = ""
    password_min_length: int = 12
    bootstrap_admin_emails: tuple[str, ...] = ()
    force_https_redirect: bool = True
    oidc_issuer: str = ""
    oidc_audience: str = ""
    oidc_jwks_url: str = ""
    oidc_algorithms: tuple[str, ...] = ("RS256", "ES256", "PS256")
    oidc_actor_claim: str = "sub"
    oidc_roles_claim: str = "groups"
    oidc_provider_name: str = "oidc"


@dataclass(frozen=True, slots=True)
class RuntimeSiteConfig:
    """Resolved flat runtime configuration combining D1 settings and Worker env/secrets."""

    llm_base_url: str
    llm_model: str
    llm_api_key: str
    llm_api_key_source: str
    allow_self_registration: bool
    email_allowed_senders: tuple[str, ...]
    public_base_url: str
    memit_email_token_secret: str
    memit_email_token_secret_source: str
    jmap_session_url: str
    jmap_username: str
    jmap_password: str
    jmap_password_source: str
    jmap_from_email: str
    password_min_length: int
    bootstrap_admin_emails: tuple[str, ...]
    force_https_redirect: bool
    oidc_issuer: str
    oidc_audience: str
    oidc_jwks_url: str
    oidc_algorithms: tuple[str, ...]
    oidc_actor_claim: str
    oidc_roles_claim: str
    oidc_provider_name: str


class SiteSettingsStore(Protocol):
    """Storage interface for flat key-value site settings."""

    async def ensure_schema(self) -> None:
        """Ensure the database schema (including site_settings) exists."""
        ...

    async def get_all(self) -> dict[str, str]:
        """Return all stored site settings keyed by setting_key."""
        ...

    async def set_many(self, updates: dict[str, str], updated_at: str) -> None:
        """Upsert multiple flat site settings."""
        ...


class SqliteSettingsStore:
    """SQLite-backed site settings store for tests and local runs."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    async def ensure_schema(self) -> None:
        """Idempotently ensure all SQLite tables exist."""
        ensure_sqlite_schema(self._conn)

    async def get_all(self) -> dict[str, str]:
        """Read all rows from site_settings."""
        rows = self._conn.execute(
            "SELECT setting_key, setting_value FROM site_settings"
        ).fetchall()
        return {str(row[0]): str(row[1]) for row in rows}

    async def set_many(self, updates: dict[str, str], updated_at: str) -> None:
        """Upsert valid setting keys into SQLite."""
        for key, value in updates.items():
            if key not in SETTING_KEYS:
                raise ValueError(f"Unsupported site setting key: {key}")
            self._conn.execute(
                """INSERT INTO site_settings (setting_key, setting_value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(setting_key) DO UPDATE SET
                    setting_value = excluded.setting_value,
                    updated_at = excluded.updated_at""",
                (key, value, updated_at),
            )
        self._conn.commit()


class D1SettingsStore:
    """Cloudflare D1-backed site settings store."""

    def __init__(self, db: Any) -> None:
        self._db = db

    async def ensure_schema(self) -> None:
        """Idempotently ensure all D1 tables exist."""
        await ensure_d1_schema(self._db)

    async def get_all(self) -> dict[str, str]:
        """Read all rows from D1 site_settings."""
        result = await self._db.prepare(
            "SELECT setting_key, setting_value FROM site_settings"
        ).all()
        raw_results = getattr(result, "results", None)
        if raw_results is None:
            rows: list[Any] = []
        elif hasattr(raw_results, "to_py"):
            rows = raw_results.to_py()
        else:
            rows = list(raw_results)
        return {
            str(row["setting_key"]): str(row["setting_value"])
            for row in rows
            if isinstance(row, dict) and "setting_key" in row
        }

    async def set_many(self, updates: dict[str, str], updated_at: str) -> None:
        """Upsert valid setting keys into D1."""
        statements: list[Any] = []
        for key, value in updates.items():
            if key not in SETTING_KEYS:
                raise ValueError(f"Unsupported site setting key: {key}")
            stmt = self._db.prepare(
                """INSERT INTO site_settings (setting_key, setting_value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(setting_key) DO UPDATE SET
                    setting_value = excluded.setting_value,
                    updated_at = excluded.updated_at"""
            ).bind(key, value, updated_at)
            statements.append(stmt)
        if statements:
            await self._db.batch(statements)


def mask_secret(value: str) -> str:
    """Return a non-reversible masked representation of a secret string."""
    cleaned = value.strip()
    if not cleaned:
        return ""
    if len(cleaned) <= 8:
        return "****"
    return f"{cleaned[:3]}****{cleaned[-4:]}"


def parse_bool_setting(raw: str, default: bool) -> bool:
    """Parse a string boolean setting cleanly."""
    cleaned = raw.strip().lower()
    if not cleaned:
        return default
    return cleaned not in {"false", "0", "no", "off"}


def parse_csv_setting(raw: str) -> tuple[str, ...]:
    """Parse a comma-separated lowercase list setting."""
    return tuple(item.strip().lower() for item in raw.split(",") if item.strip())


def _resolve_secret(db_val: str, env_val: str) -> tuple[str, str]:
    db_clean = db_val.strip()
    env_clean = env_val.strip()
    if db_clean:
        return db_clean, "database"
    if env_clean:
        return env_clean, "secret"
    return "", "none"


def _resolve_str(
    db_settings: dict[str, str],
    key: str,
    env_val: str,
    *,
    strip_slash: bool = False,
) -> str:
    val = db_settings[key].strip() if key in db_settings else env_val.strip()
    return val.rstrip("/") if strip_slash else val


def resolve_runtime_config(
    env_defaults: EnvConfigDefaults,
    db_settings: dict[str, str],
) -> RuntimeSiteConfig:
    """Resolve effective runtime config (D1 `site_settings` beats Cloudflare env/secrets)."""
    effective_key, key_source = _resolve_secret(
        db_settings.get("llm_api_key", ""), env_defaults.llm_api_key
    )
    email_secret, email_secret_source = _resolve_secret(
        db_settings.get("memit_email_token_secret", ""), env_defaults.memit_email_token_secret
    )
    jmap_password, jmap_password_source = _resolve_secret(
        db_settings.get("jmap_password", ""), env_defaults.jmap_password
    )

    base_url = (
        db_settings["llm_base_url"].strip().rstrip("/")
        if "llm_base_url" in db_settings and db_settings["llm_base_url"].strip()
        else env_defaults.llm_base_url.strip().rstrip("/")
    )
    model = (
        db_settings["llm_model"].strip()
        if "llm_model" in db_settings and db_settings["llm_model"].strip()
        else env_defaults.llm_model.strip()
    )
    allow_reg = (
        parse_bool_setting(db_settings["allow_self_registration"], env_defaults.allow_self_registration)
        if "allow_self_registration" in db_settings
        else env_defaults.allow_self_registration
    )
    allowed_senders = (
        parse_csv_setting(db_settings["email_allowed_senders"])
        if "email_allowed_senders" in db_settings
        else env_defaults.email_allowed_senders
    )
    public_base = _resolve_str(
        db_settings, "public_base_url", env_defaults.public_base_url, strip_slash=True
    )
    # Bootstrap admins are a root-of-trust, operator-only setting: always
    # take them from the environment and ignore any legacy D1 value, so web
    # access can never plant a future admin.
    bootstrap_admins = env_defaults.bootstrap_admin_emails
    force_https = (
        parse_bool_setting(db_settings["force_https_redirect"], env_defaults.force_https_redirect)
        if "force_https_redirect" in db_settings
        else env_defaults.force_https_redirect
    )
    min_pw_len = (
        resolve_min_password_length(db_settings["password_min_length"].strip() or None)
        if "password_min_length" in db_settings and db_settings["password_min_length"].strip()
        else env_defaults.password_min_length
    )
    raw_oidc_algs = _resolve_str(
        db_settings, "oidc_algorithms", ",".join(env_defaults.oidc_algorithms)
    )
    oidc_algs = tuple(a.strip() for a in raw_oidc_algs.split(",") if a.strip()) or (
        "RS256",
        "ES256",
        "PS256",
    )

    return RuntimeSiteConfig(
        llm_base_url=base_url,
        llm_model=model,
        llm_api_key=effective_key,
        llm_api_key_source=key_source,
        allow_self_registration=allow_reg,
        email_allowed_senders=allowed_senders,
        public_base_url=public_base,
        memit_email_token_secret=email_secret,
        memit_email_token_secret_source=email_secret_source,
        jmap_session_url=_resolve_str(db_settings, "jmap_session_url", env_defaults.jmap_session_url),
        jmap_username=_resolve_str(db_settings, "jmap_username", env_defaults.jmap_username),
        jmap_password=jmap_password,
        jmap_password_source=jmap_password_source,
        jmap_from_email=_resolve_str(db_settings, "jmap_from_email", env_defaults.jmap_from_email),
        password_min_length=min_pw_len,
        bootstrap_admin_emails=bootstrap_admins,
        force_https_redirect=force_https,
        oidc_issuer=_resolve_str(db_settings, "oidc_issuer", env_defaults.oidc_issuer),
        oidc_audience=_resolve_str(db_settings, "oidc_audience", env_defaults.oidc_audience),
        oidc_jwks_url=_resolve_str(db_settings, "oidc_jwks_url", env_defaults.oidc_jwks_url),
        oidc_algorithms=oidc_algs,
        oidc_actor_claim=_resolve_str(db_settings, "oidc_actor_claim", env_defaults.oidc_actor_claim)
        or "sub",
        oidc_roles_claim=_resolve_str(db_settings, "oidc_roles_claim", env_defaults.oidc_roles_claim)
        or "groups",
        oidc_provider_name=_resolve_str(
            db_settings, "oidc_provider_name", env_defaults.oidc_provider_name
        )
        or "oidc",
    )


class RuntimeConfigHolder:
    """Mutable isolate-level cache of resolved runtime config backed by SiteSettingsStore."""

    def __init__(
        self,
        env_defaults: EnvConfigDefaults,
        settings_store: SiteSettingsStore | None,
    ) -> None:
        self._env_defaults = env_defaults
        self._store = settings_store
        self._loaded = settings_store is None
        self._current = resolve_runtime_config(env_defaults, {})

    @property
    def current(self) -> RuntimeSiteConfig:
        """Return the currently cached RuntimeSiteConfig."""
        return self._current

    async def get(self) -> RuntimeSiteConfig:
        """Ensure DB settings have been loaded once, then return RuntimeSiteConfig."""
        if not self._loaded and self._store is not None:
            await self.reload()
        return self._current

    async def reload(self) -> RuntimeSiteConfig:
        """Reload settings from the backing store, auto-bootstrapping schema if missing."""
        if self._store is None:
            self._loaded = True
            self._current = resolve_runtime_config(self._env_defaults, {})
            return self._current
        try:
            db_settings = await self._store.get_all()
        except Exception:
            await self._store.ensure_schema()
            db_settings = await self._store.get_all()
        self._loaded = True
        self._current = resolve_runtime_config(self._env_defaults, db_settings)
        return self._current

    async def update(self, updates: dict[str, str], updated_at: str) -> RuntimeSiteConfig:
        """Persist settings updates and refresh the cached config immediately."""
        if self._store is None:
            raise RuntimeError("No SiteSettingsStore configured.")
        await self._store.ensure_schema()
        await self._store.set_many(updates, updated_at)
        return await self.reload()
