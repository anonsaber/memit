/**
 * Outbound email over JMAP (RFC 8620 core + RFC 8621 mail/submission).
 */

export const JMAP_TIMEOUT_SECONDS = 10.0;
export const JMAP_MAX_ATTEMPTS = 3;
export const JMAP_RETRY_DELAY_SECONDS = 0.5;
export const JMAP_SESSION_CACHE_TTL_SECONDS = 300.0;
export const JMAP_CAPABILITIES = [
  "urn:ietf:params:jmap:core",
  "urn:ietf:params:jmap:mail",
  "urn:ietf:params:jmap:submission",
] as const;
export const JMAP_MAIL_CAPABILITY = "urn:ietf:params:jmap:mail";

export class JmapMailError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "JmapMailError";
  }
}

export interface JmapTransport {
  getJson(
    url: string,
    headers: Record<string, string>,
    timeoutSeconds: number,
  ): Promise<[number, Record<string, unknown>]>;
  postJson(
    url: string,
    headers: Record<string, string>,
    payload: Record<string, unknown>,
    timeoutSeconds: number,
  ): Promise<[number, Record<string, unknown>]>;
}

function decodeJsonObject(text: string): Record<string, unknown> {
  try {
    const body = JSON.parse(text);
    return typeof body === "object" && body !== null && !Array.isArray(body)
      ? (body as Record<string, unknown>)
      : { raw_text: text };
  } catch {
    return { raw_text: text };
  }
}

export class FetchJmapTransport implements JmapTransport {
  async getJson(
    url: string,
    headers: Record<string, string>,
    timeoutSeconds: number,
  ): Promise<[number, Record<string, unknown>]> {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), Math.max(100, timeoutSeconds * 1000));
    try {
      const resp = await fetch(url, {
        method: "GET",
        headers,
        redirect: "error",
        signal: controller.signal,
      });
      return [resp.status, decodeJsonObject(await resp.text())];
    } finally {
      clearTimeout(timer);
    }
  }

  async postJson(
    url: string,
    headers: Record<string, string>,
    payload: Record<string, unknown>,
    timeoutSeconds: number,
  ): Promise<[number, Record<string, unknown>]> {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), Math.max(100, timeoutSeconds * 1000));
    try {
      const resp = await fetch(url, {
        method: "POST",
        headers,
        body: JSON.stringify(payload),
        redirect: "error",
        signal: controller.signal,
      });
      return [resp.status, decodeJsonObject(await resp.text())];
    } finally {
      clearTimeout(timer);
    }
  }
}

export function basicAuthHeader(username: string, password: string): string {
  const bytes = new TextEncoder().encode(`${username}:${password}`);
  let binary = "";
  for (let i = 0; i < bytes.length; i++) {
    binary += String.fromCharCode(bytes[i]);
  }
  return `Basic ${btoa(binary)}`;
}

export function parseJmapSession(
  session: Record<string, unknown>,
  expectedSessionUrl?: string,
): [string, string] {
  const apiUrl = session.apiUrl;
  if (typeof apiUrl !== "string" || !apiUrl) {
    throw new JmapMailError("JMAP session object has no apiUrl.");
  }
  let parsedApi: URL;
  try {
    parsedApi = new URL(apiUrl);
  } catch {
    throw new JmapMailError("JMAP session apiUrl is not a valid URL.");
  }
  if (parsedApi.username || parsedApi.password) {
    throw new JmapMailError("JMAP session apiUrl must not contain embedded credentials.");
  }
  if (expectedSessionUrl) {
    let parsedSession: URL;
    try {
      parsedSession = new URL(expectedSessionUrl);
    } catch {
      throw new JmapMailError("Configured JMAP sessionUrl is not a valid URL.");
    }
    if (parsedApi.origin !== parsedSession.origin) {
      throw new JmapMailError("JMAP session apiUrl origin does not match configured sessionUrl.");
    }
  } else if (parsedApi.protocol !== "https:" && parsedApi.hostname !== "localhost" && parsedApi.hostname !== "127.0.0.1") {
    throw new JmapMailError("JMAP session apiUrl must use https.");
  }
  const accounts = session.primaryAccounts;
  if (typeof accounts !== "object" || accounts === null || Array.isArray(accounts)) {
    throw new JmapMailError("JMAP session object has no primaryAccounts.");
  }
  const accountId = (accounts as Record<string, unknown>)[JMAP_MAIL_CAPABILITY];
  if (typeof accountId !== "string" || !accountId) {
    throw new JmapMailError("JMAP session object has no mail primary account.");
  }
  return [apiUrl, accountId];
}

function methodResult(
  body: Record<string, unknown>,
  methodName: string,
  callId: string,
): Record<string, unknown> {
  const responses = body.methodResponses;
  if (!Array.isArray(responses)) {
    throw new JmapMailError("JMAP response has no methodResponses.");
  }
  for (const entry of responses) {
    if (!Array.isArray(entry) || entry.length < 3) continue;
    const [name, result, entryCallId] = entry;
    if (entryCallId !== callId) continue;
    if (name === "error") {
      const errObj =
        typeof result === "object" && result !== null ? (result as Record<string, unknown>) : {};
      const errorType = typeof errObj.type === "string" ? errObj.type : "error";
      const description = typeof errObj.description === "string" ? errObj.description : "";
      const detail = description ? `: ${description}` : "";
      throw new JmapMailError(`JMAP ${methodName} failed (${errorType})${detail}`);
    }
    if (name === methodName && typeof result === "object" && result !== null) {
      return result as Record<string, unknown>;
    }
  }
  throw new JmapMailError(`JMAP response has no result for ${methodName} (${callId}).`);
}

function pickDraftsMailbox(result: Record<string, unknown>): string {
  const mailboxes = result.list;
  if (!Array.isArray(mailboxes)) {
    throw new JmapMailError("JMAP Mailbox/get returned no mailbox list.");
  }
  for (const mb of mailboxes) {
    if (
      typeof mb === "object" &&
      mb !== null &&
      (mb as Record<string, unknown>).role === "drafts" &&
      typeof (mb as Record<string, unknown>).id === "string"
    ) {
      return (mb as Record<string, unknown>).id as string;
    }
  }
  throw new JmapMailError("JMAP account has no mailbox with role 'drafts'.");
}

function pickIdentity(result: Record<string, unknown>, fromEmail: string): string {
  const identities = result.list;
  if (!Array.isArray(identities) || identities.length === 0) {
    throw new JmapMailError("JMAP account has no sending identity.");
  }
  const wanted = fromEmail.trim().toLowerCase();
  for (const ident of identities) {
    if (typeof ident !== "object" || ident === null) continue;
    const obj = ident as Record<string, unknown>;
    if (String(obj.email ?? "").trim().toLowerCase() === wanted && typeof obj.id === "string") {
      return obj.id;
    }
  }
  throw new JmapMailError(`JMAP account has no sending identity for '${fromEmail}'.`);
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

type JmapContext = readonly [string, string, string, string];

export class JmapMailSender {
  private readonly sessionUrl: string;
  private readonly username: string;
  private readonly password: string;
  private readonly _fromEmail: string;
  private readonly transport: JmapTransport;
  private readonly timeoutSeconds: number;
  private readonly maxAttempts: number;
  private readonly sessionCacheTtlMs: number;
  private cachedContext: JmapContext | null = null;
  private cachedContextExpiresAt = 0;

  constructor(opts: {
    sessionUrl: string;
    username: string;
    password: string;
    fromEmail?: string | null;
    transport?: JmapTransport | null;
    timeoutSeconds?: number;
    maxAttempts?: number;
    sessionCacheTtlSeconds?: number;
  }) {
    this.sessionUrl = opts.sessionUrl.trim();
    this.username = opts.username.trim();
    this.password = opts.password;
    this._fromEmail = (opts.fromEmail ?? "").trim() || this.username;
    this.transport = opts.transport ?? new FetchJmapTransport();
    this.timeoutSeconds = opts.timeoutSeconds ?? JMAP_TIMEOUT_SECONDS;
    this.maxAttempts = Math.max(1, opts.maxAttempts ?? JMAP_MAX_ATTEMPTS);
    this.sessionCacheTtlMs = Math.max(0, (opts.sessionCacheTtlSeconds ?? JMAP_SESSION_CACHE_TTL_SECONDS) * 1000);
  }

  get isConfigured(): boolean {
    return Boolean(this.sessionUrl && this.username && this.password);
  }

  get fromEmail(): string {
    return this._fromEmail;
  }

  private headers(): Record<string, string> {
    return {
      Authorization: basicAuthHeader(this.username, this.password),
      "Content-Type": "application/json",
      Accept: "application/json",
    };
  }

  private async call(
    method: "GET" | "POST",
    url: string,
    payload: Record<string, unknown> | null,
  ): Promise<Record<string, unknown>> {
    const hdrs = this.headers();
    let lastError: unknown = null;
    for (let attempt = 1; attempt <= this.maxAttempts; attempt++) {
      try {
        const [status, body] =
          method === "GET"
            ? await this.transport.getJson(url, hdrs, this.timeoutSeconds)
            : await this.transport.postJson(url, hdrs, payload ?? {}, this.timeoutSeconds);

        if (status === 401 || status === 403) {
          throw new JmapMailError(
            "JMAP authentication failed; check JMAP_USERNAME and JMAP_PASSWORD.",
          );
        }
        if (status === 404) {
          throw new JmapMailError(`JMAP endpoint not found: ${url}.`);
        }
        if (status === 429 || status >= 500) {
          lastError = new JmapMailError(`JMAP request failed with HTTP ${status}.`);
          console.warn(
            `JMAP ${method} ${url} returned HTTP ${status} (attempt ${attempt}/${this.maxAttempts})`,
          );
        } else if (status !== 200) {
          throw new JmapMailError(`JMAP request failed with HTTP ${status}.`);
        } else {
          return body;
        }
      } catch (err) {
        if (err instanceof JmapMailError) {
          throw err;
        }
        lastError = err;
        console.warn(
          `JMAP ${method} ${url} failed (attempt ${attempt}/${this.maxAttempts}): ${String(err)}`,
        );
      }

      if (attempt < this.maxAttempts) {
        const delayMs = JMAP_RETRY_DELAY_SECONDS * 1000 * attempt + Math.random() * 150;
        await sleep(delayMs);
      }
    }
    throw new JmapMailError(
      `JMAP request to ${url} failed after ${this.maxAttempts} attempts: ${String(lastError)}`,
    );
  }

  private async discoverMailboxAndIdentity(
    apiUrl: string,
    accountId: string,
  ): Promise<[string, string]> {
    const body = await this.call("POST", apiUrl, {
      using: [...JMAP_CAPABILITIES],
      methodCalls: [
        ["Mailbox/get", { accountId }, "m0"],
        ["Identity/get", { accountId }, "i0"],
      ],
    });
    const mailboxId = pickDraftsMailbox(methodResult(body, "Mailbox/get", "m0"));
    const identityId = pickIdentity(methodResult(body, "Identity/get", "i0"), this._fromEmail);
    return [mailboxId, identityId];
  }

  private async resolveContext(): Promise<[JmapContext, boolean]> {
    const now = Date.now();
    if (this.cachedContext && this.sessionCacheTtlMs > 0 && now < this.cachedContextExpiresAt) {
      return [this.cachedContext, true];
    }
    const session = await this.call("GET", this.sessionUrl, null);
    const [apiUrl, accountId] = parseJmapSession(session, this.sessionUrl);
    const [mailboxId, identityId] = await this.discoverMailboxAndIdentity(apiUrl, accountId);
    const ctx: JmapContext = [apiUrl, accountId, mailboxId, identityId];
    if (this.sessionCacheTtlMs > 0) {
      this.cachedContext = ctx;
      this.cachedContextExpiresAt = now + this.sessionCacheTtlMs;
    }
    return [ctx, false];
  }

  private async postEmailAndSubmission(
    ctx: JmapContext,
    recipient: string,
    subject: string,
    textBody: string,
  ): Promise<void> {
    const [apiUrl, accountId, mailboxId, identityId] = ctx;
    const result = await this.call("POST", apiUrl, {
      using: [...JMAP_CAPABILITIES],
      methodCalls: [
        [
          "Email/set",
          {
            accountId,
            create: {
              msg1: {
                mailboxIds: { [mailboxId]: true },
                from: [{ email: this._fromEmail }],
                to: [{ email: recipient }],
                subject,
                textBody: [{ partId: "text", type: "text/plain" }],
                bodyValues: { text: { value: textBody } },
              },
            },
          },
          "c1",
        ],
        [
          "EmailSubmission/set",
          {
            accountId,
            create: {
              sub1: {
                identityId,
                emailId: "#msg1",
                envelope: {
                  mailFrom: { email: this._fromEmail },
                  rcptTo: [{ email: recipient }],
                },
              },
            },
          },
          "c2",
        ],
      ],
    });
    const createdEmail =
      (methodResult(result, "Email/set", "c1").created as Record<string, unknown> | undefined) ?? {};
    if (!("msg1" in createdEmail)) {
      throw new JmapMailError("JMAP Email/set did not create the draft message.");
    }
    const createdSub =
      (methodResult(result, "EmailSubmission/set", "c2").created as
        | Record<string, unknown>
        | undefined) ?? {};
    if (!("sub1" in createdSub)) {
      throw new JmapMailError("JMAP EmailSubmission/set did not accept the message.");
    }
  }

  async sendMail(to: string, subject: string, textBody: string): Promise<void> {
    if (!this.isConfigured) {
      throw new JmapMailError(
        "Outbound email is not configured: set JMAP_SESSION_URL, JMAP_USERNAME, and JMAP_PASSWORD.",
      );
    }
    const recipient = to.trim();
    if (!recipient || !recipient.includes("@") || !subject || !textBody) {
      throw new Error("send_mail requires a recipient email, subject, and text body.");
    }
    const [ctx, fromCache] = await this.resolveContext();
    try {
      await this.postEmailAndSubmission(ctx, recipient, subject, textBody);
    } catch (err) {
      if (!(err instanceof JmapMailError) || !fromCache) {
        throw err;
      }
      this.cachedContext = null;
      this.cachedContextExpiresAt = 0;
      const [freshCtx] = await this.resolveContext();
      await this.postEmailAndSubmission(freshCtx, recipient, subject, textBody);
    }
  }
}

export function buildJmapMailSender(opts: {
  sessionUrl: string;
  username: string;
  password: string;
  fromEmail?: string | null;
  transport?: JmapTransport | null;
}): JmapMailSender | null {
  const sender = new JmapMailSender(opts);
  return sender.isConfigured ? sender : null;
}
