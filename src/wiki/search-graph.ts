/**
 * Permission-aware symptom/task search, similarity matching, and knowledge graph traversal.
 */

import type { Principal } from "./auth/identity";
import { Action, type AccessRule, type PageAccessContext, evaluateAccess } from "./auth/policy";
import { extractAllRelations, iterAllBlocks } from "./contract";
import type { PageSummary, QueryStore, StoredPageState, WikiStorage } from "./storage/types";
import {
  COSINE_FLOOR,
  SIMILAR_COSINE_FLOOR,
  SIMILAR_VECTOR_WEIGHT,
  type VectorIndex,
  type VectorMatch,
  classifyQuery,
  rrfMerge,
} from "./vector-index";

export const STRONG_SIMILAR_SCORE = 35.0;
export const STRONG_SIMILAR_COSINE = 0.85;
export const WEAK_SIMILAR_SCORE = 12.0;

export function isStrongSimilar(match: Record<string, unknown>): boolean {
  const semantic = match.semantic_score;
  return (
    Number(match.score) >= STRONG_SIMILAR_SCORE ||
    (typeof semantic === "number" && semantic >= STRONG_SIMILAR_COSINE)
  );
}

export function splitSimilarMatches(
  matches: readonly Record<string, unknown>[],
): [Record<string, unknown>[], Record<string, unknown>[]] {
  const strong = matches.filter((m) => isStrongSimilar(m)).map((m) => ({ ...m }));
  const weak = matches
    .filter((m) => !isStrongSimilar(m) && Number(m.score) >= WEAK_SIMILAR_SCORE)
    .map((m) => ({ ...m }));
  return [strong, weak];
}

const WORD_RE = /[a-z0-9_./:-]+|[\u4e00-\u9fff]+/gi;

export function tokenizeText(raw: string): Set<string> {
  const tokens = new Set<string>();
  const matches = raw.toLowerCase().match(WORD_RE) ?? [];
  for (const m of matches) {
    const code = m.charCodeAt(0);
    if (code >= 0x4e00 && code <= 0x9fff) {
      tokens.add(m);
      if (m.length >= 2) {
        for (let i = 0; i < m.length - 1; i++) {
          tokens.add(m.slice(i, i + 2));
        }
      }
    } else {
      tokens.add(m);
    }
  }
  return tokens;
}

function pageContext(state: StoredPageState): PageAccessContext {
  const payload = state.latest_payload;
  const cats = Array.isArray(payload.categories) ? payload.categories.map(String) : [];
  const tags = Array.isArray(payload.tags) ? payload.tags.map(String) : [];
  return {
    page_id: state.page_id,
    policy_ref: state.policy_ref,
    categories: new Set(cats),
    tags: new Set(tags),
    read_restricted: state.read_restricted,
  };
}

function filterReadablePages(
  pages: readonly StoredPageState[],
  rules: readonly AccessRule[],
  principal: Principal,
  sourceIp: string | null,
): StoredPageState[] {
  return pages.filter(
    (state) => evaluateAccess(rules, principal, Action.READ, pageContext(state), sourceIp).allowed,
  );
}

function extractFieldTexts(payload: Record<string, unknown>): Record<string, string> {
  const joinArr = (k: string) =>
    Array.isArray(payload[k]) ? (payload[k] as unknown[]).map(String).join(" ") : "";
  const blocksText = iterAllBlocks(payload)
    .filter((b) => b.kind === "text" || b.kind === "code")
    .map((b) => String(b.text ?? b.code ?? ""))
    .join(" ");
  return {
    title: String(payload.title ?? ""),
    symptoms: joinArr("symptoms"),
    search_phrases: joinArr("search_phrases"),
    tags: joinArr("tags"),
    summary: String(payload.summary ?? ""),
    prerequisites: joinArr("prerequisites"),
    constraints: joinArr("constraints"),
    decisions: joinArr("decisions"),
    blocks: blocksText,
  };
}

const FIELD_WEIGHTS: Record<string, number> = {
  symptoms: 4.0,
  search_phrases: 3.0,
  title: 3.0,
  tags: 2.5,
  summary: 2.0,
  prerequisites: 1.5,
  constraints: 1.5,
  decisions: 1.5,
  blocks: 1.0,
};

type FieldData = Record<string, [string, Set<string>]>;

function extractFieldData(payload: Record<string, unknown>): FieldData {
  const buckets = extractFieldTexts(payload);
  const out: FieldData = {};
  for (const [name, content] of Object.entries(buckets)) {
    out[name] = [content.toLowerCase(), tokenizeText(content)];
  }
  return out;
}

function unionSets<T>(...sets: readonly ReadonlySet<T>[]): Set<T> {
  const out = new Set<T>();
  for (const s of sets) {
    for (const v of s) out.add(v);
  }
  return out;
}

function intersectCount<T>(a: ReadonlySet<T>, b: ReadonlySet<T>): number {
  let count = 0;
  for (const v of a) {
    if (b.has(v)) count++;
  }
  return count;
}

function intersectSorted(a: ReadonlySet<string>, b: ReadonlySet<string>): string[] {
  const out: string[] = [];
  for (const v of a) {
    if (b.has(v)) out.push(v);
  }
  return out.sort();
}

function similarTokens(fieldData: FieldData): Set<string> {
  return unionSets(fieldData.title[1], fieldData.tags[1], fieldData.search_phrases[1]);
}

function scorePageAgainstQuery(
  payload: Record<string, unknown>,
  queryTokens: ReadonlySet<string>,
  rawQueryLower: string,
  fieldData?: FieldData,
): [number, string[]] {
  const data = fieldData ?? extractFieldData(payload);
  let score = 0;
  const matchedFields: string[] = [];

  for (const [fieldName, [contentLower, tokens]] of Object.entries(data)) {
    if (!contentLower) continue;
    const weight = FIELD_WEIGHTS[fieldName] ?? 1.0;
    const overlap = intersectCount(queryTokens, tokens);
    let fieldScore = overlap * weight;
    if (rawQueryLower && contentLower.includes(rawQueryLower)) {
      fieldScore += weight * 2.0;
    }
    if (fieldScore > 0) {
      score += fieldScore;
      matchedFields.push(fieldName);
    }
  }
  return [Math.round(score * 1000) / 1000, matchedFields];
}

function summaryContext(summary: PageSummary): PageAccessContext {
  return {
    page_id: summary.page_id,
    policy_ref: summary.policy_ref,
    categories: new Set(),
    tags: new Set(summary.tags),
    read_restricted: summary.read_restricted,
  };
}

function needsFullPages(rules: readonly AccessRule[]): boolean {
  return rules.some((r) => r.categories.size > 0);
}

async function ftsSearchBranch(
  queryStore: QueryStore,
  rules: readonly AccessRule[],
  principal: Principal,
  sourceIp: string | null,
  cleanQuery: string,
  limit: number,
): Promise<
  [Array<[number, StoredPageState, string[]]>, Map<string, FieldData>, StoredPageState[]]
> {
  const ftsCandidates = await queryStore.searchActivePagesFts(cleanQuery, Math.max(limit * 4, 25));
  const candidatePages =
    ftsCandidates.length > 0 ? ftsCandidates : await queryStore.listActivePages();
  const readable = filterReadablePages(candidatePages, rules, principal, sourceIp);

  const queryTokens = tokenizeText(cleanQuery);
  const rawLower = cleanQuery.toLowerCase();

  const fieldDataById = new Map<string, FieldData>();
  for (const state of readable) {
    fieldDataById.set(state.page_id, extractFieldData(state.latest_payload));
  }

  const scored: Array<[number, StoredPageState, string[]]> = [];
  for (const state of readable) {
    const [score, matched] = scorePageAgainstQuery(
      state.latest_payload,
      queryTokens,
      rawLower,
      fieldDataById.get(state.page_id),
    );
    if (score > 0) {
      scored.push([score, state, matched]);
    }
  }
  scored.sort((a, b) => {
    if (b[0] !== a[0]) return b[0] - a[0];
    return a[1].page_id < b[1].page_id ? -1 : a[1].page_id > b[1].page_id ? 1 : 0;
  });
  return [scored, fieldDataById, readable];
}

async function safeQueryText(vectorIndex: VectorIndex, text: string): Promise<VectorMatch[]> {
  try {
    return await vectorIndex.queryText(text);
  } catch (err) {
    console.warn("Vector query failed, continuing without it:", err);
    return [];
  }
}

type VectorDisplayTuple = [string, number, readonly string[], string, string];

async function vectorSearchBranch(
  queryStore: QueryStore,
  rules: readonly AccessRule[],
  principal: Principal,
  sourceIp: string | null,
  cleanQuery: string,
  vectorIndex: VectorIndex,
): Promise<
  [
    Map<string, VectorMatch>,
    Map<string, VectorDisplayTuple>,
    Map<string, [Set<string>, Set<string>]>,
  ]
> {
  const raw = await safeQueryText(vectorIndex, cleanQuery);
  const kept = raw.filter((m) => m.score >= COSINE_FLOOR);
  if (kept.length === 0) {
    return [new Map(), new Map(), new Map()];
  }

  const display = new Map<string, VectorDisplayTuple>();
  const signals = new Map<string, [Set<string>, Set<string>]>();
  const readableIds = new Set<string>();

  if (needsFullPages(rules)) {
    const readable = filterReadablePages(
      await queryStore.listActivePages(),
      rules,
      principal,
      sourceIp,
    );
    for (const state of readable) {
      readableIds.add(state.page_id);
      const payload = state.latest_payload;
      const tags = Array.isArray(payload.tags) ? payload.tags.map((t) => String(t).toLowerCase()) : [];
      display.set(state.page_id, [
        state.title,
        state.current_revision,
        state.page_kind,
        String(payload.summary ?? ""),
        String(payload.review_by ?? ""),
      ]);
      signals.set(state.page_id, [new Set(tags), similarTokens(extractFieldData(payload))]);
    }
  } else {
    const summaries = await queryStore.listActivePageSummaries();
    for (const s of summaries) {
      if (evaluateAccess(rules, principal, Action.READ, summaryContext(s), sourceIp).allowed) {
        readableIds.add(s.page_id);
        display.set(s.page_id, [
          s.title,
          s.current_revision,
          s.page_kind,
          s.summary,
          s.review_by,
        ]);
        signals.set(s.page_id, [
          new Set(s.tags.map((t) => t.toLowerCase())),
          unionSets(
            tokenizeText(s.title),
            tokenizeText(s.symptoms_text),
            tokenizeText(s.phrases_text),
          ),
        ]);
      }
    }
  }

  const matches = new Map<string, VectorMatch>();
  const filteredDisplay = new Map<string, VectorDisplayTuple>();
  const filteredSignals = new Map<string, [Set<string>, Set<string>]>();
  for (const m of kept) {
    if (readableIds.has(m.page_id)) {
      matches.set(m.page_id, m);
      filteredDisplay.set(m.page_id, display.get(m.page_id)!);
      filteredSignals.set(m.page_id, signals.get(m.page_id)!);
    }
  }
  return [matches, filteredDisplay, filteredSignals];
}

function todayUtcYmd(): string {
  return new Date().toISOString().slice(0, 10);
}

export async function searchWikiPages(opts: {
  storage: WikiStorage;
  queryStore: QueryStore;
  principal: Principal;
  sourceIp: string | null;
  query: string;
  limit: number;
  vectorIndex?: VectorIndex | null;
}): Promise<Record<string, unknown>> {
  const cleanQuery = opts.query.trim();
  if (!cleanQuery) {
    return { query: "", count: 0, results: [] };
  }

  const rules = await opts.storage.listAccessRules();
  const vectorIndex = opts.vectorIndex ?? null;
  let route = vectorIndex ? classifyQuery(cleanQuery) : "exact";

  let ftsScored: Array<[number, StoredPageState, string[]]> = [];
  let fieldDataById = new Map<string, FieldData>();
  let readable: StoredPageState[] = [];
  let vectorById = new Map<string, VectorMatch>();
  let vectorDisplay = new Map<string, VectorDisplayTuple>();
  let vectorSignals = new Map<string, [Set<string>, Set<string>]>();

  if (route === "both" && vectorIndex) {
    const [ftsRes, vecRes] = await Promise.all([
      ftsSearchBranch(opts.queryStore, rules, opts.principal, opts.sourceIp, cleanQuery, opts.limit),
      vectorSearchBranch(
        opts.queryStore,
        rules,
        opts.principal,
        opts.sourceIp,
        cleanQuery,
        vectorIndex,
      ),
    ]);
    [ftsScored, fieldDataById, readable] = ftsRes;
    [vectorById, vectorDisplay, vectorSignals] = vecRes;
  } else if (route === "semantic" && vectorIndex) {
    [vectorById, vectorDisplay, vectorSignals] = await vectorSearchBranch(
      opts.queryStore,
      rules,
      opts.principal,
      opts.sourceIp,
      cleanQuery,
      vectorIndex,
    );
    if (vectorById.size === 0) {
      [ftsScored, fieldDataById, readable] = await ftsSearchBranch(
        opts.queryStore,
        rules,
        opts.principal,
        opts.sourceIp,
        cleanQuery,
        opts.limit,
      );
      route = "exact";
    }
  } else {
    [ftsScored, fieldDataById, readable] = await ftsSearchBranch(
      opts.queryStore,
      rules,
      opts.principal,
      opts.sourceIp,
      cleanQuery,
      opts.limit,
    );
  }

  const ftsById = new Map<string, StoredPageState>();
  const ftsMatched = new Map<string, string[]>();
  const ftsIds: string[] = [];
  for (const [, state, matched] of ftsScored) {
    ftsById.set(state.page_id, state);
    ftsMatched.set(state.page_id, matched);
    ftsIds.push(state.page_id);
  }
  const vecIds = [...vectorById.keys()].sort((a, b) => {
    const diff = vectorById.get(b)!.score - vectorById.get(a)!.score;
    if (diff !== 0) return diff;
    return a < b ? -1 : a > b ? 1 : 0;
  });

  let orderedIds: string[];
  const scores = new Map<string, number>();
  if (ftsScored.length > 0 && vectorById.size > 0) {
    const merged = rrfMerge([ftsIds, vecIds]);
    orderedIds = merged.map(([pid]) => pid);
    for (const [pid, sc] of merged) {
      scores.set(pid, Math.round(sc * 10000) / 10000);
    }
  } else if (vectorById.size > 0) {
    orderedIds = vecIds;
    for (const pid of vecIds) {
      scores.set(pid, Math.round(vectorById.get(pid)!.score * 10000) / 10000);
    }
  } else {
    orderedIds = ftsIds;
    for (const [sc, state] of ftsScored) {
      scores.set(state.page_id, sc);
    }
  }

  const universe = new Map<string, [Set<string>, Set<string>]>();
  for (const state of readable) {
    const tags = Array.isArray(state.latest_payload.tags)
      ? state.latest_payload.tags.map((t) => String(t).toLowerCase())
      : [];
    universe.set(state.page_id, [new Set(tags), similarTokens(fieldDataById.get(state.page_id)!)]);
  }
  for (const [pid, sig] of vectorSignals.entries()) {
    if (!universe.has(pid)) universe.set(pid, sig);
  }

  const today = todayUtcYmd();
  const bounded = Math.max(1, Math.min(opts.limit, 50));
  const results: Record<string, unknown>[] = [];
  for (const pageId of orderedIds.slice(0, bounded)) {
    let title: string;
    let revision: number;
    let pageKind: readonly string[];
    let summary: string;
    let reviewBy: string;
    let matchedFields: string[];
    const ftsState = ftsById.get(pageId);
    if (ftsState) {
      title = ftsState.title;
      revision = ftsState.current_revision;
      pageKind = ftsState.page_kind;
      summary = String(ftsState.latest_payload.summary ?? "");
      reviewBy = String(ftsState.latest_payload.review_by ?? "");
      matchedFields = [...(ftsMatched.get(pageId) ?? [])];
    } else {
      [title, revision, pageKind, summary, reviewBy] = vectorDisplay.get(pageId)!;
      matchedFields = [];
    }
    if (vectorById.has(pageId)) {
      matchedFields.push("semantic");
    }

    const [pageTags, pageTokens] = universe.get(pageId)!;
    const similarIds: string[] = [];
    for (const [other, [otherTags, otherTokens]] of universe.entries()) {
      if (other === pageId) continue;
      if (
        intersectCount(pageTags, otherTags) > 0 ||
        intersectCount(pageTokens, otherTokens) >= 2
      ) {
        similarIds.push(other);
      }
    }
    similarIds.sort();

    results.push({
      page_id: pageId,
      revision,
      title,
      page_kind: pageKind,
      summary,
      review_by: reviewBy,
      review_by_reached: reviewBy <= today,
      score: scores.get(pageId) ?? 0,
      matched_fields: matchedFields,
      similar_page_ids: similarIds,
    });
  }

  return { query: cleanQuery, count: results.length, results };
}

function scoreSimilarCandidate(
  candidateTitleTokens: ReadonlySet<string>,
  candidateSymptomTokens: ReadonlySet<string>,
  candidatePhraseTokens: ReadonlySet<string>,
  candidateTags: ReadonlySet<string>,
  title: string,
  symptomsText: string,
  phrasesText: string,
  tags: readonly string[],
): [number, string[]] {
  const reasons: string[] = [];
  let score = 0;

  const sharedTags = intersectSorted(
    candidateTags,
    new Set(tags.map((t) => String(t).toLowerCase())),
  );
  if (sharedTags.length > 0) {
    score += sharedTags.length * 2.0;
    reasons.push(`Shared tags: ${JSON.stringify(sharedTags)}`);
  }

  const sharedTitle = intersectSorted(candidateTitleTokens, tokenizeText(title));
  if (sharedTitle.length > 0) {
    score += sharedTitle.length * 2.5;
    reasons.push(`Overlapping title terms: ${JSON.stringify(sharedTitle.slice(0, 5))}`);
  }

  const sharedSymptoms = intersectSorted(candidateSymptomTokens, tokenizeText(symptomsText));
  if (sharedSymptoms.length > 0) {
    score += sharedSymptoms.length * 3.0;
    reasons.push(`Matching symptom terms: ${JSON.stringify(sharedSymptoms.slice(0, 5))}`);
  }

  const sharedPhrases = intersectSorted(candidatePhraseTokens, tokenizeText(phrasesText));
  if (sharedPhrases.length > 0) {
    score += sharedPhrases.length * 2.5;
    reasons.push(`Matching search phrases: ${JSON.stringify(sharedPhrases.slice(0, 5))}`);
  }

  return [score, reasons];
}

export async function findSimilarWikiPages(opts: {
  storage: WikiStorage;
  queryStore: QueryStore;
  principal: Principal;
  sourceIp: string | null;
  title: string;
  symptoms: readonly string[];
  searchPhrases: readonly string[];
  tags: readonly string[];
  limit: number;
  vectorIndex?: VectorIndex | null;
}): Promise<Record<string, unknown>> {
  const rules = await opts.storage.listAccessRules();
  const candidateTitleTokens = tokenizeText(opts.title);
  const candidateSymptomTokens = tokenizeText(opts.symptoms.join(" "));
  const candidatePhraseTokens = tokenizeText(opts.searchPhrases.join(" "));
  const candidateTags = new Set(
    opts.tags.map((t) => t.trim().toLowerCase()).filter(Boolean),
  );
  const similarQueryText = [opts.title, opts.symptoms.join(" "), opts.searchPhrases.join(" ")]
    .filter((p) => p.trim().length > 0)
    .join("\n");

  const vectorIndex = opts.vectorIndex ?? null;
  let rawVector: VectorMatch[] = [];
  type ScoredInput = [string, string, number, string, string, string, readonly string[]];
  let scoredInputs: ScoredInput[];

  if (needsFullPages(rules)) {
    let candidatePages: StoredPageState[];
    if (vectorIndex) {
      [candidatePages, rawVector] = await Promise.all([
        opts.queryStore.listActivePages(),
        safeQueryText(vectorIndex, similarQueryText),
      ]);
    } else {
      candidatePages = await opts.queryStore.listActivePages();
    }
    const readable = filterReadablePages(candidatePages, rules, opts.principal, opts.sourceIp);
    scoredInputs = readable.map((st) => [
      st.page_id,
      st.title,
      st.current_revision,
      String(st.latest_payload.review_by ?? ""),
      Array.isArray(st.latest_payload.symptoms)
        ? st.latest_payload.symptoms.map(String).join(" ")
        : "",
      Array.isArray(st.latest_payload.search_phrases)
        ? st.latest_payload.search_phrases.map(String).join(" ")
        : "",
      Array.isArray(st.latest_payload.tags) ? st.latest_payload.tags.map(String) : [],
    ]);
  } else {
    let summaries: PageSummary[];
    if (vectorIndex) {
      [summaries, rawVector] = await Promise.all([
        opts.queryStore.listActivePageSummaries(),
        safeQueryText(vectorIndex, similarQueryText),
      ]);
    } else {
      summaries = await opts.queryStore.listActivePageSummaries();
    }
    const readableSummaries = summaries.filter(
      (s) =>
        evaluateAccess(rules, opts.principal, Action.READ, summaryContext(s), opts.sourceIp)
          .allowed,
    );
    scoredInputs = readableSummaries.map((s) => [
      s.page_id,
      s.title,
      s.current_revision,
      s.review_by,
      s.symptoms_text,
      s.phrases_text,
      s.tags,
    ]);
  }

  const readableIds = new Set(scoredInputs.map((r) => r[0]));
  const vectorScores = new Map<string, number>();
  for (const m of rawVector) {
    if (readableIds.has(m.page_id) && m.score >= SIMILAR_COSINE_FLOOR) {
      vectorScores.set(m.page_id, m.score);
    }
  }

  const matches: Record<string, unknown>[] = [];
  for (const [pageId, titleOut, revision, reviewBy, sigSymptoms, sigPhrases, sigTags] of scoredInputs) {
    let [score, reasons] = scoreSimilarCandidate(
      candidateTitleTokens,
      candidateSymptomTokens,
      candidatePhraseTokens,
      candidateTags,
      titleOut,
      sigSymptoms,
      sigPhrases,
      sigTags,
    );
    const vecScore = vectorScores.get(pageId);
    if (vecScore !== undefined) {
      score += SIMILAR_VECTOR_WEIGHT * (vecScore - SIMILAR_COSINE_FLOOR);
      reasons.push(`Semantic similarity: ${vecScore.toFixed(2)}`);
    }
    if (score > 0) {
      matches.push({
        page_id: pageId,
        title: titleOut,
        revision,
        review_by: reviewBy,
        score: Math.round(score * 1000) / 1000,
        semantic_score: vecScore !== undefined ? Math.round(vecScore * 1000) / 1000 : null,
        reasons,
      });
    }
  }

  matches.sort((a, b) => {
    const diff = Number(b.score) - Number(a.score);
    if (diff !== 0) return diff;
    return String(a.page_id) < String(b.page_id) ? -1 : 1;
  });
  const bounded = matches.slice(0, Math.max(1, Math.min(opts.limit, 20)));
  return {
    similar_count: bounded.length,
    similar_pages: bounded,
    recommendation:
      bounded.length > 0
        ? "Review similar_pages and consider amending an existing page instead of creating a duplicate."
        : "No similar existing readable pages detected.",
  };
}

export async function findPagesByTags(opts: {
  storage: WikiStorage;
  queryStore: QueryStore;
  principal: Principal;
  sourceIp: string | null;
  tags: readonly string[];
  matchMode: "all" | "any";
  limit: number;
}): Promise<Record<string, unknown>> {
  const cleanTags = [
    ...new Set(opts.tags.map((t) => String(t).trim().toLowerCase()).filter(Boolean)),
  ];
  if (cleanTags.length === 0) {
    return { tags: [], match: opts.matchMode, count: 0, pages: [], related_tags: [] };
  }

  const bounded = Math.max(1, Math.min(opts.limit, 100));
  const rules = await opts.storage.listAccessRules();
  const candidates = await opts.queryStore.findActivePagesByTags(
    cleanTags,
    opts.matchMode,
    bounded * 4,
  );
  const readable = filterReadablePages(candidates, rules, opts.principal, opts.sourceIp).slice(
    0,
    bounded,
  );

  const today = todayUtcYmd();
  const querySet = new Set(cleanTags);
  const coOccurrence = new Map<string, number>();
  const pagesOut: Record<string, unknown>[] = [];

  for (const state of readable) {
    const payload = state.latest_payload;
    const pageTags = Array.isArray(payload.tags) ? payload.tags.map(String) : [];
    for (const t of pageTags) {
      if (!querySet.has(t)) {
        coOccurrence.set(t, (coOccurrence.get(t) ?? 0) + 1);
      }
    }
    const reviewBy = String(payload.review_by ?? "");
    pagesOut.push({
      page_id: state.page_id,
      revision: state.current_revision,
      title: state.title,
      page_kind: state.page_kind,
      summary: String(payload.summary ?? ""),
      tags: pageTags,
      review_by: reviewBy,
      review_by_reached: reviewBy <= today,
    });
  }

  const relatedTags = [...coOccurrence.entries()]
    .sort((a, b) => (b[1] !== a[1] ? b[1] - a[1] : a[0] < b[0] ? -1 : 1))
    .slice(0, 30)
    .map(([tag, count]) => ({ tag, count }));

  return {
    tags: cleanTags,
    match: opts.matchMode,
    count: pagesOut.length,
    pages: pagesOut,
    related_tags: relatedTags,
  };
}

export async function listWikiTags(opts: {
  storage: WikiStorage;
  queryStore: QueryStore;
  principal: Principal;
  sourceIp: string | null;
  prefix: string | null;
  limit: number;
}): Promise<Record<string, unknown>> {
  const rules = await opts.storage.listAccessRules();
  const cleanPrefix = (opts.prefix ?? "").trim().toLowerCase();
  const counts = new Map<string, number>();

  if (needsFullPages(rules)) {
    const readable = filterReadablePages(
      await opts.queryStore.listActivePages(),
      rules,
      opts.principal,
      opts.sourceIp,
    );
    for (const state of readable) {
      const tags = Array.isArray(state.latest_payload.tags) ? state.latest_payload.tags : [];
      for (const rawTag of tags) {
        const tag = String(rawTag);
        if (!cleanPrefix || tag.startsWith(cleanPrefix)) {
          counts.set(tag, (counts.get(tag) ?? 0) + 1);
        }
      }
    }
  } else {
    const summaries = await opts.queryStore.listActivePageSummaries();
    for (const summary of summaries) {
      if (
        !evaluateAccess(rules, opts.principal, Action.READ, summaryContext(summary), opts.sourceIp)
          .allowed
      ) {
        continue;
      }
      for (const tag of summary.tags) {
        if (!cleanPrefix || tag.startsWith(cleanPrefix)) {
          counts.set(tag, (counts.get(tag) ?? 0) + 1);
        }
      }
    }
  }

  const bounded = Math.max(1, Math.min(opts.limit, 200));
  const items = [...counts.entries()]
    .sort((a, b) => (b[1] !== a[1] ? b[1] - a[1] : a[0] < b[0] ? -1 : 1))
    .slice(0, bounded)
    .map(([tag, page_count]) => ({ tag, page_count }));

  return { prefix: cleanPrefix, count: items.length, tags: items };
}

export async function queryWikiGraph(opts: {
  storage: WikiStorage;
  queryStore: QueryStore;
  principal: Principal;
  sourceIp: string | null;
  rootPageId: string | null;
  depth: number;
  includeTagLinks?: boolean;
}): Promise<Record<string, unknown>> {
  const includeTagLinks = opts.includeTagLinks ?? true;
  const rules = await opts.storage.listAccessRules();
  const today = todayUtcYmd();
  const nodeMeta = new Map<string, Record<string, unknown>>();
  let relationTriples: [string, string, string][] = [];

  if (needsFullPages(rules)) {
    const readable = filterReadablePages(
      await opts.queryStore.listActivePages(),
      rules,
      opts.principal,
      opts.sourceIp,
    );
    for (const state of readable) {
      const payload = state.latest_payload;
      const reviewBy = String(payload.review_by ?? "");
      nodeMeta.set(state.page_id, {
        page_id: state.page_id,
        title: state.title,
        page_kind: state.page_kind,
        revision: state.current_revision,
        tags: Array.isArray(payload.tags) ? [...payload.tags] : [],
        categories: Array.isArray(payload.categories) ? [...payload.categories] : [],
        review_by: reviewBy,
        review_by_reached: reviewBy <= today,
      });
      for (const [relType, target] of extractAllRelations(payload)) {
        relationTriples.push([state.page_id, relType, target]);
      }
    }
  } else {
    const [summaries, allRelations] = await Promise.all([
      opts.queryStore.listActivePageSummaries(),
      opts.queryStore.listActivePageRelations(),
    ]);
    for (const summary of summaries) {
      if (
        evaluateAccess(rules, opts.principal, Action.READ, summaryContext(summary), opts.sourceIp)
          .allowed
      ) {
        nodeMeta.set(summary.page_id, {
          page_id: summary.page_id,
          title: summary.title,
          page_kind: summary.page_kind,
          revision: summary.current_revision,
          tags: [...summary.tags],
          categories: [],
          review_by: summary.review_by,
          review_by_reached: summary.review_by <= today,
        });
      }
    }
    relationTriples = allRelations;
  }

  const allEdges: Record<string, unknown>[] = [];
  const adjacency = new Map<string, Set<string>>();
  for (const pid of nodeMeta.keys()) adjacency.set(pid, new Set());

  for (const [fromPid, relType, target] of relationTriples) {
    if (!nodeMeta.has(fromPid) || !nodeMeta.has(target)) continue;
    allEdges.push({ from_page_id: fromPid, type: relType, to_page_id: target });
    adjacency.get(fromPid)!.add(target);
    adjacency.get(target)!.add(fromPid);
  }

  if (includeTagLinks) {
    const pagesByTag = new Map<string, string[]>();
    for (const [pid, meta] of nodeMeta.entries()) {
      for (const tag of meta.tags as string[]) {
        const list = pagesByTag.get(String(tag)) ?? [];
        list.push(pid);
        pagesByTag.set(String(tag), list);
      }
    }
    const sharedPairs = new Map<string, Set<string>>();
    const maxPagesPerTag = 50;
    const maxSharedPairs = 500;
    for (const [tag, pids] of [...pagesByTag.entries()].sort((a, b) => (a[0] < b[0] ? -1 : 1))) {
      const uniquePids = [...new Set(pids)].sort();
      if (uniquePids.length > maxPagesPerTag) continue;
      for (let i = 0; i < uniquePids.length; i++) {
        for (let j = i + 1; j < uniquePids.length; j++) {
          const key = `${uniquePids[i]}\0${uniquePids[j]}`;
          if (!sharedPairs.has(key) && sharedPairs.size >= maxSharedPairs) continue;
          const set = sharedPairs.get(key) ?? new Set<string>();
          set.add(tag);
          sharedPairs.set(key, set);
        }
      }
    }
    for (const [key, sharedTags] of [...sharedPairs.entries()].sort((a, b) =>
      a[0] < b[0] ? -1 : 1,
    )) {
      const [pidA, pidB] = key.split("\0");
      allEdges.push({
        from_page_id: pidA,
        type: "shared_tag",
        to_page_id: pidB,
        shared_tags: [...sharedTags].sort(),
      });
      adjacency.get(pidA)!.add(pidB);
      adjacency.get(pidB)!.add(pidA);
    }
  }

  let includedIds: Set<string>;
  if (opts.rootPageId !== null) {
    if (!nodeMeta.has(opts.rootPageId)) {
      return { root_page_id: opts.rootPageId, nodes: [], edges: [] };
    }
    const maxDepth = Math.max(0, Math.min(opts.depth, 5));
    const visited = new Set<string>([opts.rootPageId]);
    const queue: Array<[string, number]> = [[opts.rootPageId, 0]];
    while (queue.length > 0) {
      const [curr, dist] = queue.shift()!;
      if (dist >= maxDepth) continue;
      for (const nxt of [...(adjacency.get(curr) ?? [])].sort()) {
        if (!visited.has(nxt)) {
          visited.add(nxt);
          queue.push([nxt, dist + 1]);
        }
      }
    }
    includedIds = visited;
  } else {
    includedIds = new Set(nodeMeta.keys());
  }

  const nodes = [...nodeMeta.entries()]
    .sort((a, b) => (a[0] < b[0] ? -1 : 1))
    .filter(([pid]) => includedIds.has(pid))
    .map(([, meta]) => meta);
  const edges = allEdges.filter(
    (e) => includedIds.has(String(e.from_page_id)) && includedIds.has(String(e.to_page_id)),
  );
  return { root_page_id: opts.rootPageId, nodes, edges };
}

export async function findPagesBySource(opts: {
  storage: WikiStorage;
  queryStore: QueryStore;
  principal: Principal;
  sourceIp: string | null;
  sourceRef: string;
  locatorPrefix: string | null;
  limit: number;
}): Promise<Record<string, unknown>> {
  const cleanRef = opts.sourceRef.trim();
  const cleanLoc = (opts.locatorPrefix ?? "").trim();
  if (!cleanRef) {
    return { source_ref: "", locator_prefix: cleanLoc, count: 0, pages: [] };
  }

  const bounded = Math.max(1, Math.min(opts.limit, 100));
  const rules = await opts.storage.listAccessRules();
  const candidates = await opts.queryStore.findActivePagesBySource(
    cleanRef,
    cleanLoc || null,
    bounded * 4,
  );
  const readable = filterReadablePages(candidates, rules, opts.principal, opts.sourceIp).slice(
    0,
    bounded,
  );
  const today = todayUtcYmd();

  const pagesOut = readable.map((state) => {
    const payload = state.latest_payload;
    const sources = Array.isArray(payload.sources) ? payload.sources : [];
    const matchedSources = sources
      .filter((src) => {
        if (typeof src !== "object" || src === null) return false;
        const s = src as Record<string, unknown>;
        return (
          String(s.ref ?? "") === cleanRef &&
          (!cleanLoc || String(s.locator ?? "").startsWith(cleanLoc))
        );
      })
      .map((s) => ({ ...(s as Record<string, unknown>) }));
    const reviewBy = String(payload.review_by ?? "");
    return {
      page_id: state.page_id,
      revision: state.current_revision,
      title: state.title,
      page_kind: state.page_kind,
      tags: Array.isArray(payload.tags) ? payload.tags.map(String) : [],
      review_by: reviewBy,
      review_by_reached: reviewBy <= today,
      matched_sources: matchedSources,
    };
  });

  return {
    source_ref: cleanRef,
    locator_prefix: cleanLoc,
    count: pagesOut.length,
    pages: pagesOut,
  };
}

export async function analyzePageImpact(opts: {
  storage: WikiStorage;
  queryStore: QueryStore;
  principal: Principal;
  sourceIp: string | null;
  pageId: string;
}): Promise<Record<string, unknown> | null> {
  const rules = await opts.storage.listAccessRules();
  const readable = filterReadablePages(
    await opts.queryStore.listActivePages(),
    rules,
    opts.principal,
    opts.sourceIp,
  );
  const readableById = new Map(readable.map((s) => [s.page_id, s]));
  const targetState = readableById.get(opts.pageId);
  if (!targetState) return null;

  const targetPayload = targetState.latest_payload;
  const targetTags = new Set(
    Array.isArray(targetPayload.tags) ? targetPayload.tags.map(String) : [],
  );
  const targetSourceRefs = new Set(
    Array.isArray(targetPayload.sources)
      ? targetPayload.sources.map((s) => String((s as Record<string, unknown>).ref))
      : [],
  );

  const citingInclusionPages: Record<string, unknown>[] = [];
  const inboundRelationPages: Record<string, unknown>[] = [];
  const sharedTagPages: Record<string, unknown>[] = [];
  const sharedSourcePages: Record<string, unknown>[] = [];
  const impactedIds = new Set<string>();

  for (const other of readable) {
    if (other.page_id === opts.pageId) continue;
    const p = other.latest_payload;

    const inclusions = Array.isArray(p.inclusion_blocks) ? p.inclusion_blocks : [];
    const incMatches = inclusions.filter(
      (b) =>
        typeof b === "object" &&
        b !== null &&
        String((b as Record<string, unknown>).target_page_id ?? "") === opts.pageId,
    ) as Record<string, unknown>[];
    if (incMatches.length > 0) {
      impactedIds.add(other.page_id);
      citingInclusionPages.push({
        page_id: other.page_id,
        title: other.title,
        target_block_ids: [...new Set(incMatches.map((b) => String(b.target_block_id)))].sort(),
        pinned_revisions: [...new Set(incMatches.map((b) => Number(b.target_revision)))].sort(
          (a, b) => a - b,
        ),
      });
    }

    const relTypes = [
      ...new Set(
        extractAllRelations(p)
          .filter(([, target]) => target === opts.pageId)
          .map(([relType]) => relType),
      ),
    ].sort();
    if (relTypes.length > 0) {
      impactedIds.add(other.page_id);
      inboundRelationPages.push({
        page_id: other.page_id,
        title: other.title,
        relation_types: relTypes,
      });
    }

    const otherTags = new Set(Array.isArray(p.tags) ? p.tags.map(String) : []);
    const overlapTags = intersectSorted(targetTags, otherTags);
    if (overlapTags.length > 0) {
      impactedIds.add(other.page_id);
      sharedTagPages.push({
        page_id: other.page_id,
        title: other.title,
        shared_tags: overlapTags,
      });
    }

    const otherRefs = new Set(
      Array.isArray(p.sources)
        ? p.sources.map((s) => String((s as Record<string, unknown>).ref))
        : [],
    );
    const overlapRefs = intersectSorted(targetSourceRefs, otherRefs);
    if (overlapRefs.length > 0) {
      impactedIds.add(other.page_id);
      sharedSourcePages.push({
        page_id: other.page_id,
        title: other.title,
        shared_source_refs: overlapRefs,
      });
    }
  }

  return {
    page_id: opts.pageId,
    title: targetState.title,
    current_revision: targetState.current_revision,
    total_impacted_page_count: impactedIds.size,
    impacted_page_ids: [...impactedIds].sort(),
    citing_inclusion_pages: citingInclusionPages,
    inbound_relation_pages: inboundRelationPages,
    shared_tag_pages: sharedTagPages,
    shared_source_pages: sharedSourcePages,
  };
}
