import { describe, expect, it } from "vitest";
import { base64UrlEncode } from "../src/wiki/email-tokens.js";
import { createTestHarness } from "./helpers.js";

async function pkceS256(verifier: string): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier));
  return base64UrlEncode(new Uint8Array(digest));
}

describe("Users, Initial Admin Setup, Admin Settings, Tokens & OAuth 2.1 + PKCE", () => {
  it("supports atomic initial admin bootstrap, login, token creation, and admin settings update", async () => {
    const h = await createTestHarness({
      envOverrides: { bootstrap_admin_emails: ["founder@memit.test"] },
    });

    // 1. Setup status shows needs_setup=true before any user exists
    const statusBefore = await h.app.request("/api/v1/admin/bootstrap-status");
    expect(statusBefore.status).toBe(200);
    const statusJson = (await statusBefore.json()) as Record<string, unknown>;
    expect(statusJson.has_admin).toBe(false);

    // 2. Initial admin setup
    const setupRes = await h.app.request("/api/v1/admin/setup/register", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        email: "founder@memit.test",
        password: "FounderStrong!Password2026",
        display_name: "Founder Admin",
      }),
    });
    expect(setupRes.status).toBe(200);
    const setupData = (await setupRes.json()) as Record<string, unknown>;
    expect(setupData.ok).toBe(true);
    const adminToken = String(setupData.access_token ?? setupData.token);
    expect(adminToken.length).toBeGreaterThan(20);

    // 3. Second setup attempt is rejected (409)
    const setupAgain = await h.app.request("/api/v1/admin/setup/register", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        email: "hacker@memit.test",
        password: "AnotherStrong!Password2026",
        display_name: "Hacker",
      }),
    });
    expect(setupAgain.status).toBe(403);

    // 4. Admin can read & update runtime settings in D1
    const getSettings = await h.app.request("/api/v1/admin/settings", {
      headers: { Authorization: `Bearer ${adminToken}` },
    });
    expect(getSettings.status).toBe(200);

    const putSettings = await h.app.request("/api/v1/admin/settings", {
      method: "PUT",
      headers: {
        Authorization: `Bearer ${adminToken}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        llm_model: "gpt-4.1-mini",
        allow_self_registration: true,
      }),
    });
    expect(putSettings.status).toBe(200);
    const updatedCfg = (await putSettings.json()) as Record<string, unknown>;
    expect(updatedCfg.llm_model).toBe("gpt-4.1-mini");

    // 5. Personal MCP token lifecycle
    const tokCreate = await h.app.request("/api/v1/users/me/tokens", {
      method: "POST",
      headers: {
        Authorization: `Bearer ${adminToken}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ name: "claude-desktop", expires_in_days: 30 }),
    });
    expect([200, 201]).toContain(tokCreate.status);
    const tokData = (await tokCreate.json()) as Record<string, unknown>;
    const mcpToken = String(tokData.access_token ?? tokData.token);
    expect(mcpToken.length).toBeGreaterThan(20);

    // Verify new token works on /api/v1/me
    const meRes = await h.app.request("/api/v1/users/me", {
      headers: { Authorization: `Bearer ${mcpToken}` },
    });
    expect(meRes.status).toBe(200);
    const meData = (await meRes.json()) as Record<string, unknown>;
    expect(meData.email).toBe("founder@memit.test");

    // Revoke token
    const tokenId = String((tokData.token_record as Record<string, unknown> | undefined)?.token_id ?? tokData.token_id);
    const revokeRes = await h.app.request(`/api/v1/users/me/tokens/${tokenId}`, {
      method: "DELETE",
      headers: { Authorization: `Bearer ${adminToken}` },
    });
    expect(revokeRes.status).toBe(200);

    const meAfterRevoke = await h.app.request("/api/v1/users/me", {
      headers: { Authorization: `Bearer ${mcpToken}` },
    });
    expect(meAfterRevoke.status).toBe(401);
  });

  it("completes full OAuth 2.1 + PKCE S256 + DCR + RFC 9728/8414 discovery flow", async () => {
    const h = await createTestHarness({
      envOverrides: { bootstrap_admin_emails: ["oauth-user@memit.test"] },
    });

    // Bootstrap user
    await h.app.request("/api/v1/admin/setup/register", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        email: "oauth-user@memit.test",
        password: "OAuthStrong!Password2026",
        display_name: "OAuth User",
      }),
    });

    // 1. Discovery endpoints
    const prm = await h.app.request("/.well-known/oauth-protected-resource");
    expect(prm.status).toBe(200);
    const prmData = (await prm.json()) as Record<string, unknown>;
    expect(prmData.resource).toBeTruthy();

    const asm = await h.app.request("/.well-known/oauth-authorization-server");
    expect(asm.status).toBe(200);
    const asmData = (await asm.json()) as Record<string, unknown>;
    expect(asmData.code_challenge_methods_supported).toContain("S256");

    // 2. Dynamic Client Registration (RFC 7591)
    const dcrRes = await h.app.request("/oauth/register", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        client_name: "Test MCP Client",
        redirect_uris: ["http://127.0.0.1:4321/callback"],
      }),
    });
    expect(dcrRes.status).toBe(201);
    const dcr = (await dcrRes.json()) as Record<string, unknown>;
    const clientId = String(dcr.client_id);

    // 3. GET /oauth/authorize renders HTML consent form
    const verifier = "a-very-long-pkce-code-verifier-string-for-s256-test-1234567890";
    const challenge = await pkceS256(verifier);
    const authUrl =
      `/oauth/authorize?client_id=${encodeURIComponent(clientId)}` +
      `&redirect_uri=${encodeURIComponent("http://127.0.0.1:4321/callback")}` +
      `&response_type=code&state=xyz123&scope=mcp` +
      `&code_challenge=${encodeURIComponent(challenge)}&code_challenge_method=S256`;

    const authGet = await h.app.request(authUrl);
    expect(authGet.status).toBe(200);
    expect(await authGet.text()).toContain("Test MCP Client");

    // 4. POST /oauth/authorize issues authorization code redirect
    const form = new URLSearchParams({
      client_id: clientId,
      redirect_uri: "http://127.0.0.1:4321/callback",
      response_type: "code",
      state: "xyz123",
      scope: "mcp",
      code_challenge: challenge,
      code_challenge_method: "S256",
      email: "oauth-user@memit.test",
      password: "OAuthStrong!Password2026",
    });
    const authPost = await h.app.request("/oauth/authorize", {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: form.toString(),
    });
    expect(authPost.status).toBe(302);
    const loc = new URL(authPost.headers.get("location")!);
    expect(loc.searchParams.get("state")).toBe("xyz123");
    const code = loc.searchParams.get("code")!;
    expect(code).toBeTruthy();

    // 5. POST /oauth/token exchanges code + verifier for bearer access_token
    const tokenRes = await h.app.request("/oauth/token", {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: new URLSearchParams({
        grant_type: "authorization_code",
        code,
        redirect_uri: "http://127.0.0.1:4321/callback",
        client_id: clientId,
        code_verifier: verifier,
      }).toString(),
    });
    expect(tokenRes.status).toBe(200);
    const tokenData = (await tokenRes.json()) as Record<string, unknown>;
    expect(tokenData.token_type).toBe("Bearer");
    expect(String(tokenData.access_token).startsWith("memit_")).toBe(true);
  });
});
