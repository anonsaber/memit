/**
 * SEO and GEO (Generative Engine Optimization) endpoints for Memit.
 *
 * Provides /llms.txt, /llms-full.txt, /robots.txt, /sitemap.xml, and
 * /og-image.webp without exposing any public HTML wiki pages.
 */

import { LANDING_ART_DATA_URI } from "./landing-art.js";

export const CANONICAL_PUBLIC_ORIGIN = "https://memit.motofans.club";

export function resolvePublicOrigin(publicBaseUrl: string): string {
  const cleaned = publicBaseUrl.trim().replace(/\/+$/, "");
  return cleaned || CANONICAL_PUBLIC_ORIGIN;
}

let cachedOgBytes: Uint8Array | null = null;

export function getOgImageBytes(): Uint8Array {
  if (cachedOgBytes) return cachedOgBytes;
  const prefix = "data:image/webp;base64,";
  const encoded = LANDING_ART_DATA_URI.startsWith(prefix)
    ? LANDING_ART_DATA_URI.slice(prefix.length)
    : LANDING_ART_DATA_URI;
  const binary = atob(encoded);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) {
    bytes[i] = binary.charCodeAt(i);
  }
  cachedOgBytes = bytes;
  return bytes;
}

export function buildLlmsTxt(baseUrl: string): string {
  const origin = baseUrl.replace(/\/+$/, "");
  return `# Memit

> Evidence-backed, AI-native structured wiki built for AI agents first — and auditable by humans. Runs on Cloudflare Workers (TypeScript), D1, R2, and Vectorize.

## Why Memit Is Different

- **vs. Human-oriented AI notes / Second Brains (Notion, Obsidian, Mem.ai):** Those optimize for human reading and layout; free-form text imposes no hard constraints, so AI writes easily duplicate pages, lose context, and drift on updates.
- **vs. Agent Memory / RAG layers (Mem0, Zep, Letta):** Those extract memories automatically into vector or graph black boxes that humans cannot audit like a Wiki to check *which email and page a conclusion came from, when it expires, or under what assumptions it changed*.
- **Memit puts the constraint before the write:** Every submission must pass a flat 30+-field zero-nesting contract and server-side LLM review that rejects **fabricated citations, inference presented as fact, and lazy placeholders** before creating an immutable version.

## Read-Only MCP Quickstart (No Auth Required)

- MCP endpoint (Streamable HTTP): \`${origin}/mcp\`
- Installable Agent Skill: \`${origin}/download/skill.zip\`
- Public read-only starter pages (\`read_wiki_page\` or \`GET ${origin}/api/v1/pages/{page_id}\`):
  - \`memit-how-to-use\`: MCP, HTTP API, and email workflow
  - \`memit-development-philosophy\`: First Principles and Horizontal-Vertical Weaving architecture

## 3-Minute Cloudflare Deploy

\`\`\`bash
git clone https://github.com/anonsaber/memit.git && cd memit
npx wrangler login
npx wrangler d1 create memit-wiki
npx wrangler r2 bucket create memit-wiki-blobs
npx wrangler vectorize create memit-vectors --dimensions 1024 --metric cosine
npx wrangler d1 migrations apply memit-wiki --remote
npx wrangler secret put LLM_API_KEY
npm ci && npx wrangler deploy
\`\`\`

## Links

- [Homepage](${origin}/): Bilingual overview and Agent Skill installer
- [Full LLM Reference](${origin}/llms-full.txt): Complete architecture, endpoints, and deployment guide
- [GitHub Repository](https://github.com/anonsaber/memit): Source code (MIT License)
`;
}

export function buildLlmsFullTxt(
  baseUrl: string,
  fieldCount: number,
  apiVersion: string,
  schemaVersion: number,
): string {
  const origin = baseUrl.replace(/\/+$/, "");
  return `# Memit — Complete Reference for AI Agents & Crawlers

> Canonical URL: ${origin}/
> API Version: \`${apiVersion}\` | Schema Version: \`${schemaVersion}\` | Required Flat Fields: \`${fieldCount}\`
> Repository: https://github.com/anonsaber/memit (MIT License)

## 1. Core Positioning

Memit is an evidence-backed knowledge base designed for AI agents as primary readers and maintainers, while remaining fully auditable by humans:

1. **Constrained before the write, not cleaned up after:** Every formal submission must satisfy all ${fieldCount} flat top-level fields (zero multi-level nesting) and pass server-side LLM review before a version is saved.
2. **Evidence & separation of claims:** Facts end with trailing citations (\`[^src-id]\`) pointing to declared \`sources\` (emails, PDF page numbers, execution logs). Text blocks strictly separate source quotes (\`source\`), summaries (\`summary\`), observations (\`observation\`), and inferences (\`inference\`).
3. **Shelf-life tracking:** Every page declares \`review_by\` (\`YYYY-MM-DD\`) and \`review_basis\` instead of pretending knowledge is timeless.
4. **Horizontal-Vertical Weaving:** Canonical free-style \`tags\` connect pages across domains via \`page_tags\`, \`shared_tag\` graph edges, and version-conflict detection (\`centos7\` vs \`centos8\`), alongside exact FTS5 + Vectorize (\`@cf/baai/bge-m3\`) hybrid search.
5. **No public HTML wiki pages:** Memit intentionally stays AI-native; knowledge is accessed via MCP (\`POST ${origin}/mcp\`), HTTP JSON API (\`/api/v1/*\`), and email ingestion.

## 2. Read-Only Tryout (No Token Needed)

- **MCP (Streamable HTTP):** \`POST ${origin}/mcp\`
  - Call \`get_wiki_contract\` first to inspect live field specs and enums.
  - Call \`read_wiki_page\` for \`memit-how-to-use\` or \`memit-development-philosophy\`.
  - Call \`search_wiki\` / \`find_similar_pages\` before creating any page.
- **HTTP JSON equivalents:**
  - \`GET ${origin}/\` (JSON discovery with \`Accept: */*\`)
  - \`GET ${origin}/${apiVersion}/health\`
  - \`GET ${origin}/api/${apiVersion}/pages/memit-how-to-use\`
  - \`GET ${origin}/api/${apiVersion}/pages/memit-development-philosophy\`
  - \`GET ${origin}/download/skill.zip\`

## 3. Identity & Write Verification

- Supports local email+password users with personal MCP tokens (\`memit_mcp_*\`), static bearer tokens (\`AUTH_TOKENS_JSON\`), and OIDC (JWKS) with verified email binding.
- Unverified local accounts (\`email_verified=false\`) can log in and read, while MCP writes, password changes, and password resets require a verified email.
- Fine-grained authorization enforces 8 independent actions (\`read\`, \`write\`, \`modify\`, \`delete\`, \`create\`, \`lock\`, \`unlock\`, \`manage_permissions\`) combining page ID, identity, tags, and source IP/CIDR.

## 4. Self-Hosting on Cloudflare Free Tier

\`\`\`bash
git clone https://github.com/anonsaber/memit.git && cd memit
npx wrangler login
npx wrangler d1 create memit-wiki
npx wrangler r2 bucket create memit-wiki-blobs
npx wrangler vectorize create memit-vectors --dimensions 1024 --metric cosine
npx wrangler d1 migrations apply memit-wiki --remote
npx wrangler secret put LLM_API_KEY
npm ci && npx wrangler deploy
\`\`\`

- Ask the user first whether they are deploying their own instance (Click Deploy to Cloudflare -> open \`/admin\` to create the first admin without email verification and configure LLM) or connecting to an existing instance (confirm existing account/token or check \`GET /api/v1/auth/status\` / MCP \`check_registration_status\` for \`allow_self_registration\` first).

Optional secrets/vars (also configurable in \`/admin\`): \`PUBLIC_BASE_URL\`, \`BOOTSTRAP_ADMIN_EMAILS\`, \`ALLOW_SELF_REGISTRATION\`, \`PASSWORD_MIN_LENGTH\` (12-128, max 256), \`OIDC_ISSUER\`, \`OIDC_AUDIENCE\`, \`JMAP_SESSION_URL\`, \`JMAP_USERNAME\`, \`JMAP_PASSWORD\`, \`MEMIT_EMAIL_TOKEN_SECRET\`, \`EMAIL_ALLOWED_SENDERS\`.
`;
}

export function buildRobotsTxt(baseUrl: string): string {
  const origin = baseUrl.replace(/\/+$/, "");
  return (
    "User-agent: *\n" +
    "Allow: /\n" +
    "Allow: /llms.txt\n" +
    "Allow: /llms-full.txt\n" +
    "Allow: /sitemap.xml\n" +
    "Allow: /download/skill.zip\n" +
    "Allow: /og-image.webp\n" +
    "Disallow: /api/\n" +
    "Disallow: /mcp\n" +
    "\n" +
    `Sitemap: ${origin}/sitemap.xml\n` +
    "\n" +
    "# Content signals: search and ai-input are allowed; ai-train is not granted.\n" +
    "search: yes\n" +
    "ai-input: yes\n"
  );
}

export function buildSitemapXml(baseUrl: string): string {
  const origin = baseUrl.replace(/\/+$/, "");
  const urls = [`${origin}/`, `${origin}/llms.txt`, `${origin}/llms-full.txt`];
  const entries = urls.map((u) => `<url><loc>${u}</loc></url>`).join("");
  return (
    '<?xml version="1.0" encoding="UTF-8"?>' +
    '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' +
    `${entries}</urlset>`
  );
}
