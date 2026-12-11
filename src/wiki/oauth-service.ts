/**
 * OAuth 2.0 client management and authorization code flow for Cloud MCP.
 */

import type { Principal } from "./auth/identity";
import {
  generateBearerToken,
  hashToken,
  isAdminPrincipal,
  normalizeEmail,
  randomHex,
  randomTokenUrlsafe,
  utcFutureIso,
  utcFutureMinutesIso,
  utcNowIso,
  verifyPassword,
} from "./auth/users";
import { base64UrlEncode, timingSafeEqual } from "./email-tokens";
import { type OperationResult, errResult, okResult } from "./operation-result";
import type {
  OAuthClientRecord,
  OAuthCodeRecord,
  UserStore,
  UserTokenRecord,
} from "./storage/types";

const LOCAL_HOSTS = new Set(["localhost", "127.0.0.1", "::1", "[::1]"]);
const encoder = new TextEncoder();

export function parseRedirectUris(rawText: string): string[] {
  const seen: string[] = [];
  for (const part of rawText.trim().split(/[\s,]+/)) {
    const uri = part.trim();
    if (!uri) continue;
    let parsed: URL;
    try {
      parsed = new URL(uri);
    } catch {
      throw new Error(
        `Redirect URI must use https:// (or http://localhost / 127.0.0.1): ${uri}`,
      );
    }
    if (parsed.hash) {
      throw new Error(`Redirect URI must not contain a fragment: ${uri}`);
    }
    const host = parsed.hostname.toLowerCase();
    const isHttps = parsed.protocol === "https:" && Boolean(parsed.host);
    const isLocalHttp = parsed.protocol === "http:" && LOCAL_HOSTS.has(host);
    if (!isHttps && !isLocalHttp) {
      throw new Error(
        `Redirect URI must use https:// (or http://localhost / 127.0.0.1): ${uri}`,
      );
    }
    if (!seen.includes(uri)) {
      seen.push(uri);
    }
  }
  if (seen.length === 0) {
    throw new Error("At least one valid redirect URI is required.");
  }
  return seen;
}

function serializeOAuthClient(client: OAuthClientRecord): Record<string, unknown> {
  return {
    client_id: client.client_id,
    owner_user_id: client.owner_user_id,
    client_name: client.client_name,
    client_secret_prefix: client.client_secret_prefix,
    redirect_uris_text: client.redirect_uris_text,
    revoked_at: client.revoked_at,
    created_at: client.created_at,
  };
}

function oauthError(
  error: string,
  description: string,
  status: number,
): [Record<string, unknown>, number] {
  return [{ error, error_description: description }, status];
}

export async function createMyOAuthClient(opts: {
  userStore: UserStore;
  principal: Principal;
  clientName: string;
  redirectUrisText: string;
}): Promise<OperationResult> {
  if (!opts.principal.authenticated || !opts.principal.actor_id) {
    return errResult("unauthenticated", 401, "Authentication is required.");
  }
  const user = await opts.userStore.getUserById(opts.principal.actor_id);
  if (!user || user.status !== "active") {
    return errResult(
      "forbidden",
      403,
      "Active unified user account required to create OAuth clients.",
    );
  }
  let uris: string[];
  try {
    uris = parseRedirectUris(opts.redirectUrisText);
  } catch (err) {
    return errResult("validation_failed", 422, (err as Error).message);
  }

  const cleanName = opts.clientName.trim() || "Cloud MCP";
  const clientId = `memit_cid_${randomHex(12)}`;
  const rawSecret = `memit_csec_${randomTokenUrlsafe(32)}`;
  const record: OAuthClientRecord = {
    client_id: clientId,
    owner_user_id: user.user_id,
    client_name: cleanName,
    client_secret_prefix: rawSecret.slice(0, 17),
    client_secret_hash: await hashToken(rawSecret),
    redirect_uris_text: uris.join("\n"),
    revoked_at: null,
    created_at: utcNowIso(),
  };
  await opts.userStore.createOAuthClient(record);
  return okResult(
    "created",
    `Created OAuth client '${record.client_id}'; copy client_secret now.`,
    {
      client_secret: rawSecret,
      ...serializeOAuthClient(record),
    },
    201,
  );
}

export async function listMyOAuthClients(
  userStore: UserStore,
  principal: Principal,
  includeRevoked: boolean,
): Promise<OperationResult> {
  if (!principal.authenticated || !principal.actor_id) {
    return errResult("unauthenticated", 401, "Authentication is required.");
  }
  const clients = await userStore.listOAuthClientsForUser(principal.actor_id, includeRevoked);
  return okResult("ok", `Found ${clients.length} OAuth client(s).`, {
    count: clients.length,
    clients: clients.map(serializeOAuthClient),
  });
}

export async function revokeMyOAuthClient(
  userStore: UserStore,
  principal: Principal,
  clientId: string,
): Promise<OperationResult> {
  if (!principal.authenticated || !principal.actor_id) {
    return errResult("unauthenticated", 401, "Authentication is required.");
  }
  const ownerFilter = isAdminPrincipal(principal) ? null : principal.actor_id;
  const nowIso = utcNowIso();
  const revoked = await userStore.revokeOAuthClient(clientId, ownerFilter, nowIso);
  if (!revoked) {
    return errResult("not_found", 404, "OAuth client not found or already revoked.");
  }
  const targetUserIds = new Set<string>();
  if (principal.actor_id) targetUserIds.add(principal.actor_id);
  const clientRec = await userStore.getOAuthClient(clientId);
  if (clientRec?.owner_user_id) targetUserIds.add(clientRec.owner_user_id);
  const tag = `[${clientId}]`;
  for (const uid of targetUserIds) {
    const tokens = await userStore.listTokensForUser(uid, false);
    for (const tok of tokens) {
      if (tok.name.includes(tag)) {
        await userStore.revokeToken(tok.token_id, uid, nowIso);
      }
    }
  }
  return okResult("ok", `Revoked OAuth client '${clientId}'.`, {
    client_id: clientId,
    revoked: true,
  });
}

export async function registerDynamicOAuthClient(
  userStore: UserStore,
  clientName: string,
  redirectUris: readonly string[],
): Promise<[Record<string, unknown>, number]> {
  if (redirectUris.length === 0 || redirectUris.length > 10) {
    return oauthError("invalid_redirect_uri", "redirect_uris must contain between 1 and 10 URIs.", 400);
  }
  for (const u of redirectUris) {
    if (String(u).length > 512) {
      return oauthError("invalid_redirect_uri", "Each redirect_uri must be at most 512 characters.", 400);
    }
  }
  let uris: string[];
  try {
    uris = parseRedirectUris(redirectUris.join("\n"));
  } catch (err) {
    return oauthError("invalid_redirect_uri", (err as Error).message, 400);
  }
  const cleanName = (clientName.trim() || "MCP Client").slice(0, 120);
  const clientId = `memit_cid_${randomHex(12)}`;
  const record: OAuthClientRecord = {
    client_id: clientId,
    owner_user_id: null,
    client_name: cleanName,
    client_secret_prefix: "",
    client_secret_hash: "",
    redirect_uris_text: uris.join("\n"),
    revoked_at: null,
    created_at: utcNowIso(),
  };
  await userStore.createOAuthClient(record);
  return [
    {
      client_id: record.client_id,
      client_name: record.client_name,
      redirect_uris: uris,
      token_endpoint_auth_method: "none",
      grant_types: ["authorization_code"],
      response_types: ["code"],
    },
    201,
  ];
}

export async function validateAuthorizeRequest(opts: {
  userStore: UserStore;
  clientId: string;
  redirectUri: string;
  responseType: string;
  codeChallenge: string;
  codeChallengeMethod: string;
}): Promise<[OAuthClientRecord | null, string | null]> {
  if (opts.responseType !== "code") {
    return [null, "Unsupported response_type; expected 'code'."];
  }
  if (!opts.clientId.trim()) {
    return [null, "Missing client_id."];
  }
  const client = await opts.userStore.getOAuthClient(opts.clientId.trim());
  if (!client || client.revoked_at !== null) {
    return [null, "Unknown or revoked client_id."];
  }
  const allowed = parseRedirectUris(client.redirect_uris_text);
  if (!allowed.includes(opts.redirectUri)) {
    return [null, "redirect_uri is not registered for this client."];
  }
  if (!opts.codeChallenge) {
    return [null, "OAuth 2.1 requires PKCE code_challenge with S256."];
  }
  if (opts.codeChallengeMethod !== "S256") {
    return [null, "Only PKCE code_challenge_method=S256 is supported."];
  }
  return [client, null];
}

export async function authorizeWithCredentials(opts: {
  userStore: UserStore;
  client: OAuthClientRecord;
  email: string;
  password: string;
  redirectUri: string;
  scope: string;
  codeChallenge: string;
  codeChallengeMethod: string;
}): Promise<[string | null, string | null]> {
  let cleanEmail: string;
  try {
    cleanEmail = normalizeEmail(opts.email);
  } catch {
    return [null, "Invalid email or password."];
  }
  const user = await opts.userStore.getUserByEmail(cleanEmail);
  if (!user || user.status !== "active") {
    return [null, "Invalid email or password."];
  }
  if (!(await verifyPassword(opts.password, user.password_hash))) {
    return [null, "Invalid email or password."];
  }

  const rawCode = `memit_code_${randomTokenUrlsafe(24)}`;
  const nowIso = utcNowIso();
  const record: OAuthCodeRecord = {
    code_hash: await hashToken(rawCode),
    client_id: opts.client.client_id,
    user_id: user.user_id,
    redirect_uri: opts.redirectUri,
    scope: opts.scope.trim() || "mcp",
    code_challenge: opts.codeChallenge,
    code_challenge_method: opts.codeChallenge ? opts.codeChallengeMethod : "",
    expires_at: utcFutureMinutesIso(5),
    used_at: null,
    created_at: nowIso,
  };
  await opts.userStore.createOAuthCode(record);
  return [rawCode, null];
}

async function verifyPkceS256(codeVerifier: string, expectedChallenge: string): Promise<boolean> {
  if (!codeVerifier) return false;
  const buf = await crypto.subtle.digest("SHA-256", encoder.encode(codeVerifier));
  const computed = base64UrlEncode(new Uint8Array(buf));
  return timingSafeEqual(encoder.encode(computed), encoder.encode(expectedChallenge));
}

export async function exchangeAuthorizationCode(opts: {
  userStore: UserStore;
  grantType: string;
  code: string;
  redirectUri: string;
  clientId: string;
  clientSecret: string;
  codeVerifier: string;
}): Promise<[Record<string, unknown>, number]> {
  if (opts.grantType !== "authorization_code") {
    return oauthError("unsupported_grant_type", "Only authorization_code is supported.", 400);
  }
  if (!opts.code.trim() || !opts.clientId.trim() || !opts.redirectUri.trim()) {
    return oauthError("invalid_request", "Missing code, client_id, or redirect_uri.", 400);
  }

  const client = await opts.userStore.getOAuthClient(opts.clientId.trim());
  if (!client || client.revoked_at !== null) {
    return oauthError("invalid_client", "Unknown or revoked OAuth client.", 401);
  }
  if (client.client_secret_hash) {
    if (!opts.clientSecret) {
      return oauthError("invalid_client", "Invalid client credentials.", 401);
    }
    const providedHash = await hashToken(opts.clientSecret);
    if (
      !timingSafeEqual(
        encoder.encode(providedHash),
        encoder.encode(client.client_secret_hash),
      )
    ) {
      return oauthError("invalid_client", "Invalid client credentials.", 401);
    }
  }

  const record = await opts.userStore.consumeOAuthCode(await hashToken(opts.code.trim()), utcNowIso());
  if (!record) {
    return oauthError("invalid_grant", "Authorization code is invalid, expired, or used.", 400);
  }
  if (record.client_id !== client.client_id || record.redirect_uri !== opts.redirectUri) {
    return oauthError(
      "invalid_grant",
      "Authorization code does not match client or redirect_uri.",
      400,
    );
  }
  if (record.code_challenge && !(await verifyPkceS256(opts.codeVerifier, record.code_challenge))) {
    return oauthError("invalid_grant", "PKCE code_verifier verification failed.", 400);
  }

  const user = await opts.userStore.getUserById(record.user_id);
  if (!user || user.status !== "active") {
    return oauthError("invalid_grant", "User account is disabled or missing.", 400);
  }

  const [rawToken, prefix, tokenHash] = await generateBearerToken("mcp");
  const oauthTtlHours = 24 * 30;
  const tag = `[${client.client_id}]`;
  const labelPrefix = `OAuth: ${client.client_name}`.slice(0, Math.max(8, 79 - tag.length));
  const tok: UserTokenRecord = {
    token_id: `tok-${randomHex(8)}`,
    user_id: user.user_id,
    name: `${labelPrefix} ${tag}`,
    token_kind: "mcp",
    token_prefix: prefix,
    token_hash: tokenHash,
    expires_at: utcFutureIso(oauthTtlHours),
    last_used_at: null,
    revoked_at: null,
    created_at: utcNowIso(),
  };
  await opts.userStore.createToken(tok);
  return [
    {
      access_token: rawToken,
      token_type: "Bearer",
      expires_in: oauthTtlHours * 3600,
      scope: "mcp",
    },
    200,
  ];
}
