/**
 * Pure TypeScript IPv4/IPv6 normalization and CIDR matching (zero dependencies).
 * Matches Python ipaddress semantics for access_rules CIDR evaluation.
 */

function parseIpv4(ip: string): bigint | null {
  const parts = ip.split(".");
  if (parts.length !== 4) return null;
  let acc = 0n;
  for (const part of parts) {
    if (!/^\d{1,3}$/.test(part)) return null;
    if (part.length > 1 && part.startsWith("0")) return null;
    const n = Number(part);
    if (n < 0 || n > 255) return null;
    acc = (acc << 8n) | BigInt(n);
  }
  return acc;
}

function formatIpv4(val: bigint): string {
  return [
    Number((val >> 24n) & 0xffn),
    Number((val >> 16n) & 0xffn),
    Number((val >> 8n) & 0xffn),
    Number(val & 0xffn),
  ].join(".");
}

function parseIpv6(ip: string): bigint | null {
  let candidate = ip.toLowerCase();
  // Handle IPv4-mapped suffix like ::ffff:192.0.2.1
  if (candidate.includes(".")) {
    const lastColon = candidate.lastIndexOf(":");
    if (lastColon === -1) return null;
    const v4 = parseIpv4(candidate.slice(lastColon + 1));
    if (v4 === null) return null;
    const hi = Number((v4 >> 16n) & 0xffffn).toString(16);
    const lo = Number(v4 & 0xffffn).toString(16);
    candidate = `${candidate.slice(0, lastColon + 1)}${hi}:${lo}`;
  }

  const dblIdx = candidate.indexOf("::");
  if (dblIdx !== -1 && candidate.indexOf("::", dblIdx + 1) !== -1) {
    return null;
  }

  let groups: string[];
  if (dblIdx !== -1) {
    const left = candidate.slice(0, dblIdx);
    const right = candidate.slice(dblIdx + 2);
    const leftParts = left ? left.split(":") : [];
    const rightParts = right ? right.split(":") : [];
    const missing = 8 - (leftParts.length + rightParts.length);
    if (missing < 1) return null;
    groups = [...leftParts, ...Array<string>(missing).fill("0"), ...rightParts];
  } else {
    groups = candidate.split(":");
    if (groups.length !== 8) return null;
  }

  let acc = 0n;
  for (const g of groups) {
    if (!/^[0-9a-f]{1,4}$/.test(g)) return null;
    acc = (acc << 16n) | BigInt(parseInt(g, 16));
  }
  return acc;
}

function formatIpv6(val: bigint): string {
  const groups: number[] = [];
  for (let i = 7; i >= 0; i--) {
    groups.push(Number((val >> BigInt(i * 16)) & 0xffffn));
  }
  // RFC 5952 longest run of >=2 zeros
  let bestStart = -1;
  let bestLen = 0;
  let curStart = -1;
  let curLen = 0;
  for (let i = 0; i < 8; i++) {
    if (groups[i] === 0) {
      if (curStart === -1) curStart = i;
      curLen++;
      if (curLen > bestLen) {
        bestStart = curStart;
        bestLen = curLen;
      }
    } else {
      curStart = -1;
      curLen = 0;
    }
  }
  if (bestLen < 2) {
    return groups.map((g) => g.toString(16)).join(":");
  }
  const left = groups.slice(0, bestStart).map((g) => g.toString(16)).join(":");
  const right = groups
    .slice(bestStart + bestLen)
    .map((g) => g.toString(16))
    .join(":");
  return `${left}::${right}`;
}

export interface ParsedIp {
  readonly version: 4 | 6;
  readonly value: bigint;
  readonly canonical: string;
}

export function parseIp(raw: string | null | undefined): ParsedIp | null {
  if (!raw) return null;
  const candidate = raw.trim();
  if (!candidate) return null;
  const v4 = parseIpv4(candidate);
  if (v4 !== null) {
    return { version: 4, value: v4, canonical: formatIpv4(v4) };
  }
  const v6 = parseIpv6(candidate);
  if (v6 !== null) {
    // Unwrap IPv4-mapped IPv6 addresses (::ffff:0:0/96) to canonical IPv4 so IPv4 CIDR rules apply uniformly.
    const V4_MAPPED_PREFIX = 0xffffn << 32n;
    if ((v6 >> 32n) === 0xffffn) {
      const v4Val = v6 & 0xffffffffn;
      return { version: 4, value: v4Val, canonical: formatIpv4(v4Val) };
    }
    void V4_MAPPED_PREFIX;
    return { version: 6, value: v6, canonical: formatIpv6(v6) };
  }
  return null;
}

export function normalizeIp(raw: string | null | undefined): string | null {
  return parseIp(raw)?.canonical ?? null;
}

export interface ParsedCidr {
  readonly version: 4 | 6;
  readonly network: bigint;
  readonly prefix: number;
  readonly mask: bigint;
  readonly canonical: string;
}

const CIDR_CACHE = new Map<string, ParsedCidr>();

export function parseCidrNetwork(rawCidr: string): ParsedCidr {
  const cached = CIDR_CACHE.get(rawCidr);
  if (cached) return cached;

  const candidate = rawCidr.trim();
  let ipStr = candidate;
  let prefixStr: string | null = null;
  const slashIdx = candidate.indexOf("/");
  if (slashIdx !== -1) {
    ipStr = candidate.slice(0, slashIdx);
    prefixStr = candidate.slice(slashIdx + 1);
  }

  const parsed = parseIp(ipStr);
  if (!parsed) {
    throw new Error(`Invalid IP/CIDR: '${rawCidr}'`);
  }
  const bits = parsed.version === 4 ? 32 : 128;
  let prefix = bits;
  if (prefixStr !== null) {
    if (!/^\d{1,3}$/.test(prefixStr)) {
      throw new Error(`Invalid CIDR prefix: '${rawCidr}'`);
    }
    prefix = Number(prefixStr);
    if (prefix < 0 || prefix > bits) {
      throw new Error(`CIDR prefix out of range: '${rawCidr}'`);
    }
  }

  const allOnes = (1n << BigInt(bits)) - 1n;
  const mask = prefix === 0 ? 0n : (allOnes << BigInt(bits - prefix)) & allOnes;
  const network = parsed.value & mask;
  const netStr = parsed.version === 4 ? formatIpv4(network) : formatIpv6(network);
  const result: ParsedCidr = {
    version: parsed.version,
    network,
    prefix,
    mask,
    canonical: `${netStr}/${prefix}`,
  };
  if (CIDR_CACHE.size < 512) {
    CIDR_CACHE.set(rawCidr, result);
  }
  return result;
}

export function ipInCidr(ip: ParsedIp, cidr: ParsedCidr): boolean {
  if (ip.version !== cidr.version) return false;
  return (ip.value & cidr.mask) === cidr.network;
}
