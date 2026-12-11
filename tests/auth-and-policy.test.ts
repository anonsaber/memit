import { describe, expect, it } from "vitest";
import { exportJWK, generateKeyPair, SignJWT } from "jose";
import {
  ANONYMOUS_PRINCIPAL,
  OidcJwksIdentityAdapter,
  StaticTokenIdentityAdapter,
  extractTrustedClientIp,
  type HttpJsonGetter,
} from "../src/wiki/auth/identity.js";
import { ipInCidr, normalizeIp, parseCidrNetwork, parseIp } from "../src/wiki/auth/ip.js";
import {
  Action,
  evaluateAccess,
  type AccessRule,
  type PageAccessContext,
} from "../src/wiki/auth/policy.js";
import {
  hashPassword,
  verifyPassword,
  validatePasswordStrength,
  normalizeEmail,
} from "../src/wiki/auth/users.js";
import {
  TOKEN_PURPOSE_RESET,
  TOKEN_PURPOSE_VERIFY,
  issueEmailToken,
  verifyEmailToken,
} from "../src/wiki/email-tokens.js";
import { COMMON_PASSWORDS } from "../src/wiki/common-passwords.js";

describe("IP & CIDR matching + trusted proxy extraction", () => {
  it("matches IPv4 and IPv6 addresses against CIDRs", () => {
    expect(normalizeIp("192.168.1.10")).toBe("192.168.1.10");
    expect(ipInCidr(parseIp("10.20.30.40")!, parseCidrNetwork("10.20.0.0/16"))).toBe(true);
    expect(ipInCidr(parseIp("10.21.30.40")!, parseCidrNetwork("10.20.0.0/16"))).toBe(false);
    expect(ipInCidr(parseIp("2001:db8::1")!, parseCidrNetwork("2001:db8::/32"))).toBe(true);
    expect(ipInCidr(parseIp("2001:db9::1")!, parseCidrNetwork("2001:db8::/32"))).toBe(false);
  });

  it("extracts trusted client IP preferring CF-Connecting-IP", () => {
    const ip = extractTrustedClientIp(
      { "cf-connecting-ip": "203.0.113.5", "x-forwarded-for": "198.51.100.1" },
      ["cf-connecting-ip", "x-forwarded-for"],
      "127.0.0.1",
    );
    expect(ip).toBe("203.0.113.5");
  });
});

describe("PBKDF2 password hashing & common passwords & HS256 email tokens", () => {
  it("hashes and verifies passwords in Python-compatible wire format", async () => {
    const encoded = await hashPassword("SuperSecure!Passphrase2026");
    expect(encoded.startsWith("pbkdf2_sha256$")).toBe(true);
    expect(encoded.split("$")).toHaveLength(4);
    expect(await verifyPassword("SuperSecure!Passphrase2026", encoded)).toBe(true);
    expect(await verifyPassword("WrongPassword123!", encoded)).toBe(false);
  });

  it("loads 10,000+ common passwords and rejects weak passwords", () => {
    expect(COMMON_PASSWORDS.size).toBeGreaterThanOrEqual(10_000);
    expect(COMMON_PASSWORDS.has("123456")).toBe(true);
    expect(() => validatePasswordStrength("short", 12)).toThrow();
    expect(() => validatePasswordStrength("StrongUniquePass2026!", 12)).not.toThrow();
    expect(normalizeEmail("  Alice@Example.COM ")).toBe("alice@example.com");
  });

  it("signs and verifies HS256 email verification & password reset tokens", async () => {
    const secret = "unit-test-secret-key-32-chars-minimum";
    const token = await issueEmailToken(
      secret,
      "alice@example.com",
      TOKEN_PURPOSE_VERIFY,
      "pw-hash-1",
      24,
    );
    const verified = await verifyEmailToken(secret, token, TOKEN_PURPOSE_VERIFY);
    expect(verified.email).toBe("alice@example.com");
    expect(verified.purpose).toBe(TOKEN_PURPOSE_VERIFY);

    await expect(verifyEmailToken(secret, token, TOKEN_PURPOSE_RESET)).rejects.toThrow();
    await expect(verifyEmailToken("wrong-secret", token, TOKEN_PURPOSE_VERIFY)).rejects.toThrow();
  });
});

describe("Policy Engine (8 independent actions, public-read default, deny precedence)", () => {
  const publicPage: PageAccessContext = {
    page_id: "page-open",
    policy_ref: "policy-public-default",
    categories: new Set(["ops"]),
    tags: new Set(["jenkins"]),
    read_restricted: false,
  };

  const privatePage: PageAccessContext = {
    page_id: "page-secret",
    policy_ref: "policy-restricted",
    categories: new Set(["security"]),
    tags: new Set(["secrets"]),
    read_restricted: true,
  };

  it("allows anonymous read on unrestricted pages but denies write/restricted read", () => {
    expect(evaluateAccess([], ANONYMOUS_PRINCIPAL, Action.READ, publicPage, "1.2.3.4").allowed).toBe(true);
    expect(evaluateAccess([], ANONYMOUS_PRINCIPAL, Action.WRITE, publicPage, "1.2.3.4").allowed).toBe(false);
    expect(evaluateAccess([], ANONYMOUS_PRINCIPAL, Action.READ, privatePage, "1.2.3.4").allowed).toBe(false);
  });

  it("enforces combined page + actor + CIDR conditions and deny-over-allow", () => {
    const principal = {
      actor_id: "user-1",
      authenticated: true,
      roles: new Set(["editor"]),
      provider: "local",
      claims: {},
    };
    const allowRule: AccessRule = {
      rule_id: "allow-corp-lock",
      effect: "allow",
      actions: new Set([Action.LOCK]),
      page_ids: new Set(["page-open"]),
      categories: new Set(),
      tags: new Set(),
      actor_ids: new Set(["user-1"]),
      roles: new Set(),
      cidrs: ["10.0.0.0/8"],
      require_authenticated: true,
    };
    const denyRule: AccessRule = {
      rule_id: "deny-bad-ip",
      effect: "deny",
      actions: new Set([Action.LOCK]),
      page_ids: new Set(),
      categories: new Set(),
      tags: new Set(),
      actor_ids: new Set(),
      roles: new Set(),
      cidrs: ["10.0.0.99/32"],
      require_authenticated: false,
    };

    expect(evaluateAccess([allowRule], principal, Action.LOCK, publicPage, "10.1.2.3").allowed).toBe(true);
    expect(evaluateAccess([allowRule], principal, Action.UNLOCK, publicPage, "10.1.2.3").allowed).toBe(false);
    expect(evaluateAccess([allowRule], principal, Action.LOCK, publicPage, "192.168.1.1").allowed).toBe(false);
    expect(evaluateAccess([allowRule, denyRule], principal, Action.LOCK, publicPage, "10.0.0.99").allowed).toBe(false);
  });
});

describe("Identity Adapters (Static & OIDC JWKS via jose)", () => {
  it("authenticates static bearer tokens", async () => {
    const adapter = new StaticTokenIdentityAdapter({
      "tok-1": {
        actor_id: "u1",
        authenticated: true,
        roles: new Set(["admin"]),
        provider: "static",
        claims: {},
      },
    });
    const p = await adapter.authenticate({
      authorization_header: "Bearer tok-1",
      source_ip: "127.0.0.1",
      headers: {},
    });
    expect(p?.actor_id).toBe("u1");
    expect(p?.roles.has("admin")).toBe(true);
  });

  it("verifies RS256 OIDC JWT against JWKS endpoint", async () => {
    const { publicKey, privateKey } = await generateKeyPair("RS256");
    const jwk = await exportJWK(publicKey);
    jwk.kid = "test-kid-1";
    jwk.alg = "RS256";
    jwk.use = "sig";

    const getter: HttpJsonGetter = {
      async getJson() {
        return { keys: [jwk] };
      },
    };

    const jwt = await new SignJWT({ email: "oidc@memit.test", groups: ["editor"] })
      .setProtectedHeader({ alg: "RS256", kid: "test-kid-1" })
      .setIssuer("https://idp.example.test")
      .setAudience("memit-api")
      .setSubject("oidc-sub-99")
      .setIssuedAt()
      .setExpirationTime("5m")
      .sign(privateKey);

    const adapter = new OidcJwksIdentityAdapter({
      issuer: "https://idp.example.test",
      audience: "memit-api",
      jwksUrl: "https://idp.example.test/jwks.json",
      getter,
    });

    const p = await adapter.authenticate({
      authorization_header: `Bearer ${jwt}`,
      source_ip: "10.0.0.1",
      headers: {},
    });
    expect(p).not.toBeNull();
    expect(p?.actor_id).toBe("oidc-sub-99");
    expect(p?.roles.has("editor")).toBe(true);
  });
});
