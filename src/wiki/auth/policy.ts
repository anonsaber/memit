/**
 * Decoupled extensible authorization engine with independent actions and CIDR rules.
 *
 * # [PLANS]: 3. Implement decoupled identity and authorization, including public-read defaults, explicit restrictions, page/user/IP conditions and separate operations.
 * # [ACCEPTANCE]: 3. The identity adapter and permission system are replaceable. Read, write, modify, delete, create, lock and unlock are independently enforceable. Rules can combine page, identity, source IP or CIDR and permitted actions. Unrestricted new pages are publicly readable by default. Existing restrictions remain effective.
 */

import { ANONYMOUS_PRINCIPAL, type Principal } from "./identity";
import { ipInCidr, parseCidrNetwork, parseIp } from "./ip";

export enum Action {
  READ = "read",
  WRITE = "write",
  MODIFY = "modify",
  DELETE = "delete",
  CREATE = "create",
  LOCK = "lock",
  UNLOCK = "unlock",
  MANAGE_PERMISSIONS = "manage_permissions",
}

const VALID_ACTIONS = new Set<string>(Object.values(Action));

export type RuleEffect = "allow" | "deny" | "restrict_read";

export interface AccessRule {
  readonly rule_id: string;
  readonly effect: RuleEffect;
  readonly actions: ReadonlySet<Action>;
  readonly page_ids: ReadonlySet<string>;
  readonly categories: ReadonlySet<string>;
  readonly tags: ReadonlySet<string>;
  readonly actor_ids: ReadonlySet<string>;
  readonly roles: ReadonlySet<string>;
  readonly cidrs: readonly string[];
  readonly require_authenticated: boolean;
}

export interface PageAccessContext {
  readonly page_id: string;
  readonly policy_ref: string;
  readonly categories: ReadonlySet<string>;
  readonly tags: ReadonlySet<string>;
  readonly read_restricted: boolean;
}

export interface AuthorizationDecision {
  readonly allowed: boolean;
  readonly action: Action;
  readonly reason: string;
  readonly matched_rule_ids: readonly string[];
}

export interface Authorizer {
  authorize(
    principal: Principal,
    action: Action,
    resource: PageAccessContext,
    sourceIp: string | null,
  ): AuthorizationDecision;
}

function setsIntersect(a: ReadonlySet<string>, b: ReadonlySet<string>): boolean {
  for (const item of a) {
    if (b.has(item)) return true;
  }
  return false;
}

function ipMatchesCidrs(sourceIp: string | null, cidrs: readonly string[]): boolean {
  if (cidrs.length === 0) return true;
  const parsed = parseIp(sourceIp);
  if (!parsed) return false;
  for (const cidr of cidrs) {
    try {
      const net = parseCidrNetwork(cidr);
      if (ipInCidr(parsed, net)) return true;
    } catch {
      // Ignore malformed CIDR
    }
  }
  return false;
}

function ruleMatchesResource(rule: AccessRule, resource: PageAccessContext): boolean {
  if (rule.page_ids.size > 0 && !rule.page_ids.has(resource.page_id)) {
    return false;
  }
  if (rule.categories.size > 0 && !setsIntersect(rule.categories, resource.categories)) {
    return false;
  }
  if (rule.tags.size > 0 && !setsIntersect(rule.tags, resource.tags)) {
    return false;
  }
  return true;
}

function ruleMatchesRequest(
  rule: AccessRule,
  principal: Principal,
  action: Action,
  resource: PageAccessContext,
  sourceIp: string | null,
): boolean {
  if (!rule.actions.has(action)) return false;
  if (!ruleMatchesResource(rule, resource)) return false;
  if (rule.require_authenticated && !principal.authenticated) return false;
  if (
    rule.actor_ids.size > 0 &&
    (!principal.authenticated || !principal.actor_id || !rule.actor_ids.has(principal.actor_id))
  ) {
    return false;
  }
  if (rule.roles.size > 0 && !setsIntersect(rule.roles, principal.roles)) {
    return false;
  }
  return ipMatchesCidrs(sourceIp, rule.cidrs);
}

export function isPageReadRestricted(
  resource: PageAccessContext,
  rules: readonly AccessRule[],
): boolean {
  if (resource.read_restricted) return true;
  return rules.some((r) => r.effect === "restrict_read" && ruleMatchesResource(r, resource));
}

export function authorAccessRuleId(pageId: string): string {
  return `author-access-${pageId}`;
}

export function pageReadersRuleId(pageId: string): string {
  return `page-readers-${pageId}`;
}

export function buildAuthorAccessRule(pageId: string, ownerActorId: string): AccessRule {
  return {
    rule_id: authorAccessRuleId(pageId),
    effect: "allow",
    actions: new Set([Action.READ, Action.MODIFY]),
    page_ids: new Set([pageId]),
    categories: new Set(),
    tags: new Set(),
    actor_ids: new Set([ownerActorId]),
    roles: new Set(),
    cidrs: [],
    require_authenticated: true,
  };
}

export function buildPageReadersRule(
  pageId: string,
  readerActorIds: ReadonlySet<string>,
): AccessRule {
  return {
    rule_id: pageReadersRuleId(pageId),
    effect: "allow",
    actions: new Set([Action.READ]),
    page_ids: new Set([pageId]),
    categories: new Set(),
    tags: new Set(),
    actor_ids: new Set(readerActorIds),
    roles: new Set(),
    cidrs: [],
    require_authenticated: true,
  };
}

export function findPageOwnerActorIds(
  rules: readonly AccessRule[],
  pageId: string,
): ReadonlySet<string> {
  const expectedId = authorAccessRuleId(pageId);
  for (const rule of rules) {
    if (rule.rule_id === expectedId && rule.effect === "allow") {
      return rule.actor_ids;
    }
  }
  return new Set();
}

export function evaluateVisibilityManagement(
  rules: readonly AccessRule[],
  principal: Principal,
  resource: PageAccessContext,
  sourceIp: string | null,
  ownerActorIds: ReadonlySet<string>,
): AuthorizationDecision {
  const denyMatches = rules
    .filter(
      (r) =>
        r.effect === "deny" &&
        ruleMatchesRequest(r, principal, Action.MANAGE_PERMISSIONS, resource, sourceIp),
    )
    .map((r) => r.rule_id);
  if (denyMatches.length > 0) {
    return {
      allowed: false,
      action: Action.MANAGE_PERMISSIONS,
      reason: `Explicitly denied by rule(s): ${denyMatches.join(", ")}.`,
      matched_rule_ids: denyMatches,
    };
  }
  if (principal.authenticated && principal.actor_id && ownerActorIds.has(principal.actor_id)) {
    return {
      allowed: true,
      action: Action.MANAGE_PERMISSIONS,
      reason: "Page owner may manage read visibility.",
      matched_rule_ids: [],
    };
  }
  return evaluateAccess(rules, principal, Action.MANAGE_PERMISSIONS, resource, sourceIp);
}

export function evaluateAccess(
  rules: readonly AccessRule[],
  principal: Principal,
  action: Action,
  resource: PageAccessContext,
  sourceIp: string | null,
): AuthorizationDecision {
  const denyMatches = rules
    .filter((r) => r.effect === "deny" && ruleMatchesRequest(r, principal, action, resource, sourceIp))
    .map((r) => r.rule_id);
  if (denyMatches.length > 0) {
    return {
      allowed: false,
      action,
      reason: `Explicitly denied by rule(s): ${denyMatches.join(", ")}.`,
      matched_rule_ids: denyMatches,
    };
  }

  const allowMatches = rules
    .filter((r) => r.effect === "allow" && ruleMatchesRequest(r, principal, action, resource, sourceIp))
    .map((r) => r.rule_id);
  if (allowMatches.length > 0) {
    return {
      allowed: true,
      action,
      reason: `Permitted by rule(s): ${allowMatches.join(", ")}.`,
      matched_rule_ids: allowMatches,
    };
  }

  if (
    action === Action.CREATE &&
    principal.authenticated &&
    (principal.roles.has("admin") || principal.roles.has("user"))
  ) {
    return {
      allowed: true,
      action,
      reason: "Authenticated users may create pages by default.",
      matched_rule_ids: [],
    };
  }

  if (action === Action.READ) {
    if (!isPageReadRestricted(resource, rules)) {
      return {
        allowed: true,
        action,
        reason: "Publicly readable by default (no applicable read restriction).",
        matched_rule_ids: [],
      };
    }
    const restrictIds = rules
      .filter((r) => r.effect === "restrict_read" && ruleMatchesResource(r, resource))
      .map((r) => r.rule_id);
    return {
      allowed: false,
      action,
      reason: "Page read access is restricted and no allow rule matched.",
      matched_rule_ids: restrictIds,
    };
  }

  return {
    allowed: false,
    action,
    reason: `No rule permits action '${action}' for this caller, resource, and source IP.`,
    matched_rule_ids: [],
  };
}

export function resolvePagePolicyState(
  existingPolicyRef: string | null,
  existingReadRestricted: boolean | null,
  requestedPolicyRef: string | null,
  requestedReadRestricted: boolean | null,
  defaultPolicyRef: string,
): [string, boolean] {
  if (existingPolicyRef !== null) {
    const effectiveRef = requestedPolicyRef !== null ? requestedPolicyRef : existingPolicyRef;
    const effectiveRestricted =
      requestedReadRestricted !== null ? requestedReadRestricted : Boolean(existingReadRestricted);
    return [effectiveRef, effectiveRestricted];
  }
  const effectiveRef = requestedPolicyRef !== null ? requestedPolicyRef : defaultPolicyRef;
  const effectiveRestricted = requestedReadRestricted !== null ? requestedReadRestricted : false;
  return [effectiveRef, effectiveRestricted];
}

export function visibilityChangedByMetadata(
  before: PageAccessContext,
  after: PageAccessContext,
  rules: readonly AccessRule[],
  probePrincipals: Iterable<Principal>,
  probeIps: Iterable<string | null>,
): boolean {
  if (isPageReadRestricted(before, rules) !== isPageReadRestricted(after, rules)) {
    return true;
  }

  const readRuleIds = (ctx: PageAccessContext): Set<string> =>
    new Set(
      rules
        .filter((r) => ruleMatchesResource(r, ctx))
        .map((r) => r.rule_id),
    );

  const beforeIds = readRuleIds(before);
  const afterIds = readRuleIds(after);
  if (beforeIds.size !== afterIds.size || [...beforeIds].some((id) => !afterIds.has(id))) {
    return true;
  }

  const principals = [ANONYMOUS_PRINCIPAL, ...probePrincipals];
  const ips = [null, ...probeIps];
  for (const principal of principals) {
    for (const ip of ips) {
      const b = evaluateAccess(rules, principal, Action.READ, before, ip);
      const a = evaluateAccess(rules, principal, Action.READ, after, ip);
      if (b.allowed !== a.allowed) return true;
    }
  }
  return false;
}

export function serializeRule(rule: AccessRule): Record<string, unknown> {
  return {
    rule_id: rule.rule_id,
    effect: rule.effect,
    actions: [...rule.actions].sort(),
    page_ids: [...rule.page_ids].sort(),
    categories: [...rule.categories].sort(),
    tags: [...rule.tags].sort(),
    actor_ids: [...rule.actor_ids].sort(),
    roles: [...rule.roles].sort(),
    cidrs: [...rule.cidrs],
    require_authenticated: rule.require_authenticated,
  };
}

export function deserializeRule(raw: Record<string, unknown>): AccessRule {
  const ruleId = String(raw.rule_id ?? "").trim();
  if (!ruleId) {
    throw new Error("rule_id must be a non-empty string.");
  }
  const effect = raw.effect;
  if (effect !== "allow" && effect !== "deny" && effect !== "restrict_read") {
    throw new Error(`Invalid rule effect '${String(effect)}'; expected allow, deny, or restrict_read.`);
  }
  const rawActions = Array.isArray(raw.actions) ? raw.actions : [];
  let actions: Set<Action>;
  if (effect === "restrict_read" && rawActions.length === 0) {
    actions = new Set([Action.READ]);
  } else {
    if (rawActions.length === 0) {
      throw new Error("actions must contain at least one valid Action.");
    }
    actions = new Set<Action>();
    for (const item of rawActions) {
      const s = String(item);
      if (!VALID_ACTIONS.has(s)) {
        throw new Error(`Invalid action: '${s}'`);
      }
      actions.add(s as Action);
    }
  }

  const rawCidrs = Array.isArray(raw.cidrs) ? raw.cidrs : [];
  const cidrs = rawCidrs.map((item) => parseCidrNetwork(String(item)).canonical);

  const toStrSet = (v: unknown): Set<string> => {
    if (!Array.isArray(v)) return new Set();
    return new Set(v.map((x) => String(x).trim()).filter((x) => x.length > 0));
  };

  return {
    rule_id: ruleId,
    effect,
    actions,
    page_ids: toStrSet(raw.page_ids),
    categories: toStrSet(raw.categories),
    tags: toStrSet(raw.tags),
    actor_ids: toStrSet(raw.actor_ids),
    roles: toStrSet(raw.roles),
    cidrs,
    require_authenticated: Boolean(raw.require_authenticated ?? false),
  };
}

export class PolicyEngine implements Authorizer {
  private readonly rules: readonly AccessRule[];

  constructor(rules: readonly AccessRule[]) {
    this.rules = [...rules];
  }

  authorize(
    principal: Principal,
    action: Action,
    resource: PageAccessContext,
    sourceIp: string | null,
  ): AuthorizationDecision {
    return evaluateAccess(this.rules, principal, action, resource, sourceIp);
  }
}

export const ALL_ACTIONS: ReadonlySet<Action> = new Set(Object.values(Action));
