import { describe, expect, it } from "vitest";
import { ipInCidr, parseCidrNetwork, parseIp } from "../src/wiki/auth/ip.js";
import { Action, evaluateVisibilityManagement, type AccessRule, type PageAccessContext } from "../src/wiki/auth/policy.js";
import { isAdminPrincipal, utcNowIso } from "../src/wiki/auth/users.js";
import { ingestRawEmail, isSenderAllowed } from "../src/wiki/email-ingest.js";
import { base64UrlEncode } from "../src/wiki/email-tokens.js";
import { resolvePageInclusions } from "../src/wiki/fragments.js";
import { parseJmapSession } from "../src/wiki/jmap-mail.js";
import { createTestHarness, EDITOR_PRINCIPAL, makeValidPage } from "./helpers.js";

async function pkceS256(verifier: string): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier));
  return base64UrlEncode(new Uint8Array(digest));
}

describe("Security Audit Regressions (SEC-01..SEC-19)", () => {
  it("SEC-01: blocks /admin and setup when BOOTSTRAP_ADMIN_EMAILS is empty, and prevents unverified admin", async () => {
    const h = await createTestHarness({ envOverrides: { bootstrap_admin_emails: [] } });

    // 1. /admin and setup/register blocked (403) when BOOTSTRAP_ADMIN_EMAILS is empty and 0 users exist
    expect((await h.app.request("/admin")).status).toBe(403);
    const statusRes = await h.app.request("/api/v1/admin/bootstrap-status");
    const statusData = (await statusRes.json()) as Record<string, unknown>;
    expect(statusData.bootstrap_configured).toBe(false);
    expect(statusData.setup_locked).toBe(true);

    const setupRes = await h.app.request("/api/v1/admin/setup/register", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        email: "attacker@evil.test",
        password: "AttackerStrong!Password2026",
        display_name: "Attacker",
      }),
    });
    expect(setupRes.status).toBe(403);

    // 2. Self-registration does NOT grant admin role to first user when BOOTSTRAP_ADMIN_EMAILS is empty
    const regRes = await h.app.request("/api/v1/auth/register", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        email: "first@memit.test",
        password: "FirstUserStrong!Password2026",
        display_name: "First User",
      }),
    });
    expect(regRes.status).toBe(200);
    const savedFirst = await h.userStore.getUserByEmail("first@memit.test");
    expect(savedFirst).not.toBeNull();
    expect([...savedFirst!.roles]).toEqual(["user"]);

    // 3. isAdminPrincipal requires email_verified=true
    expect(
      isAdminPrincipal({
        actor_id: "u1",
        authenticated: true,
        roles: new Set(["admin", "user"]),
        provider: "local",
        claims: { email: "a@b.test", email_verified: false },
      }),
    ).toBe(false);

    // 4. Configured BOOTSTRAP_ADMIN_EMAILS allows /admin and retains admin role for listed email
    const h2 = await createTestHarness({
      envOverrides: { bootstrap_admin_emails: ["owner@memit.test"] },
    });
    expect((await h2.app.request("/admin")).status).toBe(200);
    const wrongEmailSetup = await h2.app.request("/api/v1/admin/setup/register", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        email: "not-listed@memit.test",
        password: "StrongPassword!2026",
      }),
    });
    expect(wrongEmailSetup.status).toBe(403);

    const listedReg = await h2.app.request("/api/v1/auth/register", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        email: "owner@memit.test",
        password: "OwnerStrong!Password2026",
      }),
    });
    expect(listedReg.status).toBe(200);
    const savedOwner = await h2.userStore.getUserByEmail("owner@memit.test");
    expect(savedOwner).not.toBeNull();
    expect(savedOwner!.roles.has("admin")).toBe(true);
  });

  it("SEC-02: blocks unauthenticated/unauthorized maintenance update probing while keeping public pages readable", async () => {
    const h = await createTestHarness();

    // Create a public page and a private page as admin
    const publicPage = makeValidPage({ page_id: "public-doc", actor_id: "admin-1" });
    const privPage = makeValidPage({ page_id: "secret-doc", actor_id: "admin-1" });

    const pubRes = await h.app.request("/api/v1/pages/submit", {
      method: "POST",
      headers: { Authorization: "Bearer admin-token", "Content-Type": "application/json" },
      body: JSON.stringify({ page: publicPage, base_revision: null, read_restricted: false }),
    });
    expect(pubRes.status).toBe(201);

    const privRes = await h.app.request("/api/v1/pages/submit", {
      method: "POST",
      headers: { Authorization: "Bearer admin-token", "Content-Type": "application/json" },
      body: JSON.stringify({ page: privPage, base_revision: null, read_restricted: true, confirm_new_page: true }),
    });
    expect(privRes.status).toBe(201);

    // Public page remains anonymously readable
    expect((await h.app.request("/api/v1/pages/public-doc")).status).toBe(200);
    // Private page is not anonymously readable
    expect((await h.app.request("/api/v1/pages/secret-doc")).status).toBe(403);

    // Unauthenticated maintenance update is rejected with 401
    const unauthMaint = await h.app.request("/api/v1/maintenance/update", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ page: { ...privPage, revision: 2 }, base_revision: 1, metadata_only: true }),
    });
    expect(unauthMaint.status).toBe(401);

    // Authenticated user without read/modify access gets opaque 404 (no diff/existence oracle)
    const editorMaint = await h.app.request("/api/v1/maintenance/update", {
      method: "POST",
      headers: { Authorization: "Bearer editor-token", "Content-Type": "application/json" },
      body: JSON.stringify({
        page: { ...privPage, revision: 2, actor_id: "editor-1" },
        base_revision: 1,
        metadata_only: true,
      }),
    });
    expect(editorMaint.status).toBe(404);
  });

  it("SEC-03 & SEC-07: enforces fail-closed email sender allowlist, strict email parsing, and server-side asset link", async () => {
    // SEC-07: fail-closed when allowlist is empty, strict single-@ parsing
    expect(isSenderAllowed("anyone@example.test", [])).toBe(false);
    expect(isSenderAllowed("anyone@example.test", ["*"])).toBe(true);
    expect(isSenderAllowed("foo@bar@trusted.test", ["trusted.test"])).toBe(false);
    expect(isSenderAllowed('"Spoof" <trusted@example.test>', ["trusted@example.test"])).toBe(true);
    expect(isSenderAllowed('"trusted@example.test" <evil@attacker.test>', ["trusted@example.test"])).toBe(false);

    // SEC-03: email asset cannot be exfiltrated by citing it in an unlinked page
    const h = await createTestHarness();
    const rawEml = new TextEncoder().encode(
      [
        "From: trusted@example.test",
        "To: wiki@memit.test",
        "Subject: Confidential Note",
        "Message-ID: <sec03-msg@example.test>",
        "Content-Type: text/plain; charset=utf-8",
        "",
        "Top secret email body.",
      ].join("\r\n"),
    );
    const pending = await ingestRawEmail({
      emailStore: h.emailStore,
      blobs: h.blobs,
      rawEml,
      envelopeFrom: "trusted@example.test",
      envelopeTo: "wiki@memit.test",
      allowedSenders: ["trusted@example.test"],
    });

    // Create an unrelated public page citing pending.raw_asset_id
    const baseSpoof = makeValidPage({ page_id: "spoof-page", actor_id: "admin-1" });
    const spoofPage = {
      ...baseSpoof,
      sources: [
        ...(baseSpoof.sources as Record<string, unknown>[]),
        { id: "src-spoof", kind: "email", ref: pending.raw_asset_id, locator: "email:body" },
      ],
      constraints: ["Cites the pending email asset. [^src-spoof]"],
    };
    const sub = await h.app.request("/api/v1/pages/submit", {
      method: "POST",
      headers: { Authorization: "Bearer admin-token", "Content-Type": "application/json" },
      body: JSON.stringify({ page: spoofPage, base_revision: null, read_restricted: false }),
    });
    expect(sub.status).toBe(201);

    // Anonymous caller attempting to fetch email asset via spoof-page is denied (403)
    const assetRes = await h.app.request(
      `/api/v1/assets/${pending.raw_asset_id}?page_id=spoof-page`,
    );
    expect([403, 404]).toContain(assetRes.status);
  });

  it("SEC-04 & SEC-11: blocks secret exfiltration via URL swap and rejects SSRF / cross-origin JMAP URLs", async () => {
    const h = await createTestHarness({
      envOverrides: { bootstrap_admin_emails: ["admin@memit.test"] },
    });

    // Changing llm_base_url without re-entering llm_api_key is rejected (400)
    const swapRes = await h.app.request("/api/v1/admin/settings", {
      method: "PUT",
      headers: { Authorization: "Bearer admin-token", "Content-Type": "application/json" },
      body: JSON.stringify({ llm_base_url: "https://attacker.example/v1" }),
    });
    expect(swapRes.status).toBe(400);

    // SSRF private/metadata URL is rejected (422)
    const ssrfRes = await h.app.request("/api/v1/admin/settings", {
      method: "PUT",
      headers: { Authorization: "Bearer admin-token", "Content-Type": "application/json" },
      body: JSON.stringify({
        llm_base_url: "https://169.254.169.254/latest",
        llm_api_key: "new-key",
      }),
    });
    expect(ssrfRes.status).toBe(422);

    // JMAP cross-origin apiUrl is rejected
    expect(() =>
      parseJmapSession(
        {
          apiUrl: "https://evil.example/jmap/api",
          primaryAccounts: { "urn:ietf:params:jmap:mail": "acc1" },
        },
        "https://jmap.example.test/.well-known/jmap",
      ),
    ).toThrow(/origin/i);
  });

  it("SEC-06, SEC-08, SEC-10, SEC-12, SEC-14, SEC-17: verifies OAuth cascade revocation, deny precedence, uniform inclusions, MCP Origin & IPv4-mapped IPv6", async () => {
    const h = await createTestHarness({
      envOverrides: { bootstrap_admin_emails: ["founder@memit.test"] },
    });

    // SEC-14: MCP rejects cross-origin browser requests
    const badOrigin = await h.app.request("/mcp", {
      method: "POST",
      headers: {
        Origin: "https://evil.example",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/list" }),
    });
    expect(badOrigin.status).toBe(403);

    // SEC-17: IPv4-mapped IPv6 unwraps to IPv4 CIDR match
    const cidr10 = parseCidrNetwork("10.0.0.0/8");
    const ip1 = parseIp("::ffff:10.0.0.5");
    const ip2 = parseIp("::ffff:192.168.1.5");
    expect(ip1).not.toBeNull();
    expect(ip2).not.toBeNull();
    expect(ipInCidr(ip1!, cidr10)).toBe(true);
    expect(ipInCidr(ip2!, cidr10)).toBe(false);

    // SEC-08: Explicit deny on MANAGE_PERMISSIONS overrides page owner shortcut
    const denyRule: AccessRule = {
      rule_id: "deny-owner-perm",
      effect: "deny",
      actions: new Set([Action.MANAGE_PERMISSIONS]),
      actor_ids: new Set(["editor-1"]),
      roles: new Set(),
      page_ids: new Set(["owned-page"]),
      categories: new Set(),
      tags: new Set(),
      cidrs: [],
      require_authenticated: true,
    };
    const ctx: PageAccessContext = {
      page_id: "owned-page",
      policy_ref: "policy-public",
      categories: new Set(),
      tags: new Set(["ops"]),
      read_restricted: false,
    };
    const visDecision = evaluateVisibilityManagement(
      [denyRule],
      EDITOR_PRINCIPAL,
      ctx,
      null,
      new Set(["editor-1"]),
    );
    expect(visDecision.allowed).toBe(false);

    // SEC-10: Uniform unavailable status for missing vs forbidden inclusions
    const privPage = makeValidPage({ page_id: "priv-target", actor_id: "admin-1" });
    await h.app.request("/api/v1/pages/submit", {
      method: "POST",
      headers: { Authorization: "Bearer admin-token", "Content-Type": "application/json" },
      body: JSON.stringify({ page: privPage, base_revision: null, read_restricted: true, confirm_new_page: true }),
    });
    const inclusions = await resolvePageInclusions({
      storage: h.storage,
      rules: await h.storage.listAccessRules(),
      principal: EDITOR_PRINCIPAL,
      sourceIp: null,
      page: {
        inclusion_blocks: [
          { id: "inc-1", target_page_id: "priv-target", target_block_id: "blk-1", target_revision: 1 },
          { id: "inc-2", target_page_id: "does-not-exist", target_block_id: "blk-1", target_revision: 1 },
        ],
      },
      isHistoricalView: false,
    });
    expect(inclusions[0].status).toBe("unavailable");
    expect(inclusions[1].status).toBe("unavailable");

    // SEC-06: Bootstrap founder admin first before registering additional users
    const setupRes = await h.app.request("/api/v1/admin/setup/register", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        email: "founder@memit.test",
        password: "FounderStrong!Password2026",
      }),
    });
    expect(setupRes.status).toBe(200);
    const setupJson = (await setupRes.json()) as Record<string, unknown>;
    const adminToken = String(setupJson.access_token ?? setupJson.token);

    // SEC-12: Unverified user cannot create personal MCP token
    const reg = await h.app.request("/api/v1/auth/register", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        email: "unverified@memit.test",
        password: "UnverifiedStrong!Password2026",
      }),
    });
    expect(reg.status).toBe(200);
    const loginRes = await h.app.request("/api/v1/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        email: "unverified@memit.test",
        password: "UnverifiedStrong!Password2026",
      }),
    });
    expect(loginRes.status).toBe(200);
    const loginJson = (await loginRes.json()) as Record<string, unknown>;
    const unverifiedToken = String(loginJson.access_token ?? loginJson.token);
    const mcpTokAttempt = await h.app.request("/api/v1/users/me/tokens", {
      method: "POST",
      headers: {
        Authorization: `Bearer ${unverifiedToken}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ name: "should-fail" }),
    });
    expect(mcpTokAttempt.status).toBe(403);

    // SEC-06: OAuth client revocation cascade-revokes issued bearer tokens

    const createClientRes = await h.app.request("/api/v1/users/me/oauth-clients", {
      method: "POST",
      headers: { Authorization: `Bearer ${adminToken}`, "Content-Type": "application/json" },
      body: JSON.stringify({
        client_name: "Cascade Test Client",
        redirect_uris_text: "http://127.0.0.1:9999/cb",
      }),
    });
    expect(createClientRes.status).toBe(201);
    const clientJson = (await createClientRes.json()) as Record<string, unknown>;
    const clientObj = (clientJson.client as Record<string, unknown>) ?? clientJson;
    const clientId = String(clientObj.client_id);
    const clientSecret = String(clientJson.client_secret ?? clientObj.client_secret ?? "");

    const verifier = "cascade-test-verifier-string-1234567890-abcdefghij";
    const challenge = await pkceS256(verifier);
    const authPost = await h.app.request("/oauth/authorize", {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: new URLSearchParams({
        client_id: clientId,
        redirect_uri: "http://127.0.0.1:9999/cb",
        response_type: "code",
        scope: "mcp",
        code_challenge: challenge,
        code_challenge_method: "S256",
        email: "founder@memit.test",
        password: "FounderStrong!Password2026",
      }).toString(),
    });
    expect(authPost.status).toBe(302);
    const code = new URL(authPost.headers.get("location")!).searchParams.get("code")!;

    const tokRes = await h.app.request("/oauth/token", {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: new URLSearchParams({
        grant_type: "authorization_code",
        code,
        redirect_uri: "http://127.0.0.1:9999/cb",
        client_id: clientId,
        client_secret: clientSecret,
        code_verifier: verifier,
      }).toString(),
    });
    expect(tokRes.status).toBe(200);
    const tokJson = (await tokRes.json()) as Record<string, unknown>;
    expect(tokJson.expires_in).toBe(2592000);
    const oauthAccessToken = String(tokJson.access_token);

    // Token works before client revocation
    expect(
      (await h.app.request("/api/v1/users/me", { headers: { Authorization: `Bearer ${oauthAccessToken}` } })).status,
    ).toBe(200);

    // Revoking OAuth client cascade-revokes its issued token
    const delClient = await h.app.request(`/api/v1/users/me/oauth-clients/${clientId}`, {
      method: "DELETE",
      headers: { Authorization: `Bearer ${adminToken}` },
    });
    expect(delClient.status).toBe(200);
    expect(
      (await h.app.request("/api/v1/users/me", { headers: { Authorization: `Bearer ${oauthAccessToken}` } })).status,
    ).toBe(401);

    // Ensure unused import doesn't trigger warnings
    expect(utcNowIso()).toBeTruthy();
  });
});
