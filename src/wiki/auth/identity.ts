/**
 * Decoupled identity adapters (Static, Local, Async OIDC JWKS via jose) and trusted source IP extraction.
 *
 * # [PLANS]: 3. Implement decoupled identity and authorization, including public-read defaults, explicit restrictions, page/user/IP conditions and separate operations.
 * # [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.
 */

import { decodeProtectedHeader, importJWK, jwtVerify, type JWK } from "jose";
import { normalizeIp } from "./ip";

export interface Principal {
  readonly actor_id: string | null;
  readonly authenticated: boolean;
  readonly roles: ReadonlySet<string>;
  readonly provider: string;
  readonly claims: Readonly<Record<string, unknown>>;
}

export const ANONYMOUS_PRINCIPAL: Principal = {
  actor_id: null,
  authenticated: false,
  roles: new Set<string>(),
  provider: "anonymous",
  claims: {},
};


export interface SecurityState {
  readonly principal: Principal;
  readonly sourceIp: string | null;
}

export class AuthenticationError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "AuthenticationError";
  }
}

export interface RequestAuthContext {
  readonly authorization_header: string | null;
  readonly source_ip: string | null;
  readonly headers: Readonly<Record<string, string>>;
}

export interface IdentityAdapter {
  authenticate(context: RequestAuthContext): Principal | null | Promise<Principal | null>;
}

export interface HttpJsonGetter {
  getJson(url: string, timeoutSeconds: number): Promise<Record<string, unknown>>;
}

export class FetchJsonGetter implements HttpJsonGetter {
  async getJson(url: string, timeoutSeconds: number): Promise<Record<string, unknown>> {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), Math.max(1000, timeoutSeconds * 1000));
    try {
      const resp = await fetch(url, { method: "GET", signal: controller.signal });
      if (!resp.ok) {
        throw new Error(`OIDC metadata/JWKS GET ${url} failed with HTTP ${resp.status}`);
      }
      return (await resp.json()) as Record<string, unknown>;
    } finally {
      clearTimeout(timer);
    }
  }
}

export function parseBearerToken(authorizationHeader: string | null | undefined): string | null {
  if (!authorizationHeader) return null;
  const trimmed = authorizationHeader.trim();
  const spaceIdx = trimmed.search(/\s+/);
  if (spaceIdx === -1) return null;
  const scheme = trimmed.slice(0, spaceIdx).toLowerCase();
  if (scheme !== "bearer") return null;
  const token = trimmed.slice(spaceIdx).trim();
  return token.length > 0 ? token : null;
}

export function extractTrustedClientIp(
  headers: Readonly<Record<string, string>>,
  trustedIpHeaders: readonly string[],
  fallbackPeerIp: string | null,
): string | null {
  const lowered: Record<string, string> = {};
  for (const [k, v] of Object.entries(headers)) {
    lowered[k.toLowerCase()] = v;
  }
  for (const headerName of trustedIpHeaders) {
    const rawVal = lowered[headerName.toLowerCase()];
    if (rawVal) {
      const firstHop = rawVal.split(",", 1)[0].trim();
      const normalized = normalizeIp(firstHop);
      if (normalized !== null) return normalized;
    }
  }
  return normalizeIp(fallbackPeerIp);
}

function extractRolesFromClaims(
  decoded: Record<string, unknown>,
  rolesClaim: string,
): Set<string> {
  let rawRoles = decoded[rolesClaim];
  if (rawRoles === undefined && rolesClaim !== "groups") {
    rawRoles = decoded.groups;
  }
  if (Array.isArray(rawRoles)) {
    return new Set(rawRoles.map((r) => String(r).trim()).filter((r) => r.length > 0));
  }
  if (typeof rawRoles === "string" && rawRoles.trim()) {
    return new Set([rawRoles.trim()]);
  }
  return new Set<string>();
}

export class StaticTokenIdentityAdapter implements IdentityAdapter {
  private readonly tokens: Map<string, Principal>;

  constructor(tokens: Record<string, Principal> | Map<string, Principal>) {
    this.tokens = tokens instanceof Map ? new Map(tokens) : new Map(Object.entries(tokens));
  }

  authenticate(context: RequestAuthContext): Principal | null {
    const token = parseBearerToken(context.authorization_header);
    if (!token) return null;
    return this.tokens.get(token) ?? null;
  }
}

export class OidcJwksIdentityAdapter implements IdentityAdapter {
  private readonly issuer: string;
  private readonly audience: string;
  private jwksUrl: string | null;
  private readonly getter: HttpJsonGetter;
  private readonly algorithms: readonly string[];
  private readonly actorClaim: string;
  private readonly rolesClaim: string;
  private readonly providerName: string;
  private readonly cacheTtlMs: number;
  private readonly timeoutSeconds: number;

  private keysByKid = new Map<string, CryptoKey | Uint8Array>();
  private allKeys: (CryptoKey | Uint8Array)[] = [];
  private cacheExpiresAt = 0;
  private unknownKidCooldownUntil = 0;
  private readonly unknownKidCooldownMs = 30_000;

  constructor(opts: {
    issuer: string;
    audience: string;
    jwksUrl?: string | null;
    getter?: HttpJsonGetter;
    algorithms?: readonly string[];
    actorClaim?: string;
    rolesClaim?: string;
    providerName?: string;
    cacheTtlSeconds?: number;
    timeoutSeconds?: number;
  }) {
    this.issuer = opts.issuer.replace(/\/+$/, "");
    this.audience = opts.audience;
    this.jwksUrl = opts.jwksUrl?.trim() || null;
    this.getter = opts.getter ?? new FetchJsonGetter();
    this.algorithms = opts.algorithms ?? ["RS256", "ES256", "PS256"];
    this.actorClaim = opts.actorClaim ?? "sub";
    this.rolesClaim = opts.rolesClaim ?? "groups";
    this.providerName = opts.providerName ?? "oidc";
    this.cacheTtlMs = (opts.cacheTtlSeconds ?? 300) * 1000;
    this.timeoutSeconds = opts.timeoutSeconds ?? 10;
  }

  private async resolveJwksUrl(): Promise<string> {
    if (this.jwksUrl) return this.jwksUrl;
    const discoveryUrl = `${this.issuer}/.well-known/openid-configuration`;
    const metadata = await this.getter.getJson(discoveryUrl, this.timeoutSeconds);
    const uri = String(metadata.jwks_uri ?? "").trim();
    if (!uri) {
      throw new Error(`OIDC discovery document at ${discoveryUrl} missing jwks_uri`);
    }
    this.jwksUrl = uri;
    return uri;
  }

  private async refreshJwks(): Promise<void> {
    const url = await this.resolveJwksUrl();
    const doc = await this.getter.getJson(url, this.timeoutSeconds);
    const rawKeys = doc.keys;
    if (!Array.isArray(rawKeys) || rawKeys.length === 0) {
      throw new Error(`JWKS endpoint ${url} returned no keys`);
    }
    const keysByKid = new Map<string, CryptoKey | Uint8Array>();
    const allKeys: (CryptoKey | Uint8Array)[] = [];
    for (const jwk of rawKeys) {
      if (typeof jwk !== "object" || jwk === null) continue;
      try {
        const alg = typeof (jwk as JWK).alg === "string" ? (jwk as JWK).alg : undefined;
        const keyObj = await importJWK(jwk as JWK, alg);
        allKeys.push(keyObj);
        const kid = (jwk as JWK).kid;
        if (typeof kid === "string" && kid) {
          keysByKid.set(kid, keyObj);
        }
      } catch {
        // Skip unsupported JWK entries
      }
    }
    this.keysByKid = keysByKid;
    this.allKeys = allKeys;
    this.cacheExpiresAt = Date.now() + this.cacheTtlMs;
  }

  private async getCandidateKeys(kid: string | null): Promise<(CryptoKey | Uint8Array)[]> {
    const now = Date.now();
    if (now >= this.cacheExpiresAt || this.allKeys.length === 0) {
      await this.refreshJwks();
    }
    if (kid) {
      const hit = this.keysByKid.get(kid);
      if (hit) return [hit];
      if (now >= this.unknownKidCooldownUntil) {
        await this.refreshJwks();
        const refreshedHit = this.keysByKid.get(kid);
        if (refreshedHit) return [refreshedHit];
        this.unknownKidCooldownUntil = Date.now() + this.unknownKidCooldownMs;
      }
      return [];
    }
    return [...this.allKeys];
  }

  async authenticate(context: RequestAuthContext): Promise<Principal | null> {
    const token = parseBearerToken(context.authorization_header);
    if (!token) return null;

    let kid: string | null = null;
    try {
      const header = decodeProtectedHeader(token);
      if (typeof header.kid === "string" && header.kid) {
        kid = header.kid;
      }
    } catch {
      return null;
    }

    let candidates: (CryptoKey | Uint8Array)[];
    try {
      candidates = await this.getCandidateKeys(kid);
    } catch {
      return null;
    }

    for (const keyObj of candidates) {
      try {
        const { payload } = await jwtVerify(token, keyObj, {
          issuer: this.issuer,
          audience: this.audience,
          algorithms: [...this.algorithms],
          requiredClaims: ["exp", "iss", "aud", this.actorClaim],
        });
        const decoded = payload as Record<string, unknown>;
        const rawActor = decoded[this.actorClaim];
        if (typeof rawActor !== "string" || !rawActor.trim()) {
          return null;
        }
        return {
          actor_id: rawActor.trim(),
          authenticated: true,
          roles: extractRolesFromClaims(decoded, this.rolesClaim),
          provider: this.providerName,
          claims: { ...decoded },
        };
      } catch {
        continue;
      }
    }
    return null;
  }
}

export class ChainIdentityAdapter implements IdentityAdapter {
  private readonly adapters: readonly IdentityAdapter[];

  constructor(adapters: readonly IdentityAdapter[]) {
    this.adapters = [...adapters];
  }

  async authenticate(context: RequestAuthContext): Promise<Principal> {
    for (const adapter of this.adapters) {
      const principal = await adapter.authenticate(context);
      if (principal !== null) {
        return principal;
      }
    }
    return ANONYMOUS_PRINCIPAL;
  }
}
