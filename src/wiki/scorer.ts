/**
 * Gemini Decisions API quality & evidence scorer + D1 scheduled batch scoring.
 *
 * // [PLANS]: 7. Add unattended agent maintenance and measure the end-to-end scenarios described in ACCEPTANCE.md.
 * // [ACCEPTANCE]: 8. Cloudflare free-tier resources are preferred.
 */

import { normalizeContractEnums } from "./contract";
import { FetchJsonPoster, type HttpJsonPoster } from "./review";
import { ensureD1PageScoresSchema } from "./storage/bootstrap";

// [ACCEPTANCE]: 8. Cloudflare free-tier resources are preferred. The MCP implementation prioritizes
// Python Workers and the official Python SDK. The LLM endpoint and model are configurable through
// an OpenAI-compatible interface.
// [PLANS]: 7. Add unattended agent maintenance and measure the end-to-end scenarios described in ACCEPTANCE.md.

/** Single-source default scorer model (gemini-decision-2, new Decisions generation). */
export const DEFAULT_SCORER_MODEL = "gemini-decision-2";

/** Models the scorer is compatible with; custom model IDs remain accepted via configuration. */
export const SUPPORTED_DECISION_MODELS = ["gemini-decision-2", "gemini-decision-1"] as const;

export type EvidenceTier = "first-hand-verified" | "partial-evidence" | "unverified-or-secondary";

export interface PageScoreOutcome {
  readonly status: "scored" | "unavailable";
  readonly scorer_model: string;
  readonly latency_ms: number;
  readonly overall_score: number;
  readonly evidence_score: number;
  readonly grounding_score: number;
  readonly freshness_score: number;
  readonly needs_maintenance_prob: number;
  readonly confidence: number;
  readonly evidence_tier: EvidenceTier;
  readonly guidance: string;
  readonly error_message: string;
}

export interface StoredPageScore {
  readonly page_id: string;
  readonly revision: number;
  readonly scorer_model: string;
  readonly overall_score: number;
  readonly evidence_score: number;
  readonly grounding_score: number;
  readonly freshness_score: number;
  readonly needs_maintenance_prob: number;
  readonly confidence: number;
  readonly scored_at: string;
  readonly next_review_at: string;
}

export interface PageScorer {
  scorePage(page: Record<string, unknown>): Promise<PageScoreOutcome>;
}

const DECISIONS_QUESTIONS: Record<string, unknown> = {
  evidence_first_hand: {
    type: "score",
    instructions:
      "Rate the strength of firsthand verified evidence in this Wiki page from 0 to 4.",
    criteria: [
      "0: No verifiable sources or purely ungrounded claims.",
      "1: Secondary/hearsay references only without direct observation or execution proof.",
      "2: Mixed sources with partial citations but no executed verification.",
      "3: Firsthand observation, file, or email sources with partial verification.",
      "4: Firsthand observation/file/email sources backed by [passed] execution verification and concrete command/log evidence.",
    ],
  },
  claim_grounding: {
    type: "score",
    instructions:
      "Rate how consistently claims, steps, decisions, and verification entries cite [^source_id] and match declared blocks/sources.",
    criteria: [
      "0: Claims lack citations or contradict sources.",
      "1: Sparse citations with major ungrounded steps.",
      "2: Moderately cited but missing evidence on key claims.",
      "3: Well cited across nearly all claims and steps.",
      "4: Every claim, step, and verification entry is tightly grounded in [^source_id] citations.",
    ],
  },
  freshness_and_validity: {
    type: "score",
    instructions:
      "Rate the clarity of applicability scope, review_by date, and review_basis for ongoing maintenance.",
    criteria: [
      "0: Missing or meaningless validity/applicability context.",
      "1: Vague applicability or unclear review_basis.",
      "2: Acceptable applicability with basic review_by/review_basis.",
      "3: Clear applicability, explicit limitations, and solid review_basis.",
      "4: Precise applicability scope, evidence-backed unknowns (if any), and actionable review_basis.",
    ],
  },
  needs_maintenance: {
    type: "noul",
    instructions:
      "Does this Wiki page need maintenance or additional firsthand verification due to weak evidence, missing verification, or staleness?",
    criteria: {
      true_description:
        "Evidence is secondary/unverified, key claims lack firsthand proof, or content appears stale.",
      false_description:
        "Page is well-grounded in firsthand verified evidence with clear validity.",
    },
  },
};

export function resolveDecisionsEndpoint(baseUrl: string): string {
  const clean = baseUrl.trim().replace(/\/+$/, "");
  if (!clean) {
    throw new Error("SCORER_BASE_URL is required.");
  }
  const parsed = new URL(clean);
  const host = parsed.hostname.toLowerCase();
  const isLocal = parsed.protocol === "http:" && (host === "localhost" || host === "127.0.0.1");
  if (parsed.protocol !== "https:" && !isLocal) {
    throw new Error("SCORER_BASE_URL must use https:// (or http://localhost in local dev).");
  }
  const stripped = clean
    .replace(/\/v1beta\/decisions$/i, "")
    .replace(/\/v1beta$/i, "")
    .replace(/\/decisions$/i, "");
  return `${stripped}/v1beta/decisions`;
}

function classifyEvidenceTier(evidenceScore: number): EvidenceTier {
  if (evidenceScore >= 3.2) return "first-hand-verified";
  if (evidenceScore >= 1.8) return "partial-evidence";
  return "unverified-or-secondary";
}

/**
 * Clamp a number into [min, max]. Pure; used to guarantee contract bounds
 * (rubric scores in [0, 4], probabilities in [0, 1]) across Decision 1 and
 * Decision 2 boundary values.
 */
export function clampNumber(value: number, min: number, max: number): number {
  // [ACCEPTANCE]: 7. Background maintenance supports unattended updates of content, tags and relationships.
  // Factual changes require evidence and automated review.
  return Math.min(max, Math.max(min, value));
}

/**
 * Parse the needs-maintenance probability from a Decisions `type: "noul"` answer.
 * Prefers `answer.noul` (gemini-decision-2 emits the full [0.0, 1.0] range, and exact 0/1 must be
 * preserved), falls back to `answer.score` (REST schemas/proxies that mirror noul into `score`),
 * then to the neutral 0.5.
 */
export function parseNoulProbability(answer: Record<string, unknown>): number {
  // [ACCEPTANCE]: 2. Both paths enforce authorization, structural and version checks, and automated LLM
  // content review before saving. Failure does not create a formal version.
  if (answer.noul !== undefined && answer.noul !== null) {
    return Number(answer.noul);
  }
  if (answer.score !== undefined && answer.score !== null) {
    return Number(answer.score);
  }
  return 0.5;
}

function buildScoringGuidance(tier: EvidenceTier, grounding: number, needsMaintProb: number): string {
  if (tier === "first-hand-verified" && grounding >= 3.0 && needsMaintProb < 0.5) {
    return "Strong firsthand verified evidence and solid [^source_id] grounding.";
  }
  if (tier !== "first-hand-verified") {
    return (
      "To improve score, attach firsthand observation/file/email sources and [passed] " +
      "execution verification with exact command/log evidence."
    );
  }
  return "Strengthen [^source_id] citations across all claims/steps or refresh review_by/review_basis.";
}

function round1(value: number): number {
  return Math.round(value * 10) / 10;
}

function addDaysIso(isoTimestamp: string, days: number): string {
  const dt = new Date(isoTimestamp);
  dt.setUTCDate(dt.getUTCDate() + days);
  return dt.toISOString().replace(/\.\d{3}Z$/, "Z");
}

function unavailableScore(model: string, started: number, message: string): PageScoreOutcome {
  return {
    status: "unavailable",
    scorer_model: model || "unconfigured",
    latency_ms: Math.round((performance.now() - started) * 1000) / 1000,
    overall_score: 0,
    evidence_score: 0,
    grounding_score: 0,
    freshness_score: 0,
    needs_maintenance_prob: 0,
    confidence: 0,
    evidence_tier: "unverified-or-secondary",
    guidance: "Configure SCORER_BASE_URL, SCORER_MODEL, and SCORER_API_KEY in /admin.",
    error_message: message,
  };
}

export class GeminiDecisionsScorer implements PageScorer {
  private readonly baseUrl: string;
  private readonly model: string;
  private readonly apiKey: string;
  private readonly poster: HttpJsonPoster;
  private readonly timeoutSeconds: number;

  constructor(opts: {
    baseUrl: string;
    model: string;
    apiKey: string;
    poster?: HttpJsonPoster;
    timeoutSeconds?: number;
  }) {
    this.baseUrl = opts.baseUrl.trim();
    this.model = opts.model.trim();
    this.apiKey = opts.apiKey.trim();
    this.poster = opts.poster ?? new FetchJsonPoster();
    this.timeoutSeconds = opts.timeoutSeconds ?? 20;
  }

  async scorePage(page: Record<string, unknown>): Promise<PageScoreOutcome> {
    const started = performance.now();
    if (!this.baseUrl || !this.model || !this.apiKey) {
      return unavailableScore(
        this.model,
        started,
        "Gemini Decisions scorer is not configured (missing URL, model, or API key).",
      );
    }

    let endpoint: string;
    try {
      endpoint = resolveDecisionsEndpoint(this.baseUrl);
    } catch (err) {
      return unavailableScore(this.model, started, String(err));
    }

    const payload = {
      model: this.model,
      input: JSON.stringify(page),
      questions: DECISIONS_QUESTIONS,
    };
    const headers = {
      "x-goog-api-key": this.apiKey,
      "Content-Type": "application/json",
    };

    let statusCode: number;
    let body: Record<string, unknown>;
    try {
      [statusCode, body] = await this.poster.postJson(
        endpoint,
        headers,
        payload,
        this.timeoutSeconds,
      );
    } catch (err) {
      return unavailableScore(this.model, started, `Transport error: ${String(err)}`);
    }

    if (statusCode !== 200) {
      return unavailableScore(
        this.model,
        started,
        `Upstream HTTP ${statusCode}: ${JSON.stringify(body.error ?? body)}`,
      );
    }

    const answers = body.answers as Record<string, Record<string, unknown>> | undefined;
    if (!answers || typeof answers !== "object") {
      return unavailableScore(this.model, started, "Missing 'answers' in Decisions response.");
    }

    const ev = answers.evidence_first_hand ?? {};
    const gr = answers.claim_grounding ?? {};
    const fr = answers.freshness_and_validity ?? {};
    const nm = answers.needs_maintenance ?? {};

    const rawEvidence = Number(ev.score ?? 0);
    const rawGrounding = Number(gr.score ?? 0);
    const rawFreshness = Number(fr.score ?? 0);
    const rawNeedsMaint = parseNoulProbability(nm);
    const rawConfidence =
      [ev.confidence, gr.confidence, fr.confidence, nm.confidence]
        .map((v) => Number(v ?? 0))
        .reduce((a, b) => a + b, 0) / 4;

    if (
      !Number.isFinite(rawEvidence) ||
      !Number.isFinite(rawGrounding) ||
      !Number.isFinite(rawFreshness) ||
      !Number.isFinite(rawNeedsMaint) ||
      !Number.isFinite(rawConfidence)
    ) {
      return unavailableScore(this.model, started, "Invalid numeric scores in Decisions response.");
    }

    // Clamp before computing derived values so contract bounds ([0, 100], [0, 1]) hold
    // even across Decision 1 / Decision 2 boundary values (0.0 / 1.0).
    // [ACCEPTANCE]: 7. Background maintenance supports unattended updates of content, tags and relationships.
    const evidenceScore = clampNumber(rawEvidence, 0, 4);
    const groundingScore = clampNumber(rawGrounding, 0, 4);
    const freshnessScore = clampNumber(rawFreshness, 0, 4);
    const needsMaintProb = clampNumber(rawNeedsMaint, 0, 1);
    const confidence = clampNumber(rawConfidence, 0, 1);

    const overallScore = round1(
      ((evidenceScore * 0.5 + groundingScore * 0.3 + freshnessScore * 0.2) / 4) * 100,
    );
    const tier = classifyEvidenceTier(evidenceScore);
    const latencyMs = Math.round((performance.now() - started) * 1000) / 1000;

    return {
      status: "scored",
      scorer_model: this.model,
      latency_ms: latencyMs,
      overall_score: overallScore,
      evidence_score: round1(evidenceScore),
      grounding_score: round1(groundingScore),
      freshness_score: round1(freshnessScore),
      needs_maintenance_prob: Math.round(needsMaintProb * 1000) / 1000,
      confidence: Math.round(confidence * 1000) / 1000,
      evidence_tier: tier,
      guidance: buildScoringGuidance(tier, groundingScore, needsMaintProb),
      error_message: "",
    };
  }
}

export class DynamicGeminiDecisionsScorer implements PageScorer {
  constructor(
    private readonly configProvider: () => Promise<[string, string, string]>,
    private readonly poster: HttpJsonPoster = new FetchJsonPoster(),
    private readonly timeoutSeconds = 20,
  ) {}

  async scorePage(page: Record<string, unknown>): Promise<PageScoreOutcome> {
    const [baseUrl, model, apiKey] = await this.configProvider();
    return new GeminiDecisionsScorer({
      baseUrl,
      model,
      apiKey,
      poster: this.poster,
      timeoutSeconds: this.timeoutSeconds,
    }).scorePage(page);
  }
}

export async function testGeminiDecisionsConnection(opts: {
  baseUrl: string;
  model: string;
  apiKey: string;
  poster?: HttpJsonPoster;
}): Promise<[boolean, string]> {
  const scorer = new GeminiDecisionsScorer({
    baseUrl: opts.baseUrl,
    model: opts.model,
    apiKey: opts.apiKey,
    poster: opts.poster,
    timeoutSeconds: 15,
  });
  const outcome = await scorer.scorePage({
    title: "Connection check",
    summary: "Self-test with firsthand execution evidence.",
    sources: [{ id: "obs-1", kind: "observation", ref: "cli", locator: "line 1" }],
    verification: ["[passed] Verified connectivity [^obs-1]"],
  });
  if (outcome.status !== "scored") {
    return [false, outcome.error_message];
  }
  return [true, `Connected (${outcome.scorer_model}): sample score ${outcome.overall_score}/100`];
}

export async function getStoredPageScore(
  db: D1Database,
  pageId: string,
): Promise<StoredPageScore | null> {
  try {
    const row = await db
      .prepare("SELECT * FROM page_scores WHERE page_id = ?")
      .bind(pageId)
      .first<Record<string, unknown>>();
    if (!row) return null;
    return {
      page_id: String(row.page_id),
      revision: Number(row.revision),
      scorer_model: String(row.scorer_model),
      overall_score: Number(row.overall_score),
      evidence_score: Number(row.evidence_score),
      grounding_score: Number(row.grounding_score),
      freshness_score: Number(row.freshness_score),
      needs_maintenance_prob: Number(row.needs_maintenance_prob),
      confidence: Number(row.confidence),
      scored_at: String(row.scored_at),
      next_review_at: String(row.next_review_at),
    };
  } catch (err) {
    if (String(err).includes("no such table")) return null;
    throw err;
  }
}

export async function upsertPageScore(
  db: D1Database,
  record: StoredPageScore,
): Promise<void> {
  await ensureD1PageScoresSchema(db);
  await db
    .prepare(
      `INSERT INTO page_scores (
        page_id, revision, scorer_model, overall_score,
        evidence_score, grounding_score, freshness_score,
        needs_maintenance_prob, confidence, scored_at, next_review_at
      ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
      ON CONFLICT(page_id) DO UPDATE SET
        revision = excluded.revision,
        scorer_model = excluded.scorer_model,
        overall_score = excluded.overall_score,
        evidence_score = excluded.evidence_score,
        grounding_score = excluded.grounding_score,
        freshness_score = excluded.freshness_score,
        needs_maintenance_prob = excluded.needs_maintenance_prob,
        confidence = excluded.confidence,
        scored_at = excluded.scored_at,
        next_review_at = excluded.next_review_at`,
    )
    .bind(
      record.page_id,
      record.revision,
      record.scorer_model,
      record.overall_score,
      record.evidence_score,
      record.grounding_score,
      record.freshness_score,
      record.needs_maintenance_prob,
      record.confidence,
      record.scored_at,
      record.next_review_at,
    )
    .run();
}

export interface BatchScoringSummary {
  readonly scored_count: number;
  readonly failed_count: number;
  readonly skipped_unconfigured: boolean;
}

export async function runScheduledPageScoringBatch(opts: {
  db: D1Database;
  scorer: PageScorer;
  batchSize: number;
  nowIso: string;
}): Promise<BatchScoringSummary> {
  await ensureD1PageScoresSchema(opts.db);
  const limit = Math.min(50, Math.max(1, Math.floor(opts.batchSize)));
  const due = await opts.db
    .prepare(
      `SELECT p.page_id, p.current_revision, r.payload_json
       FROM pages p
       JOIN page_revisions r ON r.page_id = p.page_id AND r.revision = p.current_revision
       LEFT JOIN page_scores s ON s.page_id = p.page_id
       WHERE p.deleted_at IS NULL
         AND (s.page_id IS NULL OR s.revision < p.current_revision OR s.next_review_at <= ?)
       ORDER BY COALESCE(s.scored_at, '') ASC, p.updated_at ASC
       LIMIT ?`,
    )
    .bind(opts.nowIso, limit)
    .all<{ page_id: string; current_revision: number; payload_json: string }>();

  let scoredCount = 0;
  let failedCount = 0;
  for (const row of due.results ?? []) {
    let pageObj: Record<string, unknown>;
    try {
      pageObj = normalizeContractEnums(
        JSON.parse(row.payload_json) as Record<string, unknown>,
      );
    } catch {
      failedCount++;
      continue;
    }
    const outcome = await opts.scorer.scorePage(pageObj);
    if (outcome.status !== "scored") {
      if (outcome.scorer_model === "unconfigured" || outcome.error_message.includes("not configured")) {
        return { scored_count: scoredCount, failed_count: failedCount, skipped_unconfigured: true };
      }
      failedCount++;
      continue;
    }
    await upsertPageScore(opts.db, {
      page_id: row.page_id,
      revision: Number(row.current_revision),
      scorer_model: outcome.scorer_model,
      overall_score: outcome.overall_score,
      evidence_score: outcome.evidence_score,
      grounding_score: outcome.grounding_score,
      freshness_score: outcome.freshness_score,
      needs_maintenance_prob: outcome.needs_maintenance_prob,
      confidence: outcome.confidence,
      scored_at: opts.nowIso,
      next_review_at: addDaysIso(opts.nowIso, 30),
    });
    scoredCount++;
  }
  return { scored_count: scoredCount, failed_count: failedCount, skipped_unconfigured: false };
}
