/**
 * Wiki v1 Horizontal-Vertical Weaving universal flat contract shared by MCP & API.
 *
 * # [PLANS]: 2. Complete the universal declarative flat v1 field registry under the Horizontal-Vertical Weaving design (zero multi-level nested objects, domain-agnostic top-level fields, one-line extensibility, canonical free-style `tags` with cross-page tag correlation) with cross-reference and citation validation. Auto-advertise the latest contract dynamically on `/mcp` alongside versioned `/api/v1/*` routes.
 * # [ACCEPTANCE]: 1. A Wiki version conforms to the active declarative flat v1 field registry under the Horizontal-Vertical Weaving architecture (all registered universal top-level fields required, zero multi-level nested objects, one-line extensibility, and canonical free-style `tags` with cross-page tag correlation). Structural validation reports missing, extra, invalid, malformed-tag and dangling citation fields with paths. Agents connect to `/mcp` and automatically discover the latest active API/schema version, dynamic field count, canonical tag rules and rejection consequences before submitting.
 */

export type JsonSchema = Record<string, unknown>;

export interface ValidationIssue {
  readonly path: string;
  readonly reason: string;
}

export const API_VERSION = "v1";
export const SCHEMA_VERSION = 1;

// Page motives: why a page exists. A page carries at least one; several may
// apply at once (e.g. a troubleshooting page that is also experience and a
// guide). Canonical values are English; Chinese input is accepted and
// normalized to the canonical value at the submission boundary.
export const PAGE_KINDS = [
  "question",
  "requirement",
  "research",
  "evidence",
  "analysis",
  "discussion",
  "draft",
  "conclusion",
  "phenomenon",
  "decision",
  "experience",
  "guide",
  "record",
  "idea",
  "definition",
  "specification",
  "retrospective",
  "hypothesis",
  "archive",
  "troubleshooting",
  "configuration",
] as const;

export type PageKind = (typeof PAGE_KINDS)[number];

const PAGE_KINDS_SET = new Set<string>(PAGE_KINDS);

// Chinese motive names (and the pre-motives single-value kinds) mapped onto
// the canonical English values, so pages written before this contract and
// submitters writing in Chinese keep working: install/flow fold into guide,
// reference into archive, project-record into record.
export const PAGE_KIND_ALIASES: Readonly<Record<string, PageKind>> = {
  "问题": "question",
  "需求": "requirement",
  "调研": "research",
  "证据": "evidence",
  "分析": "analysis",
  "讨论": "discussion",
  "草案": "draft",
  "结论": "conclusion",
  "现象": "phenomenon",
  "决策": "decision",
  "经验": "experience",
  "指南": "guide",
  "记录": "record",
  "想法": "idea",
  "定义": "definition",
  "规范": "specification",
  "复盘": "retrospective",
  "假设": "hypothesis",
  "档案": "archive",
  "排障": "troubleshooting",
  "配置": "configuration",
  "安装": "guide",
  "流程": "guide",
  "参考": "archive",
  "项目记录": "record",
};

/**
 * Normalize any stored page_kind shape into the motive list: a legacy single
 * string, a JSON-array string from the pages table, or an array. Chinese
 * aliases map to canonical English; unknown values are dropped; duplicates
 * collapse, first occurrence wins.
 */
export function normalizePageKinds(value: unknown): PageKind[] {
  let items: unknown[] = [];
  if (Array.isArray(value)) {
    items = value;
  } else if (typeof value === "string") {
    const trimmed = value.trim();
    if (trimmed.startsWith("[")) {
      try {
        const parsed: unknown = JSON.parse(trimmed);
        if (Array.isArray(parsed)) items = parsed;
      } catch {
        items = [];
      }
    } else if (trimmed) {
      items = [trimmed];
    }
  }
  const out: PageKind[] = [];
  for (const item of items) {
    if (typeof item !== "string") continue;
    const mapped = PAGE_KIND_ALIASES[item] ?? item;
    if (PAGE_KINDS_SET.has(mapped) && !out.includes(mapped as PageKind)) {
      out.push(mapped as PageKind);
    }
  }
  return out;
}

export const UPDATE_REASONS = [
  "create",
  "new_material",
  "correction",
  "environment_change",
  "relation_maintenance",
  "metadata_maintenance",
] as const;

export const UPDATE_REASON_ALIASES: Readonly<Record<string, string>> = {
  "建页": "create",
  "新资料": "new_material",
  "纠错": "correction",
  "环境变化": "environment_change",
  "关系整理": "relation_maintenance",
  "元数据维护": "metadata_maintenance",
};

export const SOURCE_KINDS = [
  "email",
  "file",
  "web",
  "observation",
  "wiki_revision",
] as const;

export const EXECUTION_RECORD_SOURCE_KINDS = new Set<string>([
  "observation",
  "file",
  "email",
]);

export const BLOCK_ROLES = ["source", "summary", "observation", "inference"] as const;

export const BLOCK_ROLE_ALIASES: Readonly<Record<string, string>> = {
  "原文": "source",
  "摘要": "summary",
  "观察": "observation",
  "推断": "inference",
};
export const CLAIM_BASES = ["quote", "observation", "inference"] as const;

export const CLAIM_BASIS_ALIASES: Readonly<Record<string, string>> = {
  "引文": "quote",
  "观察": "observation",
  "推断": "inference",
};
/**
 * Return a copy of a page payload with every contract enum normalized to its
 * canonical English value: page_kind motives, update_reason, text block
 * roles, and claim basis prefixes. Chinese input is accepted everywhere and
 * stored canonically; unknown values pass through untouched so validation
 * still reports them.
 */
export function normalizeContractEnums(
  page: Record<string, unknown>,
): Record<string, unknown>;
export function normalizeContractEnums(page: unknown): unknown;
export function normalizeContractEnums(page: unknown): unknown {
  if (typeof page !== "object" || page === null || Array.isArray(page)) {
    return page;
  }
  const obj = page as Record<string, unknown>;
  const out: Record<string, unknown> = { ...obj };
  if (Array.isArray(obj.page_kind)) {
    out.page_kind = obj.page_kind.map((k) =>
      typeof k === "string" ? (PAGE_KIND_ALIASES[k] ?? k) : k,
    );
  } else if (typeof obj.page_kind === "string") {
    out.page_kind = normalizePageKinds(obj.page_kind);
  }
  if (typeof obj.update_reason === "string") {
    out.update_reason = UPDATE_REASON_ALIASES[obj.update_reason] ?? obj.update_reason;
  }
  if (Array.isArray(obj.text_blocks)) {
    out.text_blocks = obj.text_blocks.map((b) => {
      if (typeof b !== "object" || b === null) return b;
      const block = b as Record<string, unknown>;
      if (typeof block.role !== "string") return b;
      return { ...block, role: BLOCK_ROLE_ALIASES[block.role] ?? block.role };
    });
  }
  if (Array.isArray(obj.claims)) {
    out.claims = obj.claims.map((c) => {
      if (typeof c !== "string") return c;
      const m = /^\[([^\]]+)\]/.exec(c);
      if (!m) return c;
      const mapped = CLAIM_BASIS_ALIASES[m[1]];
      return mapped ? `[${mapped}]${c.slice(m[0].length)}` : c;
    });
  }
  return out;
}

export const VERIFICATION_STATUSES = ["documented", "passed", "failed"] as const;
export const CONFLICT_STATUSES = ["open", "resolved"] as const;

export const CANONICAL_TAG_PATTERN =
  "^[a-z0-9\\u4e00-\\u9fff]+(?:-[a-z0-9\\u4e00-\\u9fff]+)*$";
export const TAG_MAX_LENGTH = 48;
const CANONICAL_TAG_RE = /^[a-z0-9\u4e00-\u9fff]+(?:-[a-z0-9\u4e00-\u9fff]+)*$/;

export const REGISTERED_RELATION_TYPES = [
  "depends_on",
  "supersedes",
  "relates_to",
  "part_of",
  "conflicts_with",
  "duplicates",
  "references",
  "causes",
  "mitigates",
] as const;

export const BLOCK_ARRAY_KINDS: readonly [string, string][] = [
  ["text_blocks", "text"],
  ["code_blocks", "code"],
  ["asset_blocks", "asset"],
  ["inclusion_blocks", "inclusion"],
];

export type FieldKind =
  | "scalar_str"
  | "positive_int"
  | "const_int"
  | "quality_score"
  | "timestamp"
  | "date"
  | "enum"
  | "enum_list"
  | "str_list"
  | "tag_list"
  | "cited_str"
  | "cited_list"
  | "anchored_step_list"
  | "verification_list"
  | "claim_list"
  | "conflict_list"
  | "relation_list"
  | "entity_list";

export interface FieldSpec {
  readonly name: string;
  readonly kind: FieldKind;
  readonly description: string;
  readonly allow_unknown: boolean;
  readonly allow_empty: boolean;
  readonly unique_items: boolean;
  readonly enum_values: readonly string[];
  readonly schema_override: JsonSchema | null;
}

const PLACEHOLDER_TOKENS = new Set<string>([
  "unknown",
  "n/a",
  "na",
  "none",
  "null",
  "tbd",
  "todo",
  "not found",
  "unknown.",
  "未知",
  "无",
  "暂无",
  "待定",
  "未找到",
  "不清楚",
]);

const ANCHOR_PREFIX_RE = /^#([A-Za-z0-9_.:-]+)\s+([\s\S]+)$/;
const BRACKET_PREFIX_RE = /^\[([^\]]+)\]\s+([\s\S]+)$/;
const UNKNOWN_PREFIX_RE = /^unknown\s*:\s*([\s\S]+)$/i;
const RELATION_RE = /^([a-z_]+):(\S+)$/;

export function recordSchema(fields: Record<string, JsonSchema>): JsonSchema {
  return {
    type: "object",
    properties: fields,
    required: Object.keys(fields),
    additionalProperties: false,
  };
}

export function sequenceSchema(
  item: JsonSchema,
  minimum: number,
  uniqueItems: boolean,
): JsonSchema {
  const schema: JsonSchema = { type: "array", items: item, minItems: minimum };
  if (uniqueItems) {
    schema.uniqueItems = true;
  }
  return schema;
}

export function choicesSchema(values: readonly string[]): JsonSchema {
  return { type: "string", enum: [...values] };
}

const textSchema: JsonSchema = { type: "string", pattern: "\\S" };
const positiveSchema: JsonSchema = { type: "integer", minimum: 1 };
const refsSchema: JsonSchema = sequenceSchema(textSchema, 1, true);

const SOURCES_SCHEMA = sequenceSchema(
  recordSchema({
    id: textSchema,
    kind: choicesSchema(SOURCE_KINDS),
    ref: textSchema,
    locator: textSchema,
  }),
  1,
  false,
);
const ATTACHMENTS_SCHEMA = sequenceSchema(
  recordSchema({
    asset_id: textSchema,
    media_type: textSchema,
    caption: textSchema,
  }),
  0,
  false,
);
const TEXT_BLOCKS_SCHEMA = sequenceSchema(
  recordSchema({
    id: textSchema,
    position: positiveSchema,
    role: choicesSchema(BLOCK_ROLES),
    text: textSchema,
    source_ids: refsSchema,
  }),
  0,
  false,
);
const CODE_BLOCKS_SCHEMA = sequenceSchema(
  recordSchema({
    id: textSchema,
    position: positiveSchema,
    language: textSchema,
    code: textSchema,
    source_ids: refsSchema,
  }),
  0,
  false,
);
const ASSET_BLOCKS_SCHEMA = sequenceSchema(
  recordSchema({
    id: textSchema,
    position: positiveSchema,
    asset_id: textSchema,
    source_ids: refsSchema,
  }),
  0,
  false,
);
const INCLUSION_BLOCKS_SCHEMA = sequenceSchema(
  recordSchema({
    id: textSchema,
    position: positiveSchema,
    target_page_id: textSchema,
    target_block_id: textSchema,
    target_revision: positiveSchema,
    source_ids: refsSchema,
  }),
  0,
  false,
);

function f(
  name: string,
  kind: FieldKind,
  description: string,
  allow_unknown: boolean,
  allow_empty: boolean,
  unique_items: boolean,
  enum_values: readonly string[],
  schema_override: JsonSchema | null,
): FieldSpec {
  return {
    name,
    kind,
    description,
    allow_unknown,
    allow_empty,
    unique_items,
    enum_values,
    schema_override,
  };
}

export const FIELD_REGISTRY: readonly FieldSpec[] = [
  // 1. Version and permissions (7)
  f("schema_version", "const_int", "Contract schema version (1).", false, false, false, [], null),
  f("page_id", "scalar_str", "Stable page identifier across renames and revisions.", false, false, false, [], null),
  f("revision", "positive_int", "Per-page positive version number starting at 1.", false, false, false, [], null),
  f("recorded_at", "timestamp", "UTC ISO-8601 timestamp (Z or +00:00).", false, false, false, [], null),
  f("actor_id", "scalar_str", "Authenticated submitter stable identifier.", false, false, false, [], null),
  f("policy_ref", "scalar_str", "Authorization policy reference.", false, false, false, [], null),
  f("change_note", "scalar_str", "Change summary and rationale or creation reason.", false, false, false, [], null),
  // 2. Subject, discovery, and core vertical-weaving tags (7)
  f("title", "scalar_str", "Independently recognizable topic title.", false, false, false, [], null),
  f("page_kind", "enum_list", "Page motives: why this page exists; at least one of the registered kinds, several may apply.", false, false, true, PAGE_KINDS, null),
  f("language", "scalar_str", "Primary language tag (e.g. zh-CN).", false, false, false, [], null),
  f("summary", "scalar_str", "One to three sentences summarizing topic, purpose, problem, and conclusion.", false, false, false, [], null),
  f("search_phrases", "str_list", "User-oriented search questions, aliases, and abbreviations (at least one, deduplicated).", false, false, true, [], null),
  f("categories", "str_list", "Registered category identifiers for taxonomy and authorization.", false, true, false, [], null),
  f(
    "tags",
    "tag_list",
    "Core canonical free-style tags (at least 1, deduplicated, lowercase/CJK hyphenated e.g. centos7, jenkins, jdk, rocky-linux-9) covering tools, environments, projects, and topics; drives cross-page correlation, shared_tag graph links, permissions, and fragment conflict checks.",
    false,
    false,
    true,
    [],
    null,
  ),
  // 3. Applicability (3)
  f("applicability_status", "enum", "Overall applicability certainty: known or unknown.", true, false, false, ["known", "unknown"], null),
  f("applicability_description", "scalar_str", "Scope boundary description, or checked material, location, and why unknown.", true, false, false, [], null),
  f("applicability_source_ids", "str_list", "Source IDs backing applicability_status and description.", false, false, true, [], null),
  // 4. Converged flat cited evidence and analysis arrays (8)
  f("symptoms", "cited_list", "Observable phenomena, triggering cues, and verbatim error text/codes/clauses ending with [^src-id].", false, true, false, [], null),
  f("prerequisites", "cited_list", "Conditions required before acting, dependencies, involved objects/roles, and required permissions/approvals ending with [^src-id].", false, true, false, [], null),
  f("steps", "anchored_step_list", "Ordered operation, configuration, or recovery steps: '#<block_id> <purpose> [^src-id]'.", false, true, false, [], null),
  f("verification", "verification_list", "Checks: '[documented|passed|failed] <method> => <expected> [^src-id]'.", false, true, false, [], null),
  f("constraints", "cited_list", "Explicit restrictions, exclusions, pitfalls, and failure modes ending with [^src-id].", false, true, false, [], null),
  f("decisions", "cited_list", "Chosen approaches/policies, considered alternatives, tradeoffs, and rationale ending with [^src-id].", false, true, false, [], null),
  f("claims", "claim_list", "Verifiable claims: '[quote|observation|inference] #<block_id> <statement> [^src-id]'.", false, true, false, [], null),
  f("conflicts", "conflict_list", "Source disagreements: '[open|resolved] <description> [^s1,s2]'.", false, true, false, [], null),
  // 5. Relationships and maintenance (6)
  f("relations", "relation_list", "Flat explicit graph relations '<registered_type>:<target_page_id>' (deduplicated).", false, true, true, REGISTERED_RELATION_TYPES, null),
  f("changed_blocks", "str_list", "Added, modified, or removed block IDs (deduplicated; revision=1 lists all).", false, true, true, [], null),
  f("update_reason", "enum", "Primary reason for this version.", false, false, false, UPDATE_REASONS, null),
  f("review_by", "date", "Estimated validity date (YYYY-MM-DD).", false, false, false, [], null),
  f("review_basis", "scalar_str", "Basis for review_by validity estimate and re-verification triggers.", false, false, false, [], null),
  f("quality_score", "quality_score", "Evidence & quality score (0-100), or -1 when Decisions API is unavailable (pending server rewrite).", false, false, false, [], null),
  // 6. Strictly 1-level flat core entities (6)
  f("sources", "entity_list", "At least one citable source {id, kind, ref, locator}; web sources must carry a concrete URL and checked section, vague attribution without a checkable pointer is rejected.", false, false, false, [], SOURCES_SCHEMA),
  f("attachments", "entity_list", "Retained originals {asset_id, media_type, caption}.", false, true, false, [], ATTACHMENTS_SCHEMA),
  f("text_blocks", "entity_list", "Flat text blocks {id, position, role, text, source_ids}.", false, true, false, [], TEXT_BLOCKS_SCHEMA),
  f("code_blocks", "entity_list", "Flat code blocks {id, position, language, code, source_ids}.", false, true, false, [], CODE_BLOCKS_SCHEMA),
  f("asset_blocks", "entity_list", "Flat attachment blocks {id, position, asset_id, source_ids}.", false, true, false, [], ASSET_BLOCKS_SCHEMA),
  f("inclusion_blocks", "entity_list", "Flat cross-page fragment blocks {id, position, target_page_id, target_block_id, target_revision, source_ids}.", false, true, false, [], INCLUSION_BLOCKS_SCHEMA),
];

export const FIELD_SPECS_BY_NAME: Record<string, FieldSpec> = Object.assign(
  Object.create(null) as Record<string, FieldSpec>,
  Object.fromEntries(FIELD_REGISTRY.map((spec) => [spec.name, spec])),
);

export const FIELD_COUNT = FIELD_REGISTRY.length;

function schemaForSpec(spec: FieldSpec): JsonSchema {
  if (spec.schema_override !== null) {
    return { ...spec.schema_override, description: spec.description };
  }
  switch (spec.kind) {
    case "const_int":
      return { type: "integer", const: SCHEMA_VERSION, description: spec.description };
    case "positive_int":
      return { ...positiveSchema, description: spec.description };
    case "quality_score":
      return {
        type: "number",
        minimum: -1,
        maximum: 100,
        description: spec.description,
      };
    case "timestamp":
      return {
        type: "string",
        format: "date-time",
        pattern: "(Z|\\+00:00)$",
        description: spec.description,
      };
    case "date":
      return { type: "string", format: "date", description: spec.description };
    case "enum":
      return { ...choicesSchema(spec.enum_values), description: spec.description };
    case "enum_list": {
      const minItems = spec.allow_empty ? 0 : 1;
      return {
        ...sequenceSchema(choicesSchema(spec.enum_values), minItems, spec.unique_items),
        description: spec.description,
      };
    }
    case "scalar_str":
    case "cited_str":
      return { ...textSchema, description: spec.description };
    case "tag_list": {
      const tagItem: JsonSchema = {
        type: "string",
        minLength: 1,
        maxLength: TAG_MAX_LENGTH,
        pattern: CANONICAL_TAG_PATTERN,
      };
      const minItems = spec.allow_empty ? 0 : 1;
      return {
        ...sequenceSchema(tagItem, minItems, spec.unique_items),
        description: spec.description,
      };
    }
    case "str_list":
    case "cited_list":
    case "anchored_step_list":
    case "verification_list":
    case "claim_list":
    case "conflict_list":
    case "relation_list": {
      const minItems = spec.allow_empty ? 0 : 1;
      return {
        ...sequenceSchema(textSchema, minItems, spec.unique_items),
        description: spec.description,
      };
    }
    default:
      throw new Error(`Unsupported FieldSpec kind: ${String(spec.kind)}`);
  }
}

export function isCanonicalTag(raw: string): boolean {
  return raw.length >= 1 && raw.length <= TAG_MAX_LENGTH && CANONICAL_TAG_RE.test(raw);
}

export function buildMcpInstructions(registry: readonly FieldSpec[]): string {
  return (
    `Submit all ${registry.length} top-level fields defined in the active Horizontal-Vertical ` +
    "Weaving flat v1 contract. Provide at least 1 canonical lowercase/CJK " +
    "hyphenated tag (e.g. centos7, jenkins, jdk; call list_wiki_tags to reuse " +
    "existing tags for cross-page correlation). Use source-backed facts with trailing " +
    "[^source_id] citations. Use empty arrays or evidence-backed unknown only where the " +
    "contract permits. Missing or extra fields, malformed tags, dangling references, " +
    "fabricated facts or sources, and filler cause the entire submission to be rejected " +
    "without creating a formal version. Correct the returned paths and reasons and resubmit. " +
    "If the local Memit Skill is not yet installed (needed for local helper scripts such as " +
    "large-file uploads), inspect get_wiki_contract for skill_installer_url and " +
    "skill_download_url, ask the user for confirmation before auto-installing to their active " +
    "client's user-level skills directory, and fall back to manual download instructions if " +
    "installation fails or no local shell is available."
  );
}

export function buildPageSchema(registry: readonly FieldSpec[]): JsonSchema {
  const props: Record<string, JsonSchema> = {};
  for (const spec of registry) {
    props[spec.name] = schemaForSpec(spec);
  }
  const schema = recordSchema(props);
  schema.description = buildMcpInstructions(registry);
  return schema;
}

export const MCP_CONTRACT_INSTRUCTIONS = buildMcpInstructions(FIELD_REGISTRY);
export const PAGE_SCHEMA: JsonSchema = buildPageSchema(FIELD_REGISTRY);
export const UNKNOWN_ALLOWED_FIELDS: readonly string[] = FIELD_REGISTRY.filter(
  (s) => s.allow_unknown,
).map((s) => s.name);

const ARRAY_FIELD_KINDS = new Set<FieldKind>([
  "enum_list",
  "str_list",
  "cited_list",
  "anchored_step_list",
  "verification_list",
  "claim_list",
  "conflict_list",
  "relation_list",
  "entity_list",
]);

export const EMPTY_ALLOWED_ARRAY_FIELDS: readonly string[] = FIELD_REGISTRY.filter(
  (s) => s.allow_empty && ARRAY_FIELD_KINDS.has(s.kind),
).map((s) => s.name);

const ENTITY_SCHEMAS: Record<string, [number, Record<string, string>]> = {
  sources: [1, { id: "str", kind: "source_kind", ref: "str", locator: "str" }],
  attachments: [0, { asset_id: "str", media_type: "str", caption: "str" }],
  text_blocks: [
    0,
    { id: "str", position: "pos_int", role: "block_role", text: "str", source_ids: "refs" },
  ],
  code_blocks: [
    0,
    { id: "str", position: "pos_int", language: "str", code: "str", source_ids: "refs" },
  ],
  asset_blocks: [0, { id: "str", position: "pos_int", asset_id: "str", source_ids: "refs" }],
  inclusion_blocks: [
    0,
    {
      id: "str",
      position: "pos_int",
      target_page_id: "str",
      target_block_id: "str",
      target_revision: "pos_int",
      source_ids: "refs",
    },
  ],
};

const SOURCE_KINDS_SET = new Set<string>(SOURCE_KINDS);
const BLOCK_ROLES_SET = new Set<string>(BLOCK_ROLES);
const VERIFICATION_STATUSES_SET = new Set<string>(VERIFICATION_STATUSES);
const CLAIM_BASES_SET = new Set<string>(CLAIM_BASES);
const CONFLICT_STATUSES_SET = new Set<string>(CONFLICT_STATUSES);
const RELATION_TYPES_SET = new Set<string>(REGISTERED_RELATION_TYPES);

function issue(path: string, reason: string): ValidationIssue {
  return { path, reason };
}

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isNonBlankStr(value: unknown): value is string {
  return typeof value === "string" && value.trim().length > 0;
}

function isPosInt(value: unknown): value is number {
  return typeof value === "number" && Number.isInteger(value) && value >= 1;
}

function isValidTimestamp(value: unknown): boolean {
  if (typeof value !== "string" || (!value.endsWith("Z") && !value.endsWith("+00:00"))) {
    return false;
  }
  const isoRe = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|\+00:00)$/;
  if (!isoRe.test(value)) {
    return false;
  }
  const ms = Date.parse(value);
  return !Number.isNaN(ms);
}

function isValidDate(value: unknown): boolean {
  if (typeof value !== "string" || value.length !== 10 || !/^\d{4}-\d{2}-\d{2}$/.test(value)) {
    return false;
  }
  const [y, m, d] = value.split("-").map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d));
  return (
    dt.getUTCFullYear() === y &&
    dt.getUTCMonth() === m - 1 &&
    dt.getUTCDate() === d
  );
}

function isBarePlaceholder(value: string): boolean {
  const stripped = value.trim();
  if (stripped.length > 24) {
    return false;
  }
  const normalized = stripped.toLowerCase().split(/\s+/).join(" ");
  return PLACEHOLDER_TOKENS.has(normalized);
}

function validateEntityList(
  fieldName: string,
  val: unknown,
  issues: ValidationIssue[],
): void {
  const [minItems, expectedProps] = ENTITY_SCHEMAS[fieldName];
  if (!Array.isArray(val)) {
    issues.push(issue(`$.${fieldName}`, `Expected array for $.${fieldName}.`));
    return;
  }
  if (val.length < minItems) {
    issues.push(
      issue(`$.${fieldName}`, `$.${fieldName} must contain at least ${minItems} item(s).`),
    );
    return;
  }
  const expectedKeys = Object.keys(expectedProps);
  const expectedKeySet = new Set(expectedKeys);
  for (let idx = 0; idx < val.length; idx++) {
    const item = val[idx];
    const basePath = `$.${fieldName}[${idx}]`;
    if (!isPlainObject(item)) {
      issues.push(issue(basePath, "Entity item must be an object."));
      continue;
    }
    const itemKeys = Object.keys(item);
    const itemKeySet = new Set(itemKeys);
    for (const missing of [...expectedKeys].filter((k) => !itemKeySet.has(k)).sort()) {
      issues.push(issue(basePath, `'${missing}' is a required property.`));
    }
    for (const extra of itemKeys.filter((k) => !expectedKeySet.has(k)).sort()) {
      issues.push(
        issue(basePath, `Additional properties are not allowed ('${extra}' was unexpected).`),
      );
    }
    for (const [prop, propKind] of Object.entries(expectedProps)) {
      if (!(prop in item)) continue;
      const pv = item[prop];
      const ppath = `${basePath}.${prop}`;
      if (propKind === "str") {
        if (!isNonBlankStr(pv)) {
          issues.push(issue(ppath, `Expected non-blank string at ${ppath}.`));
        }
      } else if (propKind === "pos_int") {
        if (!isPosInt(pv)) {
          issues.push(issue(ppath, `Expected positive integer at ${ppath}.`));
        }
      } else if (propKind === "source_kind") {
        if (typeof pv !== "string" || !SOURCE_KINDS_SET.has(pv)) {
          issues.push(
            issue(
              ppath,
              `Invalid source kind '${String(pv)}'; expected one of ${JSON.stringify(SOURCE_KINDS)}.`,
            ),
          );
        }
      } else if (propKind === "block_role") {
        if (typeof pv !== "string" || !BLOCK_ROLES_SET.has(pv)) {
          issues.push(
            issue(
              ppath,
              `Invalid block role '${String(pv)}'; expected one of ${JSON.stringify(BLOCK_ROLES)}.`,
            ),
          );
        }
      } else if (propKind === "refs") {
        if (
          !Array.isArray(pv) ||
          pv.length < 1 ||
          !pv.every((x) => isNonBlankStr(x)) ||
          new Set(pv).size !== pv.length
        ) {
          issues.push(
            issue(ppath, `Expected non-empty array of unique non-blank strings at ${ppath}.`),
          );
        }
      }
    }
  }
}

function validateStructureFast(page: unknown): ValidationIssue[] {
  if (!isPlainObject(page)) {
    return [issue("$", "Wiki page payload must be a JSON object.")];
  }
  const issues: ValidationIssue[] = [];
  const presentKeys = new Set(Object.keys(page));
  for (const spec of FIELD_REGISTRY) {
    if (!presentKeys.has(spec.name)) {
      issues.push(issue("$", `'${spec.name}' is a required property.`));
    }
  }
  for (const extra of [...presentKeys].filter((k) => !(k in FIELD_SPECS_BY_NAME)).sort()) {
    issues.push(issue("$", `Additional properties are not allowed ('${extra}' was unexpected).`));
  }

  for (const spec of FIELD_REGISTRY) {
    if (!presentKeys.has(spec.name)) continue;
    const val = page[spec.name];
    const path = `$.${spec.name}`;
    if (spec.kind === "const_int") {
      if (typeof val !== "number" || !Number.isInteger(val) || val !== SCHEMA_VERSION) {
        issues.push(issue(path, `Expected integer constant ${SCHEMA_VERSION}.`));
      }
    } else if (spec.kind === "positive_int") {
      if (!isPosInt(val)) {
        issues.push(issue(path, "Expected positive integer >= 1."));
      }
    } else if (spec.kind === "quality_score") {
      if (
        typeof val !== "number" ||
        !Number.isFinite(val) ||
        (val !== -1 && (val < 0 || val > 100))
      ) {
        issues.push(
          issue(path, "Expected number in [0, 100], or -1 when Decisions API is unavailable."),
        );
      }
    } else if (spec.kind === "timestamp") {
      if (!isValidTimestamp(val)) {
        issues.push(issue(path, "Expected UTC ISO-8601 timestamp ending with 'Z' or '+00:00'."));
      }
    } else if (spec.kind === "date") {
      if (!isValidDate(val)) {
        issues.push(issue(path, "Expected ISO date string 'YYYY-MM-DD'."));
      }
    } else if (spec.kind === "enum") {
      if (typeof val !== "string" || !spec.enum_values.includes(val)) {
        issues.push(issue(path, `Expected one of ${JSON.stringify(spec.enum_values)}.`));
      }
    } else if (spec.kind === "enum_list") {
      const minItems = spec.allow_empty ? 0 : 1;
      if (!Array.isArray(val)) {
        issues.push(
          issue(path, `Expected array with at least ${minItems} of ${JSON.stringify(spec.enum_values)}.`),
        );
      } else if (val.length < minItems) {
        issues.push(issue(path, `${path} requires at least ${minItems} item(s).`));
      } else {
        for (let idx = 0; idx < val.length; idx++) {
          if (typeof val[idx] !== "string" || !spec.enum_values.includes(val[idx])) {
            issues.push(
              issue(
                `${path}[${idx}]`,
                `Expected one of ${JSON.stringify(spec.enum_values)} at ${path}[${idx}].`,
              ),
            );
          }
        }
        if (spec.unique_items && new Set(val).size !== val.length) {
          issues.push(issue(path, `Duplicate items are not allowed in ${path}.`));
        }
      }
    } else if (spec.kind === "scalar_str" || spec.kind === "cited_str") {
      if (!isNonBlankStr(val)) {
        issues.push(issue(path, `Expected non-blank string at ${path}.`));
      }
    } else if (spec.kind === "tag_list") {
      const minItems = spec.allow_empty ? 0 : 1;
      if (!Array.isArray(val)) {
        issues.push(issue(path, `Expected array of canonical tags at ${path}.`));
      } else if (val.length < minItems) {
        issues.push(issue(path, `${path} requires at least ${minItems} canonical tag(s).`));
      } else {
        for (let idx = 0; idx < val.length; idx++) {
          const item = val[idx];
          if (typeof item !== "string" || !isCanonicalTag(item)) {
            issues.push(
              issue(
                `${path}[${idx}]`,
                `Invalid canonical tag '${String(item)}': must match ${CANONICAL_TAG_PATTERN} (1..${TAG_MAX_LENGTH} chars).`,
              ),
            );
          }
        }
        if (spec.unique_items && new Set(val).size !== val.length) {
          issues.push(issue(path, `Duplicate items are not allowed in ${path}.`));
        }
      }
    } else if (
      spec.kind === "str_list" ||
      spec.kind === "cited_list" ||
      spec.kind === "anchored_step_list" ||
      spec.kind === "verification_list" ||
      spec.kind === "claim_list" ||
      spec.kind === "conflict_list" ||
      spec.kind === "relation_list"
    ) {
      const minItems = spec.allow_empty ? 0 : 1;
      if (!Array.isArray(val)) {
        issues.push(issue(path, `Expected array of strings at ${path}.`));
      } else if (val.length < minItems) {
        issues.push(issue(path, `${path} requires at least ${minItems} item(s).`));
      } else {
        for (let idx = 0; idx < val.length; idx++) {
          if (!isNonBlankStr(val[idx])) {
            issues.push(issue(`${path}[${idx}]`, `Expected non-blank string at ${path}[${idx}].`));
          }
        }
        if (spec.unique_items && new Set(val).size !== val.length) {
          issues.push(issue(path, `Duplicate items are not allowed in ${path}.`));
        }
      }
    } else if (spec.kind === "entity_list") {
      validateEntityList(spec.name, val, issues);
    }
  }
  return issues;
}

export function parseCitedEntry(raw: string): [string, string[]] | null {
  const stripped = raw.trim();
  if (!stripped.endsWith("]")) return null;
  const markerIdx = stripped.lastIndexOf("[^");
  if (markerIdx <= 0) return null;
  const refsSegment = stripped.slice(markerIdx + 2, -1);
  if (refsSegment.includes("[") || refsSegment.includes("]")) return null;
  const body = stripped.slice(0, markerIdx).trimEnd();
  const refsRaw = refsSegment
    .split(",")
    .map((r) => r.trim())
    .filter((r) => r.length > 0);
  if (!body || refsRaw.length === 0 || new Set(refsRaw).size !== refsRaw.length) {
    return null;
  }
  return [body, refsRaw];
}

export function parseAnchoredStep(raw: string): [string, string, string[]] | null {
  const cited = parseCitedEntry(raw);
  if (!cited) return null;
  const [body, srcIds] = cited;
  const match = ANCHOR_PREFIX_RE.exec(body);
  if (!match) return null;
  const purpose = match[2].trim();
  if (!purpose) return null;
  return [match[1], purpose, srcIds];
}

export function parseVerificationEntry(raw: string): [string, string, string[]] | null {
  const cited = parseCitedEntry(raw);
  if (!cited) return null;
  const [body, srcIds] = cited;
  const match = BRACKET_PREFIX_RE.exec(body);
  if (!match) return null;
  const status = match[1].trim();
  const detail = match[2].trim();
  if (!VERIFICATION_STATUSES_SET.has(status) || !detail.includes("=>")) return null;
  const idx = detail.indexOf("=>");
  const left = detail.slice(0, idx).trim();
  const right = detail.slice(idx + 2).trim();
  if (!left || !right) return null;
  return [status, detail, srcIds];
}

export function parseClaimEntry(raw: string): [string, string[], string, string[]] | null {
  const cited = parseCitedEntry(raw);
  if (!cited) return null;
  const [body, srcIds] = cited;
  const match = BRACKET_PREFIX_RE.exec(body);
  if (!match) return null;
  const basis = match[1].trim();
  if (!CLAIM_BASES_SET.has(basis)) return null;
  let rest = match[2].trim();
  const blockIds: string[] = [];
  while (rest.startsWith("#")) {
    const m = ANCHOR_PREFIX_RE.exec(rest);
    if (!m) break;
    blockIds.push(m[1]);
    rest = m[2].trim();
  }
  if (blockIds.length === 0 || !rest || new Set(blockIds).size !== blockIds.length) {
    return null;
  }
  return [basis, blockIds, rest, srcIds];
}

export function parseConflictEntry(raw: string): [string, string, string[]] | null {
  const cited = parseCitedEntry(raw);
  if (!cited) return null;
  const [body, srcIds] = cited;
  if (srcIds.length < 2) return null;
  const match = BRACKET_PREFIX_RE.exec(body);
  if (!match) return null;
  const status = match[1].trim();
  const desc = match[2].trim();
  if (!CONFLICT_STATUSES_SET.has(status) || !desc) return null;
  return [status, desc, srcIds];
}

export function parseRelationEntry(raw: string): [string, string] | null {
  const match = RELATION_RE.exec(raw.trim());
  if (!match) return null;
  const relType = match[1];
  const targetId = match[2];
  if (!RELATION_TYPES_SET.has(relType) || !targetId) return null;
  return [relType, targetId];
}

export function iterAllBlocks(page: Record<string, unknown>): Record<string, unknown>[] {
  const unified: Record<string, unknown>[] = [];
  for (const [fieldName, kind] of BLOCK_ARRAY_KINDS) {
    const arr = page[fieldName];
    if (Array.isArray(arr)) {
      for (const blk of arr) {
        if (isPlainObject(blk)) {
          unified.push({ kind, ...blk });
        }
      }
    }
  }
  unified.sort((a, b) => {
    const pa = Number(a.position ?? 0);
    const pb = Number(b.position ?? 0);
    if (pa !== pb) return pa - pb;
    return String(a.id ?? "").localeCompare(String(b.id ?? ""));
  });
  return unified;
}

export function extractAllBlockIds(page: Record<string, unknown>): Set<string> {
  return new Set(iterAllBlocks(page).map((b) => String(b.id)));
}

export function extractAllRelations(page: Record<string, unknown>): [string, string][] {
  const parsed: [string, string][] = [];
  const rawList = page.relations;
  if (Array.isArray(rawList)) {
    for (const raw of rawList) {
      const pair = parseRelationEntry(String(raw));
      if (pair) parsed.push(pair);
    }
  }
  return parsed;
}

function checkSourceIds(
  sourceIds: readonly string[],
  sourcesById: Record<string, Record<string, unknown>>,
  path: string,
): ValidationIssue[] {
  const errs: ValidationIssue[] = [];
  for (const sid of sourceIds) {
    if (!(sid in sourcesById)) {
      errs.push(issue(path, `Dangling source_id '${sid}': not defined in $.sources.`));
    }
  }
  return errs;
}

function checkCitedBody(body: string, allowUnknown: boolean, path: string): ValidationIssue[] {
  const unknownMatch = UNKNOWN_PREFIX_RE.exec(body);
  if (unknownMatch) {
    if (!allowUnknown) {
      return [
        issue(
          path,
          `Field at ${path} does not permit 'unknown: ...'; only ${JSON.stringify(UNKNOWN_ALLOWED_FIELDS)} allow unknown.`,
        ),
      ];
    }
    const detail = unknownMatch[1].trim();
    if (!detail || isBarePlaceholder(detail)) {
      return [
        issue(
          path,
          "Evidence-backed 'unknown: <detail> [^src-id]' must explain checked material and why value is unknown.",
        ),
      ];
    }
    return [];
  }
  if (isBarePlaceholder(body)) {
    return [
      issue(
        path,
        `Unsupported bare placeholder/unknown value '${body}'. Use 'unknown: <checked material and reason> [^src-id]' where permitted.`,
      ),
    ];
  }
  return [];
}


// Evidence must point at something checkable: a URL, a document/asset, an
// image, a page/line/section, a dated observation, or a wiki revision.
// Vague attribution ("quoted consistently by multiple independent sources")
// is not evidence and is rejected wherever it appears in the flat fields,
// unless the same string also carries a concrete pointer. When no evidence
// can be provided, omit the claim instead of explaining it away.
const CONCRETE_POINTER_RE =
  /(https?:\/\/\S+)|([a-z0-9-]+(?:\.[a-z0-9-]+)+\/[\w\-./~%#?=&]+)|(asset-[a-z0-9][a-z0-9-]*)|(\b[\w./-]+\.(?:pdf|png|jpe?g|webp|gif|md|txt|log|json|ya?ml|toml|csv|docx?|xlsx?|pptx?)\b)|((?:page|line|section|chapter|revision|rev\.?|p\.)\s*\d+)|((?:第\s*\d+\s*[页行节章条])|(\d{4}-\d{2}-\d{2}))/i;
const VAGUE_EVIDENCE_RES: readonly RegExp[] = [
  /原文经[^。；;]*引用/,
  /多个独立来源/,
  /多家[^。；;]{0,12}(?:报道|引用|证实)/,
  /据多个来源/,
  /一致(?:引用|报道|证实)/,
  /multiple (?:independent )?sources/i,
  /widely reported/i,
  /sources (?:say|confirm|report)/i,
  /reportedly/i,
];

function hasConcretePointer(text: string): boolean {
  return CONCRETE_POINTER_RE.test(text);
}

function checkVagueEvidence(page: Record<string, unknown>): ValidationIssue[] {
  const issues: ValidationIssue[] = [];
  const walk = (value: unknown, path: string): void => {
    if (typeof value === "string") {
      if (
        VAGUE_EVIDENCE_RES.some((re) => re.test(value)) &&
        !hasConcretePointer(value)
      ) {
        issues.push(
          issue(
            path,
            `Vague evidence attribution at ${path} is not accepted: cite a concrete URL, document, image, or other checkable evidence, or omit the claim.`,
          ),
        );
      }
    } else if (Array.isArray(value)) {
      value.forEach((item, idx) => walk(item, `${path}[${idx}]`));
    } else if (isPlainObject(value)) {
      for (const [key, item] of Object.entries(value)) walk(item, `${path}.${key}`);
    }
  };
  walk(page, "$");
  return issues;
}

function checkSourceEvidence(
  sources: Record<string, unknown>[],
): ValidationIssue[] {
  const issues: ValidationIssue[] = [];
  const seenTriples = new Set<string>();
  for (let idx = 0; idx < sources.length; idx++) {
    const src = sources[idx];
    const triple = `${String(src.kind)}\0${String(src.ref)}\0${String(src.locator)}`;
    if (seenTriples.has(triple)) {
      issues.push(
        issue(
          `$.sources[${idx}]`,
          "Duplicate source (same kind, ref, and locator as an earlier source); one piece of evidence cannot pose as several.",
        ),
      );
    }
    seenTriples.add(triple);
  }
  for (let idx = 0; idx < sources.length; idx++) {
    const src = sources[idx];
    const kind = String(src.kind);
    const ref = String(src.ref ?? "");
    const locator = String(src.locator ?? "");
    const combined = `${ref} ${locator}`;
    const path = `$.sources[${idx}]`;
    if (kind === "web" && !hasConcretePointer(combined)) {
      issues.push(
        issue(
          `${path}.locator`,
          "Web source must carry a concrete URL (in ref or locator) plus the section/position checked; a description of the page is not evidence.",
        ),
      );
    } else if (
      kind === "file" &&
      !hasConcretePointer(combined) &&
      !/全文|entire|whole/i.test(locator)
    ) {
      issues.push(
        issue(
          `${path}.locator`,
          "File source must identify the document/asset and a page, line, or section locator (or the entire record).",
        ),
      );
    } else if (kind === "observation" && !hasConcretePointer(combined)) {
      issues.push(
        issue(
          `${path}.locator`,
          "Observation source must carry a date/time or a concrete run/artifact identifier.",
        ),
      );
    } else if (
      kind === "wiki_revision" &&
      !/(?:revision|rev\.?|版本)\s*\d+/i.test(combined)
    ) {
      issues.push(
        issue(
          `${path}.locator`,
          "Wiki revision source must name the page and its revision number.",
        ),
      );
    } else if (kind === "email" && !hasConcretePointer(combined) && !/body|全文/i.test(locator)) {
      issues.push(
        issue(
          `${path}.locator`,
          "Email source must identify the retained message/asset and where in it the evidence sits.",
        ),
      );
    }
  }
  return issues;
}

function validateCrossReferences(page: Record<string, unknown>): ValidationIssue[] {
  const issues: ValidationIssue[] = [];

  const sourcesById: Record<string, Record<string, unknown>> = Object.create(null);
  const sources = page.sources as Record<string, unknown>[];
  for (let idx = 0; idx < sources.length; idx++) {
    const src = sources[idx];
    const sid = String(src.id);
    if (sid in sourcesById) {
      issues.push(issue(`$.sources[${idx}].id`, `Duplicate source id '${sid}'.`));
    } else {
      sourcesById[sid] = src;
    }
  }

  issues.push(...checkVagueEvidence(page));
  issues.push(...checkSourceEvidence(sources));

  const attachmentsById: Record<string, Record<string, unknown>> = Object.create(null);
  const attachments = page.attachments as Record<string, unknown>[];
  for (let idx = 0; idx < attachments.length; idx++) {
    const att = attachments[idx];
    const aid = String(att.asset_id);
    if (aid in attachmentsById) {
      issues.push(issue(`$.attachments[${idx}].asset_id`, `Duplicate attachment asset_id '${aid}'.`));
    } else {
      attachmentsById[aid] = att;
    }
  }

  const blocksById: Record<string, Record<string, unknown>> = Object.create(null);
  const seenPositions = new Set<number>();
  let totalBlocks = 0;
  for (const [fieldName, kind] of BLOCK_ARRAY_KINDS) {
    const arr = page[fieldName] as Record<string, unknown>[];
    for (let idx = 0; idx < arr.length; idx++) {
      const blk = arr[idx];
      totalBlocks += 1;
      const bid = String(blk.id);
      const pos = Number(blk.position);
      if (bid in blocksById) {
        issues.push(issue(`$.${fieldName}[${idx}].id`, `Duplicate block id '${bid}' across block arrays.`));
      } else {
        blocksById[bid] = { kind, ...blk };
      }
      if (seenPositions.has(pos)) {
        issues.push(issue(`$.${fieldName}[${idx}].position`, `Duplicate block position ${pos}.`));
      } else {
        seenPositions.add(pos);
      }

      issues.push(
        ...checkSourceIds(blk.source_ids as string[], sourcesById, `$.${fieldName}[${idx}].source_ids`),
      );
      if (kind === "text" && isBarePlaceholder(String(blk.text))) {
        issues.push(issue(`$.${fieldName}[${idx}].text`, `Unsupported placeholder text '${String(blk.text)}'.`));
      } else if (kind === "asset" && !(String(blk.asset_id) in attachmentsById)) {
        issues.push(
          issue(
            `$.${fieldName}[${idx}].asset_id`,
            `Dangling asset_id '${String(blk.asset_id)}': not defined in $.attachments.`,
          ),
        );
      } else if (
        kind === "inclusion" &&
        blk.target_page_id === page.page_id &&
        blk.target_revision === page.revision
      ) {
        issues.push(
          issue(
            `$.${fieldName}[${idx}]`,
            "Inclusion block cannot reference the same page_id and revision being submitted.",
          ),
        );
      }
    }
  }

  if (totalBlocks < 1) {
    issues.push(
      issue(
        "$.text_blocks",
        "At least one block is required across text_blocks, code_blocks, asset_blocks, and inclusion_blocks.",
      ),
    );
  }

  issues.push(
    ...checkSourceIds(
      page.applicability_source_ids as string[],
      sourcesById,
      "$.applicability_source_ids",
    ),
  );
  const appDesc = String(page.applicability_description);
  if (page.applicability_status === "unknown" && isBarePlaceholder(appDesc)) {
    issues.push(
      issue(
        "$.applicability_description",
        "applicability_status='unknown' requires identifying checked material, source location, and reason.",
      ),
    );
  } else if (page.applicability_status === "known" && isBarePlaceholder(appDesc)) {
    issues.push(
      issue(
        "$.applicability_description",
        `Unsupported bare placeholder '${appDesc}' when applicability_status='known'.`,
      ),
    );
  }

  for (const spec of FIELD_REGISTRY) {
    const val = page[spec.name];
    if (spec.kind === "scalar_str" && spec.name !== "applicability_description") {
      if (isBarePlaceholder(String(val))) {
        issues.push(
          issue(`$.${spec.name}`, `Unsupported placeholder/unknown value '${String(val)}' on $.${spec.name}.`),
        );
      }
    } else if (spec.kind === "tag_list") {
      const arr = val as string[];
      for (let idx = 0; idx < arr.length; idx++) {
        const item = arr[idx];
        if (!isCanonicalTag(item) || isBarePlaceholder(item)) {
          issues.push(
            issue(
              `$.${spec.name}[${idx}]`,
              `Invalid canonical tag '${item}': must match ${CANONICAL_TAG_PATTERN} (lowercase ASCII/digits/CJK, single hyphens, max ${TAG_MAX_LENGTH} chars).`,
            ),
          );
        }
      }
    } else if (spec.kind === "cited_str") {
      const parsed = parseCitedEntry(String(val));
      if (!parsed) {
        issues.push(
          issue(`$.${spec.name}`, `Field $.${spec.name} must end with unique source citation(s) '[^src-id]'.`),
        );
      } else {
        const [body, srcIds] = parsed;
        issues.push(...checkCitedBody(body, spec.allow_unknown, `$.${spec.name}`));
        issues.push(...checkSourceIds(srcIds, sourcesById, `$.${spec.name}`));
      }
    } else if (spec.kind === "cited_list") {
      const arr = val as string[];
      for (let idx = 0; idx < arr.length; idx++) {
        const parsed = parseCitedEntry(arr[idx]);
        if (!parsed) {
          issues.push(
            issue(`$.${spec.name}[${idx}]`, "Cited fact must end with unique source citation(s) '[^src-id]'."),
          );
        } else {
          const [body, srcIds] = parsed;
          issues.push(...checkCitedBody(body, spec.allow_unknown, `$.${spec.name}[${idx}]`));
          issues.push(...checkSourceIds(srcIds, sourcesById, `$.${spec.name}[${idx}]`));
        }
      }
    } else if (spec.kind === "anchored_step_list") {
      const arr = val as string[];
      for (let idx = 0; idx < arr.length; idx++) {
        const step = parseAnchoredStep(arr[idx]);
        if (!step) {
          issues.push(issue(`$.${spec.name}[${idx}]`, "Step must match '#<block_id> <purpose> [^src-id]'."));
        } else {
          const [blkId, purpose, srcIds] = step;
          if (!(blkId in blocksById)) {
            issues.push(
              issue(`$.${spec.name}[${idx}]`, `Dangling block_id '${blkId}': not defined in page block arrays.`),
            );
          }
          issues.push(...checkCitedBody(purpose, false, `$.${spec.name}[${idx}]`));
          issues.push(...checkSourceIds(srcIds, sourcesById, `$.${spec.name}[${idx}]`));
        }
      }
    } else if (spec.kind === "verification_list") {
      const arr = val as string[];
      for (let idx = 0; idx < arr.length; idx++) {
        const chk = parseVerificationEntry(arr[idx]);
        if (!chk) {
          issues.push(
            issue(
              `$.${spec.name}[${idx}]`,
              "Verification entry must match '[documented|passed|failed] <method> => <expected> [^src-id]'.",
            ),
          );
        } else {
          const [status, detail, srcIds] = chk;
          issues.push(...checkCitedBody(detail, false, `$.${spec.name}[${idx}]`));
          const srcErrs = checkSourceIds(srcIds, sourcesById, `$.${spec.name}[${idx}]`);
          issues.push(...srcErrs);
          if ((status === "passed" || status === "failed") && srcErrs.length === 0) {
            const hasExec = srcIds.some((s) =>
              EXECUTION_RECORD_SOURCE_KINDS.has(String(sourcesById[s].kind)),
            );
            if (!hasExec) {
              issues.push(
                issue(
                  `$.${spec.name}[${idx}]`,
                  `Verification status '${status}' requires at least one execution-record source (observation, file, or email).`,
                ),
              );
            }
          }
        }
      }
    } else if (spec.kind === "claim_list") {
      const arr = val as string[];
      for (let idx = 0; idx < arr.length; idx++) {
        const clm = parseClaimEntry(arr[idx]);
        if (!clm) {
          issues.push(
            issue(
              `$.${spec.name}[${idx}]`,
              "Claim must match '[quote|observation|inference] #<block_id> <statement> [^src-id]'.",
            ),
          );
        } else {
          const [basis, blkIds, stmt, srcIds] = clm;
          if (
            basis === "quote" &&
            !blkIds.some(
              (bid) => blocksById[bid]?.kind === "text" && blocksById[bid]?.role === "source",
            )
          ) {
            issues.push(
              issue(
                `$.${spec.name}[${idx}]`,
                "A [quote] claim must anchor at least one text block with role 'source' holding the quoted original.",
              ),
            );
          }
          for (const bid of blkIds) {
            if (!(bid in blocksById)) {
              issues.push(
                issue(
                  `$.${spec.name}[${idx}]`,
                  `Dangling claim block_id '${bid}': not defined in page block arrays.`,
                ),
              );
            }
          }
          issues.push(...checkCitedBody(stmt, false, `$.${spec.name}[${idx}]`));
          issues.push(...checkSourceIds(srcIds, sourcesById, `$.${spec.name}[${idx}]`));
        }
      }
    } else if (spec.kind === "conflict_list") {
      const arr = val as string[];
      for (let idx = 0; idx < arr.length; idx++) {
        const cnf = parseConflictEntry(arr[idx]);
        if (!cnf) {
          issues.push(
            issue(
              `$.${spec.name}[${idx}]`,
              "Conflict must match '[open|resolved] <description> [^s1,s2]' with >=2 unique sources.",
            ),
          );
        } else {
          const [, desc, srcIds] = cnf;
          issues.push(...checkCitedBody(desc, false, `$.${spec.name}[${idx}]`));
          const srcErrs = checkSourceIds(srcIds, sourcesById, `$.${spec.name}[${idx}]`);
          issues.push(...srcErrs);
          if (srcErrs.length === 0) {
            const distinctLocs = new Set(
              srcIds.map(
                (s) =>
                  `${String(sourcesById[s].kind)}\0${String(sourcesById[s].ref)}\0${String(sourcesById[s].locator)}`,
              ),
            );
            if (distinctLocs.size < 2) {
              issues.push(
                issue(
                  `$.${spec.name}[${idx}]`,
                  "Conflict must cite at least two distinct locatable sources.",
                ),
              );
            }
          }
        }
      }
    } else if (spec.kind === "relation_list") {
      const arr = val as string[];
      for (let idx = 0; idx < arr.length; idx++) {
        const rel = parseRelationEntry(arr[idx]);
        if (!rel) {
          issues.push(
            issue(
              `$.${spec.name}[${idx}]`,
              `Relation must match '<registered_type>:<page_id>' with type in ${JSON.stringify(REGISTERED_RELATION_TYPES)}.`,
            ),
          );
        } else {
          const [, targetId] = rel;
          if (targetId === page.page_id) {
            issues.push(issue(`$.${spec.name}[${idx}]`, "Relation cannot target the page itself."));
          }
        }
      }
    }
  }

  if (page.revision === 1) {
    const expectedIds = new Set(Object.keys(blocksById));
    const declaredIds = new Set(page.changed_blocks as string[]);
    const missing = [...expectedIds].filter((id) => !declaredIds.has(id)).sort();
    const extra = [...declaredIds].filter((id) => !expectedIds.has(id)).sort();
    if (missing.length > 0) {
      issues.push(
        issue(
          "$.changed_blocks",
          `Initial revision (revision=1) must list all block IDs in changed_blocks; missing: ${JSON.stringify(missing)}.`,
        ),
      );
    }
    if (extra.length > 0) {
      issues.push(
        issue(
          "$.changed_blocks",
          `Initial revision changed_blocks contains unknown block IDs: ${JSON.stringify(extra)}.`,
        ),
      );
    }
  }

  const citedSourceIds = new Set<string>();
  const collectCited = (value: unknown): void => {
    if (typeof value === "string") {
      for (const m of value.matchAll(/\[\^([^\]]+)\]/g)) {
        for (const id of m[1].split(",")) citedSourceIds.add(id.trim());
      }
    } else if (Array.isArray(value)) {
      value.forEach(collectCited);
    } else if (isPlainObject(value)) {
      for (const [key, item] of Object.entries(value)) {
        if (key === "source_ids" && Array.isArray(item)) {
          for (const id of item) citedSourceIds.add(String(id));
        } else if (key !== "sources") {
          collectCited(item);
        }
      }
    }
  };
  collectCited(page);
  for (const id of page.applicability_source_ids as string[]) citedSourceIds.add(id);
  for (let idx = 0; idx < sources.length; idx++) {
    if (!citedSourceIds.has(String(sources[idx].id))) {
      issues.push(
        issue(
          `$.sources[${idx}].id`,
          `Source '${String(sources[idx].id)}' is never cited; decorative evidence is not accepted.`,
        ),
      );
    }
  }
  if ((page.applicability_source_ids as string[]).length === 0) {
    issues.push(
      issue(
        "$.applicability_source_ids",
        "Applicability must be backed by at least one cited source.",
      ),
    );
  }

  return issues;
}

export function validatePage(page: unknown): ValidationIssue[] {
  const schemaErrors = validateStructureFast(page);
  if (schemaErrors.length > 0) {
    return schemaErrors;
  }
  return validateCrossReferences(page as Record<string, unknown>);
}

export function validatePageTransition(
  page: Record<string, unknown>,
  previousPage: Record<string, unknown>,
  retiredBlockIds: ReadonlySet<string>,
): ValidationIssue[] {
  const issues = validatePage(page);
  if (issues.length > 0) return issues;

  const transitionIssues: ValidationIssue[] = [];
  if (page.page_id !== previousPage.page_id) {
    transitionIssues.push(
      issue(
        "$.page_id",
        `page_id '${String(page.page_id)}' does not match previous page_id '${String(previousPage.page_id)}'.`,
      ),
    );
  }

  const expectedRevision = Number(previousPage.revision) + 1;
  if (page.revision !== expectedRevision) {
    transitionIssues.push(
      issue(
        "$.revision",
        `Expected revision ${expectedRevision} based on previous ${String(previousPage.revision)}, got ${String(page.revision)}.`,
      ),
    );
  }

  const currentIds = extractAllBlockIds(page);
  const previousIds = extractAllBlockIds(previousPage);
  const declaredChanged = new Set(page.changed_blocks as string[]);

  const invalidChanged = [...declaredChanged]
    .filter((id) => !currentIds.has(id) && !previousIds.has(id))
    .sort();
  if (invalidChanged.length > 0) {
    transitionIssues.push(
      issue(
        "$.changed_blocks",
        `changed_blocks contains IDs absent from both current and previous versions: ${JSON.stringify(invalidChanged)}.`,
      ),
    );
  }

  const diffIds = new Set<string>();
  for (const id of currentIds) if (!previousIds.has(id)) diffIds.add(id);
  for (const id of previousIds) if (!currentIds.has(id)) diffIds.add(id);
  const unrecorded = [...diffIds].filter((id) => !declaredChanged.has(id)).sort();
  if (unrecorded.length > 0) {
    transitionIssues.push(
      issue(
        "$.changed_blocks",
        `Added or removed block IDs must appear in changed_blocks: ${JSON.stringify(unrecorded)}.`,
      ),
    );
  }

  const reused = [...currentIds].filter((id) => retiredBlockIds.has(id)).sort();
  if (reused.length > 0) {
    transitionIssues.push(
      issue("$.text_blocks", `Removed block IDs cannot be reused: ${JSON.stringify(reused)}.`),
    );
  }

  return transitionIssues;
}

export function buildContractDocument(): Record<string, unknown> {
  return {
    api_version: API_VERSION,
    schema_version: SCHEMA_VERSION,
    design_philosophy: "Horizontal-Vertical Weaving",
    field_count: FIELD_COUNT,
    instructions: MCP_CONTRACT_INSTRUCTIONS,
    rejection_consequences:
      "Missing or extra fields, malformed tags, dangling citations or block anchors, " +
      "duplicate IDs, unsupported bare unknown/filler values, or fabricated facts cause " +
      "rejection of the entire submission without creating a formal version.",
    unknown_allowed_fields: [...UNKNOWN_ALLOWED_FIELDS],
    empty_array_allowed_fields: [...EMPTY_ALLOWED_ARRAY_FIELDS],
    non_empty_array_fields: FIELD_REGISTRY.filter(
      (s) => !s.allow_empty && (s.kind.endsWith("_list") || s.name === "sources"),
    ).map((s) => s.name),
    tag_style_rules: {
      pattern: CANONICAL_TAG_PATTERN,
      max_length: TAG_MAX_LENGTH,
      min_items: 1,
      examples: ["centos7", "jenkins", "jdk", "rocky-linux-9"],
      correlation_note:
        "Always use plural 'tags'. Every saved page syncs the dedicated page_tags index " +
        "for cross-page lookup (find_pages_by_tags, list_wiki_tags), shared_tag graph " +
        "edges, permission rules, and versioned tag conflict checks on fragment inclusion.",
    },
    registered_relation_types: [...REGISTERED_RELATION_TYPES],
    execution_record_source_kinds: [...EXECUTION_RECORD_SOURCE_KINDS].sort(),
    citation_syntax: {
      cited_str_and_list: "<fact text> [^src-id] (or [^s1,s2])",
      evidence_backed_unknown: "unknown: <checked material and reason> [^src-id]",
      anchored_steps: "#<block_id> <purpose> [^src-id]",
      verification: "[documented|passed|failed] <method> => <expected> [^src-id]",
      claims: "[quote|observation|inference] #<block_id> <statement> [^src-id]",
      conflicts: "[open|resolved] <description> [^s1,s2]",
      relations: "<registered_type>:<target_page_id>",
    },
    field_registry: FIELD_REGISTRY.map((spec) => ({
      name: spec.name,
      kind: spec.kind,
      allow_unknown: spec.allow_unknown,
      allow_empty: spec.allow_empty,
      description: spec.description,
    })),
    schema: PAGE_SCHEMA,
  };
}
