# Identity and authorization

> The identity adapter and the permission system are replaceable by
> design. The main service never hardcodes an identity provider or a
> permission store; adapters are plugged in through the Worker env.

## Identity adapters

| Adapter | Config | Notes |
| --- | --- | --- |
| Static token | `AUTH_TOKENS_JSON` secret | JSON map `token -> {actor_id, roles[], provider, claims{}}`. Simplest option; one token per agent or person. |
| OIDC (JWKS) | `OIDC_ISSUER`, `OIDC_AUDIENCE`, `OIDC_JWKS_URL` (optional), `OIDC_ALGORITHMS` (default `RS256,ES256,PS256`), `OIDC_ACTOR_CLAIM` (default `sub`), `OIDC_ROLES_CLAIM` (default `groups`), `OIDC_PROVIDER_NAME` (default `oidc`) | Verifies RS256/ES256/PS256 access tokens against the issuer's JWKS (cached 300 s). The reference deployment runs Dex (see `docker-compose.oidc.yml` + `config/dex.yaml`). |

Adapters chain: a request is identified by the first adapter that
recognizes its credential. `whoami` reports the resolved `actor_id`,
`authenticated`, `roles`, `provider`, and the `source_ip` the server
sees (from `CF-Connecting-IP`).

## The 7 actions (independent grants)

`read`, `write`, `modify`, `delete`, `create`, `lock`, `unlock`.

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
given action on a given page from a given IP).

Rules may also match on `categories` and `tags`, so a policy can cover a
whole topic area rather than one page at a time.

## Visibility changes need their own check

When background maintenance changes tags, categories, or the graph, any
step that would change who can see something is checked separately
against the modify-permissions grant. A maintenance agent that re-tags a
page cannot leak a restricted page to readers who had no access: reads of
body text, attachments, search results, graph edges, cross-page
references, and history versions all enforce the reader's permissions.

## Practical guidance for agents

- Before submitting, call `whoami`. If `authenticated` is false and the
  deployment requires auth, your token is missing or wrong.
- If a submit fails with a permission error, call `check_access` for the
  action and page to see which condition failed, instead of guessing.
- Do not ask the user for a token to paste into chat. Tokens belong in
  the deployment's secrets (`AUTH_TOKENS_JSON`) or the IdP, never in a
  page or a prompt.
- For a personal instance, one static token with an `admin` role is
  enough. Add OIDC only when other people need accounts.
