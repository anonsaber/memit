/**
 * Local password/token authentication and OIDC email-binding identity adapters.
 *
 * Wire-compatible with Python PBKDF2-HMAC-SHA256 hashes:
 *   pbkdf2_sha256$<iterations>$<salt_urlsafe_b64>$<digest_urlsafe_b64>
 */

import {
  base64UrlDecode,
  base64UrlEncode,
  base64UrlEncodePadded,
  sha256Hex,
  timingSafeEqual,
} from "../email-tokens";
import {
  DEFAULT_MIN_PASSWORD_LENGTH,
  MAX_PASSWORD_LENGTH,
  MIN_PASSWORD_LENGTH_CEILING,
  MIN_PASSWORD_LENGTH_FLOOR,
  resolveMinPasswordLength,
} from "../storage/d1-user-settings-store";
import {
  DuplicateEmailError,
  type TokenKind,
  type UserRecord,
  type UserStore,
} from "../storage/types";
import {
  type IdentityAdapter,
  type Principal,
  type RequestAuthContext,
  parseBearerToken,
} from "./identity";

export {
  DEFAULT_MIN_PASSWORD_LENGTH,
  MAX_PASSWORD_LENGTH,
  MIN_PASSWORD_LENGTH_CEILING,
  MIN_PASSWORD_LENGTH_FLOOR,
  resolveMinPasswordLength,
};

export const WEBCRYPTO_PBKDF2_ITERATIONS = 100_000;
export const TOKEN_LAST_USED_THROTTLE_SECONDS = 900;

const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;
const encoder = new TextEncoder();

export function randomHex(byteCount: number): string {
  const bytes = new Uint8Array(byteCount);
  crypto.getRandomValues(bytes);
  let out = "";
  for (let i = 0; i < bytes.length; i++) {
    out += bytes[i].toString(16).padStart(2, "0");
  }
  return out;
}

export function randomTokenUrlsafe(byteCount: number): string {
  const bytes = new Uint8Array(byteCount);
  crypto.getRandomValues(bytes);
  return base64UrlEncode(bytes);
}

export function normalizeEmail(rawEmail: string): string {
  const cleaned = rawEmail.trim().toLowerCase();
  if (!cleaned || cleaned.length > 254 || !EMAIL_RE.test(cleaned)) {
    throw new Error(`Invalid email address: '${rawEmail}'.`);
  }
  return cleaned;
}

export function validatePasswordStrength(
  password: string,
  minLength = DEFAULT_MIN_PASSWORD_LENGTH,
): void {
  const resolved = resolveMinPasswordLength(minLength);
  if (typeof password !== "string" || password.length < resolved || password.length > MAX_PASSWORD_LENGTH) {
    throw new Error(`Password must be between ${resolved} and ${MAX_PASSWORD_LENGTH} characters.`);
  }
}

async function derivePbkdf2Sha256(
  password: string,
  salt: Uint8Array,
  iterations: number,
): Promise<Uint8Array> {
  const keyMaterial = await crypto.subtle.importKey(
    "raw",
    encoder.encode(password),
    { name: "PBKDF2" },
    false,
    ["deriveBits"],
  );
  const bits = await crypto.subtle.deriveBits(
    {
      name: "PBKDF2",
      salt,
      iterations,
      hash: "SHA-256",
    },
    keyMaterial,
    256,
  );
  return new Uint8Array(bits);
}

export async function hashPassword(
  password: string,
  minLength = DEFAULT_MIN_PASSWORD_LENGTH,
): Promise<string> {
  validatePasswordStrength(password, minLength);
  const salt = new Uint8Array(16);
  crypto.getRandomValues(salt);
  const digest = await derivePbkdf2Sha256(password, salt, WEBCRYPTO_PBKDF2_ITERATIONS);
  return `pbkdf2_sha256$${WEBCRYPTO_PBKDF2_ITERATIONS}$${base64UrlEncodePadded(salt)}$${base64UrlEncodePadded(digest)}`;
}

export async function verifyPassword(
  password: string,
  storedHash: string | null | undefined,
): Promise<boolean> {
  if (!storedHash || !password) return false;
  const parts = storedHash.split("$");
  if (parts.length !== 4 || parts[0] !== "pbkdf2_sha256") return false;
  let iterations: number;
  let salt: Uint8Array;
  let expected: Uint8Array;
  try {
    if (!/^\d+$/.test(parts[1])) return false;
    iterations = Number(parts[1]);
    if (iterations < 1 || iterations > 1_000_000) return false;
    salt = base64UrlDecode(parts[2]);
    expected = base64UrlDecode(parts[3]);
  } catch {
    return false;
  }
  const actual = await derivePbkdf2Sha256(password, salt, iterations);
  return timingSafeEqual(actual, expected);
}

export async function hashToken(rawToken: string): Promise<string> {
  return sha256Hex(rawToken);
}

export async function generateBearerToken(kind: TokenKind): Promise<[string, string, string]> {
  const prefixTag = kind === "mcp" ? "memit_mcp_" : "memit_sess_";
  const rawToken = `${prefixTag}${randomTokenUrlsafe(32)}`;
  return [rawToken, rawToken.slice(0, 16), await hashToken(rawToken)];
}

export function utcNowIso(): string {
  return new Date().toISOString().replace(/\.\d{3}Z$/, "Z");
}

export function utcFutureIso(hours: number): string {
  const dt = new Date(Date.now() + hours * 3600 * 1000);
  return dt.toISOString().replace(/\.\d{3}Z$/, "Z");
}

export function utcFutureMinutesIso(minutes: number): string {
  const dt = new Date(Date.now() + minutes * 60 * 1000);
  return dt.toISOString().replace(/\.\d{3}Z$/, "Z");
}

export function isAdminPrincipal(principal: Principal): boolean {
  return principal.authenticated && principal.roles.has("admin") && isEmailVerifiedPrincipal(principal);
}

export function isEmailVerifiedPrincipal(principal: Principal): boolean {
  return principal.claims.email_verified !== false;
}

export function unverifiedEmailMessage(principal: Principal, action: string): string {
  const rawEmail = principal.claims.email;
  const target = typeof rawEmail === "string" && rawEmail ? ` (${rawEmail})` : "";
  return (
    `Email verification is required before ${action}. ` +
    `Please verify your email address${target} by opening the verification link sent to your inbox ` +
    "(or request a new verification email via /api/v1/auth/register)."
  );
}

export function principalFromUser(
  user: UserRecord,
  provider: string,
  extraClaims: Record<string, unknown> = {},
): Principal {
  return {
    actor_id: user.user_id,
    authenticated: true,
    roles: user.roles,
    provider,
    claims: {
      ...extraClaims,
      email: user.email,
      display_name: user.display_name,
      is_admin: user.roles.has("admin"),
      email_verified: user.email_verified,
    },
  };
}

function shouldTouchLastUsed(lastUsedAt: string | null, nowMs: number): boolean {
  if (!lastUsedAt) return true;
  const prevMs = Date.parse(lastUsedAt);
  if (Number.isNaN(prevMs)) return true;
  return (nowMs - prevMs) / 1000 >= TOKEN_LAST_USED_THROTTLE_SECONDS;
}

export class LocalTokenIdentityAdapter implements IdentityAdapter {
  private readonly userStore: UserStore;

  constructor(userStore: UserStore) {
    this.userStore = userStore;
  }

  async authenticate(context: RequestAuthContext): Promise<Principal | null> {
    const token = parseBearerToken(context.authorization_header);
    if (!token) return null;
    if (
      token.split(".").length === 3 &&
      !token.startsWith("memit_mcp_") &&
      !token.startsWith("memit_sess_")
    ) {
      return null;
    }

    const resolved = await this.userStore.getTokenAndUserByHash(await hashToken(token));
    if (!resolved) return null;
    const [tokRec, userRec] = resolved;
    if (tokRec.revoked_at !== null || userRec.status !== "active") return null;

    const nowMs = Date.now();
    const nowIso = new Date(nowMs).toISOString().replace(/\.\d{3}Z$/, "Z");
    if (tokRec.expires_at !== null && tokRec.expires_at <= nowIso) {
      return null;
    }

    if (shouldTouchLastUsed(tokRec.last_used_at, nowMs)) {
      try {
        await this.userStore.touchTokenLastUsed(tokRec.token_id, nowIso);
      } catch (err) {
        console.warn("Failed to update token last_used_at:", err);
      }
    }

    const provider = tokRec.token_kind === "mcp" ? "local-token" : "local-session";
    return principalFromUser(userRec, provider, {
      token_id: tokRec.token_id,
      token_kind: tokRec.token_kind,
    });
  }
}

export class OidcEmailBindingIdentityAdapter implements IdentityAdapter {
  private readonly oidcAdapter: IdentityAdapter;
  private readonly userStore: UserStore;
  private readonly bootstrapAdmins: ReadonlySet<string>;
  private readonly onAdminProvisioned: ((nowIso: string) => Promise<void>) | null;
  private readonly allowSelfRegistration: boolean;

  constructor(opts: {
    oidcAdapter: IdentityAdapter;
    userStore: UserStore;
    bootstrapAdminEmails?: Iterable<string>;
    onAdminProvisioned?: ((nowIso: string) => Promise<void>) | null;
    allowSelfRegistration?: boolean;
  }) {
    this.oidcAdapter = opts.oidcAdapter;
    this.userStore = opts.userStore;
    this.bootstrapAdmins = new Set(
      Array.from(opts.bootstrapAdminEmails ?? [])
        .map((e) => e.trim().toLowerCase())
        .filter(Boolean),
    );
    this.onAdminProvisioned = opts.onAdminProvisioned ?? null;
    this.allowSelfRegistration = opts.allowSelfRegistration ?? true;
  }

  async authenticate(context: RequestAuthContext): Promise<Principal | null> {
    const inner = await this.oidcAdapter.authenticate(context);
    if (!inner || !inner.authenticated) return null;

    if (inner.claims.email_verified !== true) {
      console.warn(
        `Rejecting OIDC login without verified email (email_verified=${String(inner.claims.email_verified)}) for '${inner.actor_id}'`,
      );
      return null;
    }

    const rawEmail =
      inner.claims.email ?? (inner.actor_id && inner.actor_id.includes("@") ? inner.actor_id : null);
    if (typeof rawEmail !== "string") return null;

    let email: string;
    try {
      email = normalizeEmail(rawEmail);
    } catch {
      return null;
    }

    let user = await this.userStore.getUserByEmail(email);
    if (!user) {
      if (!this.allowSelfRegistration) {
        console.warn(
          `Rejecting OIDC auto-provision for '${email}': self-service registration is disabled.`,
        );
        return null;
      }
      const nowIso = utcNowIso();
      const displayName = String(inner.claims.name ?? email.split("@")[0]).trim() || email;
      const roles = this.bootstrapAdmins.has(email)
        ? new Set(["admin", "user"])
        : new Set(["user"]);
      const candidate: UserRecord = {
        user_id: `user-${randomHex(8)}`,
        email,
        display_name: displayName,
        password_hash: null,
        roles,
        status: "active",
        email_verified: true,
        created_at: nowIso,
        updated_at: nowIso,
      };
      try {
        user = await this.userStore.createUser(candidate);
      } catch (err) {
        if (err instanceof DuplicateEmailError) {
          user = await this.userStore.getUserByEmail(email);
          if (!user) return null;
        } else {
          throw err;
        }
      }
    }

    if (user.status !== "active") return null;

    // Mitigate OIDC pre-hijacking: if an attacker pre-registered an unverified local password account
    // for this email, clear the untrusted password hash and revoke prior tokens before binding OIDC.
    if (!user.email_verified) {
      const nowIso = utcNowIso();
      await this.userStore.revokeTokensForUser(user.user_id, null, nowIso);
      const updated = await this.userStore.updateUser(
        user.user_id,
        user.display_name,
        user.roles,
        user.status,
        null,
        nowIso,
      );
      await this.userStore.markEmailVerified(user.user_id);
      user = updated ? { ...updated, email_verified: true } : { ...user, password_hash: null, email_verified: true };
    }

    if (user.roles.has("admin") && this.onAdminProvisioned) {
      await this.onAdminProvisioned(utcNowIso());
    }

    return principalFromUser(user, `oidc-bound:${inner.provider}`, { ...inner.claims });
  }
}
