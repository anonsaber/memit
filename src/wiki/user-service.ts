/**
 * User registration, local login, OIDC-compatible profile, and MCP token management.
 */

import type { Principal } from "./auth/identity";
import { Action, ALL_ACTIONS, type AccessRule } from "./auth/policy";
import {
  DEFAULT_MIN_PASSWORD_LENGTH,
  generateBearerToken,
  hashPassword,
  isAdminPrincipal,
  unverifiedEmailMessage,
  normalizeEmail,
  randomHex,
  utcFutureIso,
  utcNowIso,
  validatePasswordStrength,
  verifyPassword,
} from "./auth/users";
import {
  TOKEN_PURPOSE_RESET,
  TOKEN_PURPOSE_VERIFY,
  issueEmailToken,
  passwordHashMarker,
  verifyEmailToken,
} from "./email-tokens";
import { JmapMailError, type JmapMailSender } from "./jmap-mail";
import { type OperationResult, errResult, okResult } from "./operation-result";
import { type PasswordBreachChecker, checkPasswordNotBreached } from "./password-breach";
import {
  DuplicateEmailError,
  type UserRecord,
  type UserStatus,
  type UserStore,
  type UserTokenRecord,
  type WikiStorage,
} from "./storage/types";

export type { OperationResult };

// Valid PBKDF2-SHA256 digest used for constant-time verification when an account does not exist.
const DUMMY_PBKDF2_HASH =
  "pbkdf2_sha256$100000$AAAAAAAAAAAAAAAAAAAAAA==$AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=";

function serializeUser(user: UserRecord): Record<string, unknown> {
  return {
    user_id: user.user_id,
    email: user.email,
    display_name: user.display_name,
    roles: [...user.roles].sort(),
    is_admin: user.roles.has("admin"),
    status: user.status,
    email_verified: user.email_verified,
    has_password: user.password_hash !== null,
    created_at: user.created_at,
    updated_at: user.updated_at,
  };
}

function serializeToken(token: UserTokenRecord): Record<string, unknown> {
  return {
    token_id: token.token_id,
    user_id: token.user_id,
    name: token.name,
    token_kind: token.token_kind,
    token_prefix: token.token_prefix,
    expires_at: token.expires_at,
    last_used_at: token.last_used_at,
    revoked_at: token.revoked_at,
    created_at: token.created_at,
  };
}

export async function ensureBootstrapAdminRule(storage: WikiStorage, nowIso: string): Promise<void> {
  const existing = await storage.listAccessRules();
  const hasPermAdmin = existing.some(
    (r) => r.effect === "allow" && r.actions.has(Action.MANAGE_PERMISSIONS),
  );
  if (hasPermAdmin) return;
  const rule: AccessRule = {
    rule_id: "bootstrap-role-admin-all",
    effect: "allow",
    actions: ALL_ACTIONS,
    page_ids: new Set(),
    categories: new Set(),
    tags: new Set(),
    actor_ids: new Set(),
    roles: new Set(["admin"]),
    cidrs: [],
    require_authenticated: true,
  };
  await storage.upsertAccessRule(rule, nowIso);
}

async function sendMailBestEffort(
  mailer: JmapMailSender | null | undefined,
  to: string,
  subject: string,
  textBody: string,
): Promise<void> {
  if (!mailer) return;
  try {
    await mailer.sendMail(to, subject, textBody);
  } catch (err) {
    if (err instanceof JmapMailError || err instanceof Error) {
      console.warn(`Failed to send email to '${to}': ${err.message}`);
    }
  }
}

function verificationEmailBody(baseUrl: string, token: string): [string, string] {
  const link = `${baseUrl}/api/v1/auth/verify-email?token=${token}`;
  return [
    "Verify your Memit email address",
    `Thanks for registering on Memit.\n\nPlease verify your email address by opening this link:\n${link}\n\nThe link is valid for 24 hours. If you did not register, ignore this email.\n`,
  ];
}

function passwordResetEmailBody(baseUrl: string, token: string): [string, string] {
  const link = `${baseUrl}/api/v1/auth/password-reset/form?token=${token}`;
  return [
    "Reset your Memit password",
    `Someone requested a password reset for your Memit account.\n\nOpen this link to set a new password:\n${link}\n\nThe link is valid for 1 hour. If you did not request this, ignore this email.\n`,
  ];
}

function alreadyRegisteredEmailBody(baseUrl: string, token: string | null): [string, string] {
  const lines = [
    "Someone tried to register with this email address, but it already has a Memit account.",
    "",
    "If it was you, log in with your existing password.",
  ];
  if (token !== null) {
    const link = `${baseUrl}/api/v1/auth/password-reset/form?token=${token}`;
    lines.push(
      "",
      "If you forgot your password, reset it here:",
      link,
      "",
      "The link is valid for 1 hour.",
    );
  }
  lines.push("", "If it was not you, ignore this email.", "");
  return ["You already have a Memit account", lines.join("\n")];
}

function genericRegistrationResponse(): OperationResult {
  return okResult(
    "registered",
    "If the email address is correct, you will receive a verification email.",
    {},
    200,
  );
}

async function sendAlreadyRegisteredEmail(
  user: UserRecord,
  mailer: JmapMailSender | null | undefined,
  baseUrl: string,
  tokenSecret: string,
): Promise<void> {
  if (!mailer || !baseUrl || !tokenSecret) {
    console.info(
      `Skipping already-registered notice for '${user.email}': outbound email is not configured.`,
    );
    return;
  }
  let subject: string;
  let body: string;
  if (!user.email_verified) {
    const token = await issueEmailToken(
      tokenSecret,
      user.email,
      TOKEN_PURPOSE_VERIFY,
      user.password_hash,
    );
    [subject, body] = verificationEmailBody(baseUrl, token);
  } else {
    const token = await issueEmailToken(
      tokenSecret,
      user.email,
      TOKEN_PURPOSE_RESET,
      user.password_hash,
    );
    [subject, body] = alreadyRegisteredEmailBody(baseUrl, token);
  }
  await sendMailBestEffort(mailer, user.email, subject, body);
}

export async function registerLocalUser(opts: {
  storage: WikiStorage;
  userStore: UserStore;
  email: string;
  password: string;
  displayName: string;
  bootstrapAdminEmails: Iterable<string>;
  allowSelfRegistration?: boolean;
  minPasswordLength?: number;
  breachChecker?: PasswordBreachChecker | null;
  mailer?: JmapMailSender | null;
  baseUrl?: string;
  tokenSecret?: string;
}): Promise<OperationResult> {
  const allowSelfReg = opts.allowSelfRegistration ?? true;
  const minLen = opts.minPasswordLength ?? DEFAULT_MIN_PASSWORD_LENGTH;
  const baseUrl = opts.baseUrl ?? "";
  const tokenSecret = opts.tokenSecret ?? "";

  if (!allowSelfReg) {
    return errResult("forbidden", 403, "Self-service registration is disabled.");
  }

  let cleanEmail: string;
  try {
    cleanEmail = normalizeEmail(opts.email);
    validatePasswordStrength(opts.password, minLen);
    await checkPasswordNotBreached(opts.password, opts.breachChecker);
  } catch (err) {
    return errResult("validation_failed", 422, (err as Error).message);
  }

  const existing = await opts.userStore.getUserByEmail(cleanEmail);
  if (existing) {
    await sendAlreadyRegisteredEmail(existing, opts.mailer, baseUrl, tokenSecret);
    return genericRegistrationResponse();
  }

  const pwHash = await hashPassword(opts.password, minLen);
  const cleanName = opts.displayName.trim() || cleanEmail.split("@")[0];
  const adminSet = new Set(
    Array.from(opts.bootstrapAdminEmails)
      .map((e) => e.trim().toLowerCase())
      .filter(Boolean),
  );
  const roles = adminSet.has(cleanEmail)
    ? new Set(["admin", "user"])
    : new Set(["user"]);
  const nowIso = utcNowIso();
  const record: UserRecord = {
    user_id: `user-${randomHex(8)}`,
    email: cleanEmail,
    display_name: cleanName,
    password_hash: pwHash,
    roles,
    status: "active",
    email_verified: false,
    created_at: nowIso,
    updated_at: nowIso,
  };

  let saved: UserRecord;
  try {
    saved = await opts.userStore.createUser(record);
  } catch (err) {
    if (err instanceof DuplicateEmailError) {
      const raced = await opts.userStore.getUserByEmail(cleanEmail);
      if (raced) {
        await sendAlreadyRegisteredEmail(raced, opts.mailer, baseUrl, tokenSecret);
      }
      return genericRegistrationResponse();
    }
    throw err;
  }

  if (saved.roles.has("admin")) {
    await ensureBootstrapAdminRule(opts.storage, nowIso);
  }

  if (opts.mailer && baseUrl && tokenSecret) {
    const token = await issueEmailToken(
      tokenSecret,
      saved.email,
      TOKEN_PURPOSE_VERIFY,
      saved.password_hash,
    );
    const [subject, body] = verificationEmailBody(baseUrl, token);
    await sendMailBestEffort(opts.mailer, saved.email, subject, body);
  }

  return genericRegistrationResponse();
}

export async function setupInitialAdmin(opts: {
  storage: WikiStorage;
  userStore: UserStore;
  email: string;
  password: string;
  displayName: string;
  minPasswordLength: number;
  breachChecker: PasswordBreachChecker | null;
  bootstrapAdminEmails?: Iterable<string>;
}): Promise<OperationResult> {
  if ((await opts.userStore.countUsers()) > 0) {
    return errResult(
      "forbidden",
      403,
      "Setup is locked because an account already exists. Sign in as admin.",
    );
  }
  let cleanEmail: string;
  try {
    cleanEmail = normalizeEmail(opts.email);
    validatePasswordStrength(opts.password, opts.minPasswordLength);
    await checkPasswordNotBreached(opts.password, opts.breachChecker);
  } catch (err) {
    return errResult("validation_failed", 422, (err as Error).message);
  }

  const adminSet = new Set(
    Array.from(opts.bootstrapAdminEmails ?? [])
      .map((e) => e.trim().toLowerCase())
      .filter(Boolean),
  );
  if (adminSet.size === 0) {
    return errResult(
      "forbidden",
      403,
      "BOOTSTRAP_ADMIN_EMAILS must be configured before initializing this instance.",
    );
  }
  if (!adminSet.has(cleanEmail)) {
    return errResult(
      "forbidden",
      403,
      "Only emails listed in BOOTSTRAP_ADMIN_EMAILS may initialize this instance.",
    );
  }

  const pwHash = await hashPassword(opts.password, opts.minPasswordLength);
  const cleanName = opts.displayName.trim() || cleanEmail.split("@")[0];
  const nowIso = utcNowIso();
  const record: UserRecord = {
    user_id: `user-${randomHex(8)}`,
    email: cleanEmail,
    display_name: cleanName,
    password_hash: pwHash,
    roles: new Set(["admin", "user"]),
    status: "active",
    email_verified: true,
    created_at: nowIso,
    updated_at: nowIso,
  };
  const created = await opts.userStore.createInitialAdminUser(record);
  if (!created) {
    return errResult("forbidden", 403, "Setup is locked because an account already exists.");
  }
  await ensureBootstrapAdminRule(opts.storage, nowIso);
  return loginLocalUser(opts.userStore, cleanEmail, opts.password);
}

export async function requestPasswordReset(opts: {
  userStore: UserStore;
  email: string;
  mailer?: JmapMailSender | null;
  baseUrl?: string;
  tokenSecret?: string;
}): Promise<OperationResult> {
  let cleanEmail: string;
  try {
    cleanEmail = normalizeEmail(opts.email);
  } catch (err) {
    return errResult("validation_failed", 422, (err as Error).message);
  }

  const user = await opts.userStore.getUserByEmail(cleanEmail);
  if (user && user.email_verified) {
    if (opts.mailer && opts.baseUrl && opts.tokenSecret) {
      const token = await issueEmailToken(
        opts.tokenSecret,
        user.email,
        TOKEN_PURPOSE_RESET,
        user.password_hash,
      );
      const [subject, body] = passwordResetEmailBody(opts.baseUrl, token);
      await sendMailBestEffort(opts.mailer, user.email, subject, body);
    } else {
      console.warn(
        `Password-reset requested for '${cleanEmail}' but outbound email is not configured.`,
      );
    }
  }
  return okResult(
    "ok",
    "If the email address is correct, you will receive a password reset email.",
    {},
    200,
  );
}

export async function confirmPasswordReset(opts: {
  userStore: UserStore;
  token: string;
  newPassword: string;
  tokenSecret: string;
  minPasswordLength?: number;
  breachChecker?: PasswordBreachChecker | null;
}): Promise<OperationResult> {
  if (!opts.tokenSecret) {
    return errResult("unauthenticated", 401, "This link is invalid.");
  }
  let payload: Record<string, unknown>;
  try {
    payload = await verifyEmailToken(opts.tokenSecret, opts.token, TOKEN_PURPOSE_RESET);
  } catch (err) {
    return errResult("unauthenticated", 401, (err as Error).message);
  }
  const email = String(payload.email);
  const user = await opts.userStore.getUserByEmail(email);
  if (!user) {
    return errResult("unauthenticated", 401, "This link is invalid.");
  }
  if (user.status !== "active") {
    return errResult("forbidden", 403, "User account is disabled.");
  }
  if (!user.email_verified) {
    return errResult(
      "forbidden",
      403,
      "Email verification is required before resetting your password.",
    );
  }
  if (payload.pwd !== (await passwordHashMarker(user.password_hash))) {
    return errResult("unauthenticated", 401, "This link is invalid.");
  }

  const minLen = opts.minPasswordLength ?? DEFAULT_MIN_PASSWORD_LENGTH;
  let pwHash: string;
  try {
    validatePasswordStrength(opts.newPassword, minLen);
    await checkPasswordNotBreached(opts.newPassword, opts.breachChecker);
    pwHash = await hashPassword(opts.newPassword, minLen);
  } catch (err) {
    return errResult("validation_failed", 422, (err as Error).message);
  }

  const nowIso = utcNowIso();
  const updated = await opts.userStore.updateUser(
    user.user_id,
    user.display_name,
    user.roles,
    user.status,
    pwHash,
    nowIso,
  );
  if (!updated) {
    return errResult("not_found", 404, "User account not found.");
  }
  await opts.userStore.revokeTokensForUser(user.user_id, null, nowIso);
  return okResult("password_updated", "Local password updated.", serializeUser(updated), 200);
}

export async function verifyEmailAddress(opts: {
  userStore: UserStore;
  token: string;
  tokenSecret: string;
}): Promise<OperationResult> {
  if (!opts.tokenSecret) {
    return errResult("unauthenticated", 401, "This link is invalid.");
  }
  let payload: Record<string, unknown>;
  try {
    payload = await verifyEmailToken(opts.tokenSecret, opts.token, TOKEN_PURPOSE_VERIFY);
  } catch (err) {
    return errResult("unauthenticated", 401, (err as Error).message);
  }
  const email = String(payload.email);
  const user = await opts.userStore.getUserByEmail(email);
  if (!user) {
    return errResult("unauthenticated", 401, "This link is invalid.");
  }
  if (payload.pwd !== (await passwordHashMarker(user.password_hash))) {
    return errResult("unauthenticated", 401, "This link is invalid.");
  }
  if (user.email_verified) {
    return okResult("already_verified", "Email address is already verified.", serializeUser(user), 200);
  }
  const marked = await opts.userStore.markEmailVerified(user.user_id);
  if (!marked) {
    return errResult(
      "email_verification_unavailable",
      503,
      "Email verification is not available on this deployment yet (apply migration 0007).",
    );
  }
  const updated = await opts.userStore.getUserById(user.user_id);
  if (!updated) {
    return errResult("not_found", 404, "User account not found.");
  }
  return okResult("verified", "Email address verified.", serializeUser(updated), 200);
}

export async function loginLocalUser(
  userStore: UserStore,
  email: string,
  password: string,
): Promise<OperationResult> {
  let cleanEmail: string;
  try {
    cleanEmail = normalizeEmail(email);
  } catch (err) {
    return errResult("validation_failed", 422, (err as Error).message);
  }

  const user = await userStore.getUserByEmail(cleanEmail);
  const candidateHash = user?.password_hash ?? DUMMY_PBKDF2_HASH;
  const pwOk = await verifyPassword(password, candidateHash);
  if (!user || user.password_hash === null || !pwOk) {
    return errResult("unauthenticated", 401, "Invalid email or password.");
  }
  if (user.status !== "active") {
    return errResult("forbidden", 403, "User account is disabled.");
  }

  const [rawToken, prefix, tokenHash] = await generateBearerToken("session");
  const nowIso = utcNowIso();
  const expiresAt = utcFutureIso(24);
  const tok: UserTokenRecord = {
    token_id: `tok-${randomHex(8)}`,
    user_id: user.user_id,
    name: "api-session",
    token_kind: "session",
    token_prefix: prefix,
    token_hash: tokenHash,
    expires_at: expiresAt,
    last_used_at: null,
    revoked_at: null,
    created_at: nowIso,
  };
  await userStore.createToken(tok);
  return okResult(
    "ok",
    `Authenticated as '${user.email}'.`,
    {
      access_token: rawToken,
      token_type: "Bearer",
      token_id: tok.token_id,
      expires_at: expiresAt,
      ...serializeUser(user),
    },
    200,
  );
}

function requireAuthenticated(principal: Principal): OperationResult | null {
  if (!principal.authenticated || !principal.actor_id) {
    return errResult("unauthenticated", 401, "Authentication required.");
  }
  return null;
}

function requireAdmin(principal: Principal): OperationResult | null {
  const unauth = requireAuthenticated(principal);
  if (unauth) return unauth;
  if (!isAdminPrincipal(principal)) {
    return errResult("forbidden", 403, "Admin role is required.");
  }
  return null;
}

export async function getMyProfile(
  userStore: UserStore,
  principal: Principal,
): Promise<OperationResult> {
  const unauth = requireAuthenticated(principal);
  if (unauth) return unauth;
  const user = await userStore.getUserById(principal.actor_id!);
  if (!user) {
    return okResult("ok", "Authenticated via external/static principal.", {
      user_id: principal.actor_id,
      email: principal.claims.email ?? null,
      display_name: principal.claims.display_name ?? principal.actor_id,
      roles: [...principal.roles].sort(),
      is_admin: isAdminPrincipal(principal),
      status: "active",
      has_password: false,
      provider: principal.provider,
    });
  }
  return okResult("ok", `Loaded profile for '${user.email}'.`, {
    provider: principal.provider,
    ...serializeUser(user),
  });
}

export async function setMyPassword(opts: {
  userStore: UserStore;
  principal: Principal;
  newPassword: string;
  currentPassword: string | null;
  minPasswordLength?: number;
  breachChecker?: PasswordBreachChecker | null;
}): Promise<OperationResult> {
  const unauth = requireAuthenticated(opts.principal);
  if (unauth) return unauth;
  const user = await opts.userStore.getUserById(opts.principal.actor_id!);
  if (!user) {
    return errResult("not_found", 404, "No unified user profile associated with this token.");
  }
  if (!user.email_verified) {
    return errResult(
      "forbidden",
      403,
      "Email verification is required before changing your password.",
    );
  }
  if (
    user.password_hash !== null &&
    !(await verifyPassword(opts.currentPassword ?? "", user.password_hash))
  ) {
    return errResult("forbidden", 403, "Current password is incorrect.");
  }
  const minLen = opts.minPasswordLength ?? DEFAULT_MIN_PASSWORD_LENGTH;
  let pwHash: string;
  try {
    validatePasswordStrength(opts.newPassword, minLen);
    await checkPasswordNotBreached(opts.newPassword, opts.breachChecker);
    pwHash = await hashPassword(opts.newPassword, minLen);
  } catch (err) {
    return errResult("validation_failed", 422, (err as Error).message);
  }

  const nowIso = utcNowIso();
  const updated = await opts.userStore.updateUser(
    user.user_id,
    user.display_name,
    user.roles,
    user.status,
    pwHash,
    nowIso,
  );
  if (!updated) {
    return errResult("not_found", 404, "User account not found.");
  }
  await opts.userStore.revokeTokensForUser(user.user_id, "session", nowIso);
  return okResult("password_updated", "Local password updated.", serializeUser(updated), 200);
}

export async function createMyMcpToken(opts: {
  userStore: UserStore;
  principal: Principal;
  name: string;
  expiresInDays: number | null;
}): Promise<OperationResult> {
  const unauth = requireAuthenticated(opts.principal);
  if (unauth) return unauth;
  const user = await opts.userStore.getUserById(opts.principal.actor_id!);
  if (!user || user.status !== "active") {
    return errResult("forbidden", 403, "Active unified user account required to issue MCP tokens.");
  }
  if (!user.email_verified) {
    return errResult("forbidden", 403, unverifiedEmailMessage(opts.principal, "creating MCP tokens"));
  }
  const cleanName = opts.name.trim() || "mcp-client";
  if (
    opts.expiresInDays !== null &&
    (opts.expiresInDays < 1 || opts.expiresInDays > 3650)
  ) {
    return errResult(
      "validation_failed",
      422,
      "expires_in_days must be between 1 and 3650 (or null for no expiry).",
    );
  }
  const expiresAt = opts.expiresInDays !== null ? utcFutureIso(opts.expiresInDays * 24) : null;
  const [rawToken, prefix, tokenHash] = await generateBearerToken("mcp");
  const tok: UserTokenRecord = {
    token_id: `tok-${randomHex(8)}`,
    user_id: user.user_id,
    name: cleanName,
    token_kind: "mcp",
    token_prefix: prefix,
    token_hash: tokenHash,
    expires_at: expiresAt,
    last_used_at: null,
    revoked_at: null,
    created_at: utcNowIso(),
  };
  await opts.userStore.createToken(tok);
  return okResult(
    "created",
    `Issued MCP token '${tok.token_id}'; store the token securely now.`,
    {
      token: rawToken,
      token_type: "Bearer",
      is_admin: user.roles.has("admin"),
      ...serializeToken(tok),
    },
    201,
  );
}

export async function listMyTokens(
  userStore: UserStore,
  principal: Principal,
  includeRevoked: boolean,
): Promise<OperationResult> {
  const unauth = requireAuthenticated(principal);
  if (unauth) return unauth;
  const tokens = await userStore.listTokensForUser(principal.actor_id!, includeRevoked);
  return okResult("ok", `Found ${tokens.length} token(s).`, {
    count: tokens.length,
    tokens: tokens.map(serializeToken),
  });
}

export async function revokeMyToken(
  userStore: UserStore,
  principal: Principal,
  tokenId: string,
): Promise<OperationResult> {
  const unauth = requireAuthenticated(principal);
  if (unauth) return unauth;
  const ownerFilter = isAdminPrincipal(principal) ? null : principal.actor_id;
  const revoked = await userStore.revokeToken(tokenId, ownerFilter, utcNowIso());
  if (!revoked) {
    return errResult("not_found", 404, `Active token '${tokenId}' not found.`);
  }
  return okResult("revoked", `Revoked token '${tokenId}'.`, {
    token_id: tokenId,
    revoked: true,
  });
}

export async function adminListUsers(
  userStore: UserStore,
  principal: Principal,
  limit: number,
): Promise<OperationResult> {
  const denied = requireAdmin(principal);
  if (denied) return denied;
  const users = await userStore.listUsers(limit);
  return okResult("ok", `Listed ${users.length} user(s).`, {
    count: users.length,
    users: users.map(serializeUser),
  });
}

export async function adminCreateUser(opts: {
  storage: WikiStorage;
  userStore: UserStore;
  principal: Principal;
  email: string;
  displayName: string;
  password: string | null;
  roles: readonly string[];
  minPasswordLength?: number;
  breachChecker?: PasswordBreachChecker | null;
}): Promise<OperationResult> {
  const denied = requireAdmin(opts.principal);
  if (denied) return denied;
  const minLen = opts.minPasswordLength ?? DEFAULT_MIN_PASSWORD_LENGTH;
  let cleanEmail: string;
  let pwHash: string | null = null;
  try {
    cleanEmail = normalizeEmail(opts.email);
    if (opts.password !== null) {
      validatePasswordStrength(opts.password, minLen);
      await checkPasswordNotBreached(opts.password, opts.breachChecker);
      pwHash = await hashPassword(opts.password, minLen);
    }
  } catch (err) {
    return errResult("validation_failed", 422, (err as Error).message);
  }

  const cleanRoles = new Set(opts.roles.map((r) => r.trim()).filter(Boolean));
  if (cleanRoles.size === 0) cleanRoles.add("user");
  const nowIso = utcNowIso();
  const record: UserRecord = {
    user_id: `user-${randomHex(8)}`,
    email: cleanEmail,
    display_name: opts.displayName.trim() || cleanEmail.split("@")[0],
    password_hash: pwHash,
    roles: cleanRoles,
    status: "active",
    email_verified: true,
    created_at: nowIso,
    updated_at: nowIso,
  };
  let saved: UserRecord;
  try {
    saved = await opts.userStore.createUser(record);
  } catch (err) {
    if (err instanceof DuplicateEmailError) {
      return errResult("email_already_exists", 409, `Email '${cleanEmail}' already exists.`);
    }
    throw err;
  }
  if (saved.roles.has("admin")) {
    await ensureBootstrapAdminRule(opts.storage, nowIso);
  }
  return okResult("created", `Created user '${saved.email}'.`, serializeUser(saved), 201);
}

export async function adminUpdateUser(opts: {
  storage: WikiStorage;
  userStore: UserStore;
  principal: Principal;
  targetUserId: string;
  displayName: string | null;
  roles: readonly string[] | null;
  status: string | null;
  password: string | null;
  minPasswordLength?: number;
  breachChecker?: PasswordBreachChecker | null;
}): Promise<OperationResult> {
  const denied = requireAdmin(opts.principal);
  if (denied) return denied;
  const existing = await opts.userStore.getUserById(opts.targetUserId);
  if (!existing) {
    return errResult("not_found", 404, `User '${opts.targetUserId}' not found.`);
  }
  const nextName =
    opts.displayName && opts.displayName.trim() ? opts.displayName.trim() : existing.display_name;
  let nextRoles: ReadonlySet<string> = existing.roles;
  if (opts.roles !== null) {
    const cleaned = new Set(opts.roles.map((r) => r.trim()).filter(Boolean));
    if (cleaned.size === 0) cleaned.add("user");
    nextRoles = cleaned;
  }
  let nextStatus: UserStatus = existing.status;
  if (opts.status !== null) {
    if (opts.status !== "active" && opts.status !== "disabled") {
      return errResult("validation_failed", 422, "status must be 'active' or 'disabled'.");
    }
    nextStatus = opts.status;
  }
  if (
    opts.targetUserId === opts.principal.actor_id &&
    (nextStatus !== "active" || !nextRoles.has("admin"))
  ) {
    return errResult(
      "forbidden",
      403,
      "Admins cannot disable or remove the admin role from their own account.",
    );
  }

  let nextPw: string | null = existing.password_hash;
  if (opts.password !== null) {
    const minLen = opts.minPasswordLength ?? DEFAULT_MIN_PASSWORD_LENGTH;
    try {
      validatePasswordStrength(opts.password, minLen);
      await checkPasswordNotBreached(opts.password, opts.breachChecker);
      nextPw = await hashPassword(opts.password, minLen);
    } catch (err) {
      return errResult("validation_failed", 422, (err as Error).message);
    }
  }

  const nowIso = utcNowIso();
  const updated = await opts.userStore.updateUser(
    opts.targetUserId,
    nextName,
    nextRoles,
    nextStatus,
    nextPw,
    nowIso,
  );
  if (!updated) {
    return errResult("not_found", 404, `User '${opts.targetUserId}' not found.`);
  }
  if (nextStatus === "disabled") {
    await opts.userStore.revokeTokensForUser(opts.targetUserId, null, nowIso);
  } else if (opts.password !== null) {
    await opts.userStore.revokeTokensForUser(opts.targetUserId, null, nowIso);
  }
  if (updated.roles.has("admin")) {
    await ensureBootstrapAdminRule(opts.storage, nowIso);
  }
  return okResult("updated", `Updated user '${updated.email}'.`, serializeUser(updated), 200);
}
