/**
 * Password breach checking: HIBP Pwned Passwords (primary) + bundled list (fallback).
 */

import { COMMON_PASSWORDS } from "./common-passwords";

export const HIBP_RANGE_URL = "https://api.pwnedpasswords.com/range/{prefix}";
export const HIBP_TIMEOUT_SECONDS = 5.0;

const encoder = new TextEncoder();

export interface TextGetter {
  getText(url: string, timeoutSeconds: number): Promise<[number, string]>;
}

export class FetchTextGetter implements TextGetter {
  async getText(url: string, timeoutSeconds: number): Promise<[number, string]> {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), Math.max(100, timeoutSeconds * 1000));
    try {
      const resp = await fetch(url, {
        method: "GET",
        signal: controller.signal,
      });
      return [resp.status, await resp.text()];
    } finally {
      clearTimeout(timer);
    }
  }
}

export function isCommonPassword(password: string): boolean {
  return COMMON_PASSWORDS.has(password);
}

export async function sha1PrefixSuffix(password: string): Promise<[string, string]> {
  const buf = await crypto.subtle.digest("SHA-1", encoder.encode(password));
  const bytes = new Uint8Array(buf);
  let hex = "";
  for (let i = 0; i < bytes.length; i++) {
    hex += bytes[i].toString(16).padStart(2, "0");
  }
  const upper = hex.toUpperCase();
  return [upper.slice(0, 5), upper.slice(5)];
}

export async function checkHibpBreached(
  password: string,
  getter: TextGetter,
  timeoutSeconds = HIBP_TIMEOUT_SECONDS,
): Promise<boolean> {
  const [prefix, suffix] = await sha1PrefixSuffix(password);
  const url = HIBP_RANGE_URL.replace("{prefix}", prefix);
  const [status, body] = await getter.getText(url, timeoutSeconds);
  if (status !== 200) {
    throw new Error(`HIBP range query failed with HTTP ${status}`);
  }
  for (const line of body.split(/\r?\n/)) {
    const parts = line.split(":");
    if (parts.length === 2 && parts[0].trim().toUpperCase() === suffix) {
      return true;
    }
  }
  return false;
}

export class PasswordBreachChecker {
  private readonly getter: TextGetter;
  private readonly timeoutSeconds: number;

  constructor(getter: TextGetter = new FetchTextGetter(), timeoutSeconds = HIBP_TIMEOUT_SECONDS) {
    this.getter = getter;
    this.timeoutSeconds = timeoutSeconds;
  }

  async isBreached(password: string): Promise<boolean> {
    try {
      return await checkHibpBreached(password, this.getter, this.timeoutSeconds);
    } catch (err) {
      console.warn(
        `HIBP Pwned Passwords check failed (${String(err)}); using bundled common-password list`,
      );
      return isCommonPassword(password);
    }
  }
}

export async function checkPasswordNotBreached(
  password: string,
  breachChecker: PasswordBreachChecker | null | undefined,
): Promise<void> {
  if (!breachChecker) return;
  if (await breachChecker.isBreached(password)) {
    throw new Error("This password has appeared in a data breach. Choose a different password.");
  }
}
