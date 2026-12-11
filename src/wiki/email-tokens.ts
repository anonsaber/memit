/**
 * Stateless signed email tokens for password reset and email verification.
 *
 * Wire-compatible HS256 JWTs signed via WebCrypto HMAC-SHA256.
 */

export type EmailTokenPurpose = "password-reset" | "email-verification";

export const TOKEN_PURPOSE_RESET: EmailTokenPurpose = "password-reset";
export const TOKEN_PURPOSE_VERIFY: EmailTokenPurpose = "email-verification";
export const RESET_TOKEN_TTL_HOURS = 1;
export const VERIFY_TOKEN_TTL_HOURS = 24;

const encoder = new TextEncoder();
const decoder = new TextDecoder();

function bytesToHex(bytes: Uint8Array): string {
  let out = "";
  for (let i = 0; i < bytes.length; i++) {
    out += bytes[i].toString(16).padStart(2, "0");
  }
  return out;
}

export async function sha256Hex(input: string | Uint8Array): Promise<string> {
  const data = typeof input === "string" ? encoder.encode(input) : input;
  const buf = await crypto.subtle.digest("SHA-256", data);
  return bytesToHex(new Uint8Array(buf));
}

export function base64UrlEncode(bytes: Uint8Array): string {
  let binary = "";
  for (let i = 0; i < bytes.length; i++) {
    binary += String.fromCharCode(bytes[i]);
  }
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/g, "");
}

export function base64UrlEncodePadded(bytes: Uint8Array): string {
  let binary = "";
  for (let i = 0; i < bytes.length; i++) {
    binary += String.fromCharCode(bytes[i]);
  }
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_");
}

export function base64UrlDecode(segment: string): Uint8Array {
  if (!segment || !/^[A-Za-z0-9_-]+=*$/.test(segment)) {
    throw new Error("invalid base64url segment");
  }
  const stripped = segment.replace(/=+$/g, "");
  const padded = stripped + "=".repeat((4 - (stripped.length % 4)) % 4);
  const std = padded.replace(/-/g, "+").replace(/_/g, "/");
  const binary = atob(std);
  const out = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) {
    out[i] = binary.charCodeAt(i);
  }
  return out;
}

export function timingSafeEqual(a: Uint8Array, b: Uint8Array): boolean {
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) {
    diff |= a[i] ^ b[i];
  }
  return diff === 0;
}

async function hmacSha256(secret: string, message: string): Promise<Uint8Array> {
  const key = await crypto.subtle.importKey(
    "raw",
    encoder.encode(secret),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign"],
  );
  const sig = await crypto.subtle.sign("HMAC", key, encoder.encode(message));
  return new Uint8Array(sig);
}

export async function passwordHashMarker(passwordHash: string | null | undefined): Promise<string> {
  return sha256Hex(passwordHash ?? "");
}

export async function issueEmailToken(
  secret: string,
  email: string,
  purpose: EmailTokenPurpose,
  passwordHash: string | null = null,
  ttlHours: number | null = null,
): Promise<string> {
  if (!secret) {
    throw new Error("An email token secret is required to issue email tokens.");
  }
  if (!email || !email.includes("@")) {
    throw new Error("A valid recipient email is required to issue email tokens.");
  }
  const effectiveTtl =
    ttlHours ?? (purpose === TOKEN_PURPOSE_RESET ? RESET_TOKEN_TTL_HOURS : VERIFY_TOKEN_TTL_HOURS);
  const nowSec = Math.floor(Date.now() / 1000);
  const payload = {
    email,
    exp: nowSec + effectiveTtl * 3600,
    iat: nowSec,
    purpose,
    pwd: await passwordHashMarker(passwordHash),
  };
  const header = { alg: "HS256", typ: "JWT" };
  const signingInput = `${base64UrlEncode(encoder.encode(JSON.stringify(header)))}.${base64UrlEncode(
    encoder.encode(JSON.stringify(payload)),
  )}`;
  const sig = await hmacSha256(secret, signingInput);
  return `${signingInput}.${base64UrlEncode(sig)}`;
}

export async function verifyEmailToken(
  secret: string,
  token: string,
  expectedPurpose: EmailTokenPurpose,
): Promise<Record<string, unknown>> {
  if (!secret) {
    throw new Error("An email token secret is required to verify email tokens.");
  }
  if (!token) {
    throw new Error("This link is invalid.");
  }
  const parts = token.split(".");
  if (parts.length !== 3) {
    throw new Error("This link is invalid.");
  }
  const signingInput = `${parts[0]}.${parts[1]}`;
  const expectedSig = await hmacSha256(secret, signingInput);

  let actualSig: Uint8Array;
  let header: unknown;
  let payload: unknown;
  try {
    actualSig = base64UrlDecode(parts[2]);
    header = JSON.parse(decoder.decode(base64UrlDecode(parts[0])));
    payload = JSON.parse(decoder.decode(base64UrlDecode(parts[1])));
  } catch {
    throw new Error("This link is invalid.");
  }

  if (
    typeof header !== "object" ||
    header === null ||
    (header as Record<string, unknown>).alg !== "HS256"
  ) {
    throw new Error("This link is invalid.");
  }
  if (!timingSafeEqual(actualSig, expectedSig)) {
    throw new Error("This link is invalid.");
  }
  if (typeof payload !== "object" || payload === null) {
    throw new Error("This link is invalid.");
  }
  const p = payload as Record<string, unknown>;
  if (!("exp" in p) || !("email" in p) || !("purpose" in p)) {
    throw new Error("This link is invalid.");
  }
  if (typeof p.exp !== "number" || !Number.isFinite(p.exp)) {
    throw new Error("This link is invalid.");
  }
  if (Date.now() / 1000 >= p.exp) {
    throw new Error("This link has expired. Request a new one.");
  }
  if (p.purpose !== expectedPurpose) {
    throw new Error("This link is invalid.");
  }
  if (typeof p.email !== "string" || !p.email.includes("@")) {
    throw new Error("This link is invalid.");
  }
  return { ...p };
}
