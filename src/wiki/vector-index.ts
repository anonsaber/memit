/**
 * Hybrid retrieval: Workers AI embeddings + Cloudflare Vectorize.
 */

import type { HttpJsonPoster } from "./review";
import { buildFtsRow } from "./storage/types";

export const EMBEDDING_MODEL = "@cf/baai/bge-m3";
export const EMBEDDING_DIMENSIONS = 1024;

export const MAX_EMBED_TEXTS_PER_CALL = 100;
export const MAX_GET_BY_IDS = 20;
export const VECTOR_TOP_K = 20;
export const RRF_K = 60;

export const COSINE_FLOOR = 0.5;
export const SIMILAR_COSINE_FLOOR = 0.6;
export const SIMILAR_VECTOR_WEIGHT = 5.0;

const MAX_EMBED_CHARS = 6000;

const EXACT_CVE_RE = /CVE-\d{4}-\d+/i;
const EXACT_VERSION_RE = /\d+\.\d+(?:\.\d+)?/;
const EXACT_PATH_RE = /[A-Za-z0-9_.\-]+\/[A-Za-z0-9_.\-/]+/;
const EXACT_HEX_ID_RE = /\b[a-f0-9]{8,}\b/;
const EXACT_SINGLE_TOKEN_RE = /^[A-Za-z0-9_.\-]+$/;
const SEMANTIC_QUESTION_RE = /怎么|如何|为什么|怎么办|怎样|什么|哪|是否|为何/;
const SEMANTIC_PARTICLE_RE = /[的了是在和与]/;
const ASCII_TECH_TOKEN_RE = /[A-Za-z0-9_.\-]{2,}/;
const CJK_RE = /[\u4e00-\u9fff]/;

export type QueryRoute = "exact" | "semantic" | "both";

export function classifyQuery(query: string): QueryRoute {
  const q = query.trim();
  if (!q) return "exact";
  if (q.length >= 2 && q.startsWith('"') && q.endsWith('"')) return "exact";
  if (
    EXACT_CVE_RE.test(q) ||
    EXACT_VERSION_RE.test(q) ||
    EXACT_PATH_RE.test(q) ||
    EXACT_HEX_ID_RE.test(q)
  ) {
    return "exact";
  }
  if (q.length <= 32 && EXACT_SINGLE_TOKEN_RE.test(q)) {
    return "exact";
  }
  if (SEMANTIC_QUESTION_RE.test(q)) {
    if (ASCII_TECH_TOKEN_RE.test(q)) return "both";
    return "semantic";
  }
  if (q.length >= 10 && CJK_RE.test(q) && (q.includes(" ") || SEMANTIC_PARTICLE_RE.test(q))) {
    return "semantic";
  }
  return "both";
}

export function rrfMerge(rankedLists: readonly (readonly string[])[], k = RRF_K): [string, number][] {
  const scores = new Map<string, number>();
  for (const ranked of rankedLists) {
    for (let rank = 0; rank < ranked.length; rank++) {
      const pageId = ranked[rank];
      scores.set(pageId, (scores.get(pageId) ?? 0) + 1.0 / (k + rank));
    }
  }
  return [...scores.entries()].sort((a, b) => {
    if (b[1] !== a[1]) return b[1] - a[1];
    return a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0;
  });
}

export function buildPageEmbeddingText(page: Record<string, unknown>): string {
  const row = buildFtsRow(page);
  const bodyText = row[9];
  const phrases = Array.isArray(page.search_phrases) ? page.search_phrases.map(String).join(" ") : "";
  const symptoms = Array.isArray(page.symptoms) ? page.symptoms.map(String).join(" ") : "";
  const tags = Array.isArray(page.tags) ? page.tags.map(String).join(" ") : "";
  const parts = [
    String(page.title ?? ""),
    String(page.summary ?? ""),
    phrases,
    symptoms,
    tags,
    bodyText,
  ].filter((p) => p.trim().length > 0);
  const text = parts.join("\n");
  return text.length > MAX_EMBED_CHARS ? text.slice(0, MAX_EMBED_CHARS) : text;
}

export class VectorIndexError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "VectorIndexError";
  }
}

export interface EmbeddingProvider {
  embed(texts: readonly string[]): Promise<number[][]>;
}

export class WorkersAiEmbeddingProvider implements EmbeddingProvider {
  private readonly ai: { run(model: string, input: Record<string, unknown>): Promise<unknown> };
  private readonly model: string;

  constructor(
    aiBinding: { run(model: string, input: Record<string, unknown>): Promise<unknown> },
    model = EMBEDDING_MODEL,
  ) {
    this.ai = aiBinding;
    this.model = model;
  }

  async embed(texts: readonly string[]): Promise<number[][]> {
    if (texts.length === 0) return [];
    const result = (await this.ai.run(this.model, { text: [...texts] })) as
      | { data?: unknown }
      | null
      | undefined;
    const data = result?.data;
    if (!Array.isArray(data) || data.length !== texts.length) {
      throw new VectorIndexError(
        `Workers AI ${this.model} returned ${Array.isArray(data) ? data.length : typeof data} vectors for ${texts.length} texts.`,
      );
    }
    const vectors: number[][] = [];
    for (const vec of data) {
      if (!Array.isArray(vec) || vec.length !== EMBEDDING_DIMENSIONS) {
        throw new VectorIndexError(
          `Workers AI ${this.model} returned a vector of ${Array.isArray(vec) ? vec.length : "non-list"} dims; expected ${EMBEDDING_DIMENSIONS}.`,
        );
      }
      const nums: number[] = [];
      for (const x of vec) {
        const n = Number(x);
        if (!Number.isFinite(n)) {
          throw new VectorIndexError(
            `Workers AI ${this.model} returned non-numeric vector elements.`,
          );
        }
        nums.push(n);
      }
      vectors.push(nums);
    }
    return vectors;
  }
}

export class OpenAiCompatibleEmbeddingProvider implements EmbeddingProvider {
  private readonly baseUrl: string;
  private readonly model: string;
  private readonly apiKey: string;
  private readonly poster: HttpJsonPoster;
  private readonly timeoutSeconds: number;

  constructor(opts: {
    baseUrl: string;
    model: string;
    apiKey: string;
    poster: HttpJsonPoster;
    timeoutSeconds?: number;
  }) {
    this.baseUrl = opts.baseUrl.replace(/\/+$/, "");
    this.model = opts.model;
    this.apiKey = opts.apiKey;
    this.poster = opts.poster;
    this.timeoutSeconds = opts.timeoutSeconds ?? 30;
  }

  async embed(texts: readonly string[]): Promise<number[][]> {
    if (texts.length === 0) return [];
    const [status, body] = await this.poster.postJson(
      `${this.baseUrl}/embeddings`,
      { Authorization: `Bearer ${this.apiKey}`, "Content-Type": "application/json" },
      { model: this.model, input: [...texts] },
      this.timeoutSeconds,
    );
    if (status !== 200) {
      throw new VectorIndexError(
        `Embedding endpoint returned HTTP ${status}: ${JSON.stringify(body).slice(0, 200)}`,
      );
    }
    const data = body.data;
    if (!Array.isArray(data) || data.length !== texts.length) {
      throw new VectorIndexError(
        `Embedding endpoint returned ${Array.isArray(data) ? data.length : "no"} vectors for ${texts.length} texts.`,
      );
    }
    const vectors: number[][] = [];
    for (const item of data) {
      const emb =
        typeof item === "object" && item !== null ? (item as Record<string, unknown>).embedding : null;
      if (!Array.isArray(emb)) {
        throw new VectorIndexError("Embedding endpoint returned a vector without values.");
      }
      vectors.push(emb.map(Number));
    }
    return vectors;
  }
}

export interface VectorMatch {
  readonly page_id: string;
  readonly score: number;
  readonly metadata: Record<string, unknown>;
}

export interface VectorRecord {
  readonly page_id: string;
  readonly metadata: Record<string, unknown>;
  readonly values: number[] | null;
}

export interface VectorPageInput {
  readonly page_id: string;
  readonly title: string;
  readonly revision: number;
  readonly page_kind: readonly string[];
  readonly text: string;
}

export interface VectorIndex {
  indexPage(page: VectorPageInput): Promise<void>;
  indexPages(pages: readonly VectorPageInput[]): Promise<string[]>;
  queryText(text: string, topK?: number): Promise<VectorMatch[]>;
  getByIds(pageIds: readonly string[]): Promise<VectorRecord[]>;
  deleteByIds(pageIds: readonly string[]): Promise<void>;
  describe(): Promise<Record<string, unknown>>;
}

function metadataFor(page: VectorPageInput): Record<string, string | number> {
  return { title: page.title, revision: page.revision, page_kind: page.page_kind.join(",") };
}

export interface VectorizeBindingLike {
  upsert(
    vectors: Array<{ id: string; values: number[]; metadata?: Record<string, any> }>,
  ): Promise<unknown>;
  query(
    vector: number[],
    options?: { topK?: number; returnMetadata?: string | boolean; returnValues?: boolean },
  ): Promise<{ matches?: Array<{ id: string; score?: number; metadata?: Record<string, any> }> }>;
  getByIds(
    ids: string[],
  ): Promise<
    | Array<{ id: string; values?: number[] | ArrayLike<number>; metadata?: Record<string, any> }>
    | { vectors?: Array<{ id: string; values?: number[] | ArrayLike<number>; metadata?: Record<string, any> }> }
  >;
  deleteByIds(ids: string[]): Promise<unknown>;
}

export class CloudflareVectorIndex implements VectorIndex {
  private readonly provider: EmbeddingProvider;
  private readonly binding: VectorizeBindingLike;

  constructor(provider: EmbeddingProvider, binding: VectorizeBindingLike) {
    this.provider = provider;
    this.binding = binding;
  }

  async indexPage(page: VectorPageInput): Promise<void> {
    const failed = await this.indexPages([page]);
    if (failed.length > 0) {
      throw new VectorIndexError(`Failed to index page '${page.page_id}'.`);
    }
  }

  async indexPages(pages: readonly VectorPageInput[]): Promise<string[]> {
    const failed: string[] = [];
    for (let start = 0; start < pages.length; start += MAX_EMBED_TEXTS_PER_CALL) {
      const chunk = pages.slice(start, start + MAX_EMBED_TEXTS_PER_CALL);
      try {
        const vectors = await this.provider.embed(chunk.map((p) => p.text));
        if (vectors.length !== chunk.length) {
          throw new VectorIndexError(
            `Provider returned ${vectors.length} vectors for ${chunk.length} pages.`,
          );
        }
        await this.binding.upsert(
          chunk.map((p, i) => ({
            id: p.page_id,
            values: vectors[i],
            metadata: metadataFor(p),
          })),
        );
      } catch (err) {
        console.warn(`Vector index batch failed for ${chunk.length} pages:`, err);
        for (const p of chunk) failed.push(p.page_id);
      }
    }
    return failed;
  }

  async queryText(text: string, topK = VECTOR_TOP_K): Promise<VectorMatch[]> {
    const vectors = await this.provider.embed([text]);
    if (vectors.length === 0) {
      throw new VectorIndexError("Embedding provider returned no vector for the query.");
    }
    const result = await this.binding.query(vectors[0], {
      topK,
      returnMetadata: "all",
      returnValues: false,
    });
    const matches = result?.matches ?? [];
    return matches.map((m) => ({
      page_id: String(m.id ?? ""),
      score: Number(m.score ?? 0),
      metadata: m.metadata && typeof m.metadata === "object" ? m.metadata : {},
    }));
  }

  async getByIds(pageIds: readonly string[]): Promise<VectorRecord[]> {
    const records: VectorRecord[] = [];
    for (let start = 0; start < pageIds.length; start += MAX_GET_BY_IDS) {
      const chunk = pageIds.slice(start, start + MAX_GET_BY_IDS);
      const result = await this.binding.getByIds(chunk);
      const items = Array.isArray(result) ? result : result?.vectors ?? [];
      for (const item of items) {
        if (!item || typeof item !== "object") continue;
        records.push({
          page_id: String(item.id ?? ""),
          metadata: item.metadata && typeof item.metadata === "object" ? item.metadata : {},
          values: Array.isArray(item.values) ? item.values.map(Number) : null,
        });
      }
    }
    return records;
  }

  async deleteByIds(pageIds: readonly string[]): Promise<void> {
    if (pageIds.length === 0) return;
    for (let start = 0; start < pageIds.length; start += MAX_EMBED_TEXTS_PER_CALL) {
      await this.binding.deleteByIds(pageIds.slice(start, start + MAX_EMBED_TEXTS_PER_CALL));
    }
  }

  async describe(): Promise<Record<string, unknown>> {
    return { enabled: true, model: EMBEDDING_MODEL, dimensions: EMBEDDING_DIMENSIONS };
  }
}

export class NullVectorIndex implements VectorIndex {
  async indexPage(): Promise<void> {}
  async indexPages(): Promise<string[]> {
    return [];
  }
  async queryText(): Promise<VectorMatch[]> {
    return [];
  }
  async getByIds(): Promise<VectorRecord[]> {
    return [];
  }
  async deleteByIds(): Promise<void> {}
  async describe(): Promise<Record<string, unknown>> {
    return { enabled: false };
  }
}
