# Identity and authorization

> The identity adapter and the permission system are replaceable by
> design. The main service never hardcodes an identity provider or a
> permission store; adapters are plugged in through the Worker env.

## Identity adapters

| Adapter | Config | Notes |
| --- | --- | --- |
| Local user + personal MCP token | D1 `users` & `user_tokens` + `BOOTSTRAP_ADMIN_EMAILS` (optional) | Unified local user source keyed by platform-unique lowercase `email`. Supports `email + password` login (`PBKDF2-HMAC-SHA256`), self-service registration, and per-user personal MCP Bearer tokens (`memit_mcp_*`). First registered user (when `users` is empty) or emails in `BOOTSTRAP_ADMIN_EMAILS` receive `["admin", "user"]` and auto-seed `bootstrap-role-admin-all` in `access_rules`. |
| Static token | `AUTH_TOKENS_JSON` secret | JSON map `token -> {actor_id, roles[], provider, claims{}}`. Simplest option for service/CI tokens. |
| OIDC (JWKS) + email binding | `OIDC_ISSUER`, `OIDC_AUDIENCE`, `OIDC_JWKS_URL` (optional), `OIDC_ALGORITHMS` (default `RS256,ES256,PS256`), `OIDC_ACTOR_CLAIM` (default `sub`), `OIDC_ROLES_CLAIM` (default `groups`), `OIDC_PROVIDER_NAME` (default `oidc`) | Verifies RS256/ES256/PS256 access tokens against the issuer's JWKS (cached 300 s) and binds to the local user by verified lowercase `email` (`email_verified=false` is rejected). Unknown verified OIDC emails are auto-provisioned as standard `user` accounts (`roles=["user"]`), unless `ALLOW_SELF_REGISTRATION` is off — then unknown emails are rejected and only existing accounts can bind. Disabled users are blocked across local login, personal MCP tokens, and OIDC. The reference deployment runs Dex (see `docker-compose.oidc.yml` + `config/dex.yaml`). |

Adapters chain: a request is identified by the first adapter that
recognizes its credential. `whoami` reports the resolved `actor_id`,
`authenticated`, `roles`, `is_admin`, `email`, `email_verified`,
`verification_notice` (when unverified), `display_name`, `provider`, and
the `source_ip` the server sees (from `CF-Connecting-IP`).

## User & personal MCP token endpoints (`/api/v1`)

- `GET /api/v1/auth/status` — public capability check (`allow_self_registration`, `oidc_configured`, `email_verification_enabled`; no credentials required; also available over MCP as `check_registration_status`). Always check this before attempting self-registration on someone else's instance.
- `POST /api/v1/auth/register` — create a local account (`email`, `password`, optional `display_name`); always returns the same generic success (200) whether or not the email was already registered, and never reveals which case it was. A new address gets a verification email; an already-registered address gets an "already have an account" email instead. (Then call `/api/v1/auth/login` for a session token.)
- `POST /api/v1/auth/login` — authenticate with `email` + `password`; returns user profile + session token.
- `GET /api/v1/users/me` — inspect current authenticated user profile (`user_id`, `email`, `display_name`, `roles`, `is_admin`, `status`, `email_verified`, `has_password`, `provider`, `created_at`, `updated_at`).
- `POST /api/v1/users/me/password` — set or update local password (allows OIDC-provisioned users to also log in locally; requires `email_verified`).
- Password policy: minimum length 12 characters by default (Worker variable `PASSWORD_MIN_LENGTH`, accepts 12–128) and maximum length 256 characters; new passwords are checked against breached-password lists — Have I Been Pwned's Pwned Passwords (k-anonymity, primary) with a bundled top-10,000 common-password list as fallback when HIBP is unreachable. A breached password is rejected with 422; existing passwords are never re-checked at login.
- Email verification and password reset (JMAP outbound mail; config: `JMAP_SESSION_URL`, `JMAP_USERNAME`, `JMAP_PASSWORD`, optional `JMAP_FROM_EMAIL`, token secret `MEMIT_EMAIL_TOKEN_SECRET`):
  - `POST /api/v1/auth/password-reset/request` — request a password-reset email (`email`); always returns the same generic success (200) whether or not the email is registered. The email links to a bilingual reset form page.
  - `POST /api/v1/auth/password-reset/confirm` — apply a reset (`token`, `new_password`); the signed token expires after 1 hour and dies automatically when the password changes. The same length + breach checks apply as for registration.
  - `GET /api/v1/auth/password-reset/form?token=...` — minimal bilingual password-entry page (language detection + toggle, same as the landing page); posts to the confirm endpoint.
  - `GET /api/v1/auth/verify-email?token=...` — marks the email verified; renders a plain English success page (or an error page for an invalid/expired token). Verification tokens expire after 24 hours. Login and read access remain allowed, while MCP writes, password changes, and password resets require a verified email.
  - `POST /api/v1/admin/test-email` — admin-only test send (`to`, optional `subject`/`body`) through the configured JMAP sender.
- `POST /api/v1/users/me/tokens` — create a personal MCP token (`memit_mcp_*`, shown once on creation).
- `GET /api/v1/users/me/tokens` — list your tokens (metadata only, never secrets).
- `DELETE /api/v1/users/me/tokens/{token_id}` — revoke one of your tokens.
- `GET /api/v1/admin/users`, `POST /api/v1/admin/users`, `PATCH /api/v1/admin/users/{user_id}` — admin-only user listing, creation, role assignment (`admin`/`user`), and enable/disable management.

## The 8 actions (independent grants)

`read`, `write`, `modify`, `delete`, `create`, `lock`, `unlock`, `manage_permissions`.

Each is enforced separately. Write does **not** imply create or modify;
lock does **not** imply unlock. Every entry point (MCP, internal API,
email ingestion, background maintenance) runs the same check for the
operation it performs.

## Default: public read

When a prompt (or submission) does not specify a read restriction and no
rule restricts the page, **anyone may read, including anonymous users**.
When updating a page, omitting the read restriction keeps the existing
one. To restrict reading, set an explicit read restriction on the page
(`read_restricted: true` at submit time, or a rule) — the public default
does not grant access to a page that has one.

## Rules: page + identity + IP + actions

A single rule may combine all four conditions; it grants only when
**every** condition matches:

- target page's stable `page_id` (or a policy reference),
- authenticated identity (`actor_id`, roles),
- source IP (single address or CIDR),
- the allowed action set.

Example: allow user A from `203.0.113.8` to modify the EPEL install page.
Change the user, the IP, the page, or the action (e.g. delete instead of
modify) and the rule does not apply.

Rules are managed through MCP (permission `MANAGE_PERMISSIONS` required):
`list_access_rules`, `upsert_access_rule`, `delete_access_rule`, and
`check_access` (ask the server whether a given principal may perform a
given action on a given page from a given IP). Page owners and admins
also manage per-page access with `set_page_readers` and `set_page_owner`
(see Ownership above).

Rules may also match on `categories` and `tags`, so a policy can cover a
whole topic area rather than one page at a time.

## Registration control

`ALLOW_SELF_REGISTRATION` (Worker var, default on) controls whether new
users may register. Set it to `false`, `0`, `no`, or `off` to close
registration. It gates both doors: local self-service registration
(`POST /api/v1/auth/register` returns 403) and OIDC auto-provisioning of
unknown verified emails (rejected; existing accounts still bind). Admins
can still create users at `POST /api/v1/admin/users`.

Turn registration off only after the admin account exists: with no users
at all and registration off, nobody can sign in except through a static
token (`AUTH_TOKENS_JSON`) carrying an `admin` role.

## Ownership: creator + admin edit

Every page has an owner. On each submit the server creates the page's
author rule (`author-access-<page_id>`, read + modify for the owner) when
none exists yet, so the creator keeps read and modify access on their own
page — including restricted pages. Only the creator and admins may edit a
page; delete, lock, and unlock stay admin-only.

- Any authenticated user may create pages by default (an explicit deny
  rule can close creation), and the creator may restrict their own new
  page without `manage_permissions`.
- The owner manages who can read the page with `set_page_readers`
  (page owner or `manage_permissions`): name reader emails, and the
  server resolves them to user accounts. An empty list deletes the
  readers rule. Never store an empty allow rule — one with no actor
  constraint matches every caller.
- An admin moves ownership with `set_page_owner` (`manage_permissions`
  required): give the new owner's email. The previous owner loses read
  and modify access unless named as a reader; the readers rule is left
  untouched.

## Visibility changes need their own check

When background maintenance changes tags, categories, or the graph, any
step that would change who can see something is checked separately
against the page owner or the modify-permissions grant. A maintenance agent that re-tags a
page cannot leak a restricted page to readers who had no access: reads of
body text, attachments, search results, graph edges, cross-page
references, and history versions all enforce the reader's permissions.

## Practical guidance for agents

- Before submitting, call `whoami`. If `authenticated` is false and the
  deployment requires auth, your token is missing or wrong. Check `is_admin`
  and `email` to confirm whether you have administrator privileges, and
  check `email_verified`: if `false`, share `verification_notice` with the
  user so they can open their verification email before retrying writes.
- If a submit fails with a permission error, call `check_access` for the
  action and page to see which condition failed, instead of guessing.
- Users can register/log in via `/api/v1/auth/register` or `/api/v1/auth/login`
  (or authenticate via OIDC) and generate their own personal MCP tokens at
  `POST /api/v1/users/me/tokens`.
- Do not ask the user for a token to paste into chat. Tokens belong in
  the deployment's secrets (`AUTH_TOKENS_JSON`), personal MCP tokens, or the
  IdP, never in a page or a prompt.
- For a personal instance, one static token with an `admin` role or the
  first registered local user is enough. Add OIDC when other people need
  accounts; verified OIDC emails automatically bind to matching local users
  or provision as `user`.
