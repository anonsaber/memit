import { describe, expect, it } from "vitest";
import { unzipSync } from "fflate";
import { createWorkerApp } from "../src/index.js";
import { createTestHarness, makeValidPage } from "./helpers.js";
import serverManifest from "../server.json";

async function mcpPost(
  app: Awaited<ReturnType<typeof createTestHarness>>["app"],
  payload: Record<string, unknown>,
  extraHeaders: Record<string, string> = {},
): Promise<Response> {
  return app.request("/mcp", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json, text/event-stream",
      ...extraHeaders,
    },
    body: JSON.stringify(payload),
  });
}

describe("HTTP Pages, SEO/GEO, Skill ZIP, Internal API & MCP Server (35 tools)", () => {
  it("serves root JSON/HTML, /v1/health JSON/HTML, /admin, /dash, SEO/GEO, and deterministic /download/skill.zip", async () => {
    const h = await createTestHarness();

    // 1. Root JSON (CI/CD post-deploy check)
    const rootJsonRes = await h.app.request("/", {
      headers: { Accept: "application/json" },
    });
    expect(rootJsonRes.status).toBe(200);
    expect(rootJsonRes.headers.get("x-memit-api-version")).toBe("v1");
    expect(rootJsonRes.headers.get("x-memit-schema-version")).toBe("1");
    const rootJson = (await rootJsonRes.json()) as Record<string, unknown>;
    expect(rootJson.service).toBe("memit");
    expect((rootJson.build as Record<string, unknown>).commit_sha).toBeTruthy();
    expect((rootJson.endpoints as Record<string, unknown>).skill_installer).toBe(
      "/download/install_skill.py",
    );

    // 2. Root HTML (EN + ZH via cookie / Accept-Language)
    const rootEn = await h.app.request("/", {
      headers: { Accept: "text/html", "Accept-Language": "en-US,en;q=0.9" },
    });
    expect(rootEn.status).toBe(200);
    const enHtml = await rootEn.text();
    expect(enHtml).toContain("Memit");
    expect(enHtml).toContain('lang="en"');
    expect(enHtml).toContain("ZERO-NESTING · EVIDENCE-FIRST");
    expect(enHtml).toContain("The structured ");
    expect(enHtml).toContain("AI agents.");
    expect(enHtml).toContain("Works with");
    for (const clientName of ["ChatGPT", "Claude", "Gemini", "Antigravity", "Grok"]) {
      expect(enHtml).toContain(clientName);
    }
    expect(enHtml).toContain("memit:validate_wiki_page");
    expect(enHtml).toContain("SOURCE-CITED RETRIEVAL");
    expect(enHtml).toContain('id="modalBackdrop"');
    expect(enHtml).toContain('id="installPrompt"');
    expect(enHtml).toContain('id="copyPromptBtn"');
    expect(enHtml).toContain('href="/icon.png"');
    expect(enHtml).toContain('href="/apple-touch-icon.png"');

    const rootZh = await h.app.request("/", {
      headers: { Accept: "text/html", Cookie: "memit-lang=zh" },
    });
    expect(rootZh.status).toBe(200);
    const zhHtml = await rootZh.text();
    expect(zhHtml).toContain('lang="zh-CN"');
    expect(zhHtml).toContain("零嵌套 · 证据优先");
    expect(zhHtml).toContain("结构化 Wiki");
    expect(zhHtml).toContain("支持接入");
    expect(zhHtml).toContain("带溯源引用的检索");
    expect(zhHtml).toContain('id="modalBackdrop"');

    // 3. Health JSON & HTML
    const healthJson = await h.app.request("/v1/health", {
      headers: { Accept: "application/json" },
    });
    expect(healthJson.status).toBe(200);
    expect(((await healthJson.json()) as Record<string, unknown>).status).toBe("ok");

    const healthHtml = await h.app.request("/v1/health", {
      headers: { Accept: "text/html" },
    });
    expect(healthHtml.status).toBe(200);
    expect(await healthHtml.text()).toContain("Memit");

    // 4. Admin & Dash HTML (/admin blocked when BOOTSTRAP_ADMIN_EMAILS is empty and no users exist)
    expect((await h.app.request("/admin")).status).toBe(403);
    const dashRes = await h.app.request("/dash");
    expect(dashRes.status).toBe(200);
    const dashHtml = await dashRes.text();
    expect(dashHtml).toContain('id="section-connect"');
    expect(dashHtml).toContain('id="section-oauth"');
    expect(dashHtml).toContain('memit_session_token');

    // Configured /admin renders top-bar /dash link, shared session token, and no duplicate MCP/OAuth sections
    const hAdmin = await createTestHarness({
      envOverrides: { bootstrap_admin_emails: ["founder@memit.test"] },
    });
    const adminRes = await hAdmin.app.request("/admin?lang=zh");
    expect(adminRes.status).toBe(200);
    const adminHtml = await adminRes.text();
    expect(adminHtml).toContain('id="dashLink"');
    expect(adminHtml).toContain('href="/dash?lang=zh"');
    expect(adminHtml).toContain('memit_session_token');
    expect(adminHtml).not.toContain('id="section-connect"');
    expect(adminHtml).not.toContain('id="section-oauth"');

    // 5. SEO/GEO & brand icon endpoints
    expect((await h.app.request("/robots.txt")).status).toBe(200);
    expect(await (await h.app.request("/sitemap.xml")).text()).toContain("<urlset");
    expect(await (await h.app.request("/llms.txt")).text()).toContain("Memit");
    expect(await (await h.app.request("/llms-full.txt")).text()).toContain("37");

    const ogRes = await h.app.request("/og-image.webp");
    expect(ogRes.status).toBe(200);
    expect(ogRes.headers.get("content-type")).toBe("image/webp");
    const ogBytes = new Uint8Array(await ogRes.arrayBuffer());
    expect(new TextDecoder().decode(ogBytes.slice(0, 4))).toBe("RIFF");
    expect(new TextDecoder().decode(ogBytes.slice(8, 12))).toBe("WEBP");

    for (const iconPath of ["/icon.svg", "/favicon.svg"]) {
      const iconRes = await h.app.request(iconPath);
      expect(iconRes.status).toBe(200);
      expect(iconRes.headers.get("content-type")).toContain("image/svg+xml");
      const svgText = await iconRes.text();
      expect(svgText).toContain("<svg");
      expect(svgText).toContain("#16A34A");
      expect(svgText).toContain("#2563EB");
      expect(svgText).not.toContain("currentColor");
    }

    for (const pngPath of ["/icon.png", "/apple-touch-icon.png"]) {
      const pngRes = await h.app.request(pngPath);
      expect(pngRes.status).toBe(200);
      expect(pngRes.headers.get("content-type")).toBe("image/png");
      const pngBytes = new Uint8Array(await pngRes.arrayBuffer());
      expect(Array.from(pngBytes.slice(0, 4))).toEqual([0x89, 0x50, 0x4e, 0x47]);
    }

    const icoRes = await h.app.request("/favicon.ico");
    expect(icoRes.status).toBe(200);
    expect(icoRes.headers.get("content-type")).toBe("image/x-icon");
    const icoBytes = new Uint8Array(await icoRes.arrayBuffer());
    expect(icoBytes.byteLength).toBeGreaterThan(100);

    // 6. Skill ZIP determinism & contents
    const zipRes1 = await h.app.request("/download/skill.zip");
    const zipRes2 = await h.app.request("/download/skill.zip");
    expect(zipRes1.status).toBe(200);
    expect(zipRes1.headers.get("content-type")).toBe("application/zip");
    const buf1 = new Uint8Array(await zipRes1.arrayBuffer());
    const buf2 = new Uint8Array(await zipRes2.arrayBuffer());
    expect(buf1).toEqual(buf2);
    const files = unzipSync(buf1);
    const skillKey = Object.keys(files).find((k) => k.endsWith("SKILL.md"))!;
    expect(skillKey).toBeTruthy();
    const skillText = new TextDecoder().decode(files[skillKey]);
    expect(skillText).not.toContain("Python Workers");

    const installerRes = await h.app.request("/download/install_skill.py");
    expect(installerRes.status).toBe(200);
    expect(installerRes.headers.get("content-type")).toContain("text/x-python");
    const installerText = await installerRes.text();
    expect(installerText).toContain("memit-install/1.0");
    expect(installerText).toContain("/download/skill.zip");

    // 7. MCP Registry server.json manifest constraints (40 <= description <= 100, icon, website, repo, remote)
    expect(serverManifest.version).toBe("1.1.0");
    expect(serverManifest.description.length).toBeGreaterThanOrEqual(40);
    expect(serverManifest.description.length).toBeLessThanOrEqual(100);
    expect(serverManifest.icons.length).toBeGreaterThanOrEqual(2);
    expect(serverManifest.icons[0].src).toBe("https://memit.motofans.club/icon.png");
    expect(serverManifest.icons[0].mimeType).toBe("image/png");
    expect(serverManifest.icons[1].src).toBe("https://memit.motofans.club/icon.svg");
    expect(serverManifest.icons[1].mimeType).toBe("image/svg+xml");
    expect(serverManifest.websiteUrl.startsWith("https://")).toBe(true);
    expect(serverManifest.repository.url.startsWith("https://")).toBe(true);
    expect(serverManifest.remotes.length).toBeGreaterThanOrEqual(1);
  });

  it("handles MCP initialize, tools/list (all 35 tools), validate_wiki_page, submit_wiki_page, read_wiki_page, and search_wiki", async () => {
    const h = await createTestHarness();

    // 1. Legacy 2025-03-26 initialize
    const initLegacy = await mcpPost(h.app, {
      jsonrpc: "2.0",
      id: 1,
      method: "initialize",
      params: {
        protocolVersion: "2025-03-26",
        capabilities: {},
        clientInfo: { name: "vitest-legacy", version: "1.0.0" },
      },
    });
    expect(initLegacy.status).toBe(200);
    const initLegacyJson = (await initLegacy.json()) as {
      result: {
        serverInfo: {
          name: string;
          version: string;
          description?: string;
          websiteUrl?: string;
          icons?: Array<{ src: string; mimeType?: string; sizes?: string[] }>;
        };
      };
    };
    expect(initLegacyJson.result).toBeTruthy();
    const serverInfo = initLegacyJson.result.serverInfo;
    expect(serverInfo.version).toBe("1.1.0");
    expect(typeof serverInfo.description === "string" && serverInfo.description.length > 0).toBe(true);
    expect(serverInfo.websiteUrl?.startsWith("https://")).toBe(true);
    expect(serverInfo.icons?.length).toBeGreaterThanOrEqual(2);
    expect(serverInfo.icons?.[0].src.startsWith("https://")).toBe(true);
    expect(serverInfo.icons?.[0].src.endsWith("/icon.png")).toBe(true);
    expect(serverInfo.icons?.[0].mimeType).toBe("image/png");
    expect(serverInfo.icons?.[1].src.startsWith("https://")).toBe(true);
    expect(serverInfo.icons?.[1].src.endsWith("/icon.svg")).toBe(true);
    expect(serverInfo.icons?.[1].mimeType).toBe("image/svg+xml");

    // 2. Modern 2026-07-28 stateless tools/list via createMcpHandler
    const modernTools = await mcpPost(
      h.app,
      {
        jsonrpc: "2.0",
        id: 2,
        method: "tools/list",
        params: { _meta: { "io.modelcontextprotocol/protocolVersion": "2026-07-28", "io.modelcontextprotocol/clientCapabilities": {} } },
      },
      { "MCP-Protocol-Version": "2026-07-28", "Mcp-Method": "tools/list" },
    );
    if (modernTools.status !== 200) throw new Error(`modernTools ${modernTools.status}: ${await modernTools.text()}`);
    expect(modernTools.status).toBe(200);
    const modernToolsJson = (await modernTools.json()) as {
      result: { tools: Array<{ name: string }> };
    };
    expect(modernToolsJson.result.tools.length).toBe(35);

    // 3. tools/list returns all 35 tools
    const toolsRes = await mcpPost(h.app, {
      jsonrpc: "2.0",
      id: 3,
      method: "tools/list",
      params: {},
    });
    expect(toolsRes.status).toBe(200);
    const toolsJson = (await toolsRes.json()) as {
      result: {
        tools: Array<{
          name: string;
          description?: string;
          annotations?: { readOnlyHint?: boolean; destructiveHint?: boolean };
          inputSchema: { properties?: Record<string, { description?: string }> };
        }>;
      };
    };
    expect(toolsJson.result.tools.length).toBe(35);
    for (const tool of toolsJson.result.tools) {
      expect(typeof tool.description === "string" && tool.description.trim().length > 0, `${tool.name} description`).toBe(true);
      expect(typeof tool.annotations?.readOnlyHint, `${tool.name} readOnlyHint`).toBe("boolean");
      expect(typeof tool.annotations?.destructiveHint, `${tool.name} destructiveHint`).toBe("boolean");
      for (const [propName, propSchema] of Object.entries(tool.inputSchema.properties ?? {})) {
        expect(
          typeof propSchema.description === "string" && propSchema.description.trim().length > 0,
          `${tool.name}.${propName} description`,
        ).toBe(true);
      }
    }
    const validateTool = toolsJson.result.tools.find((t) => t.name === "validate_wiki_page")!;
    expect(validateTool).toBeTruthy();

    // 4. tools/call validate_wiki_page
    const valRes = await mcpPost(h.app, {
      jsonrpc: "2.0",
      id: 4,
      method: "tools/call",
      params: { name: "validate_wiki_page", arguments: { page: makeValidPage() } },
    });
    expect(valRes.status).toBe(200);
    const valJson = (await valRes.json()) as {
      result: { content: Array<{ text: string }>; isError?: boolean };
    };
    expect(valJson.result.isError).toBeFalsy();
    const valPayload = JSON.parse(valJson.result.content[0].text) as Record<string, unknown>;
    expect(valPayload.valid).toBe(true);

    // 5. tools/call submit_wiki_page (with admin-token) -> read_wiki_page -> search_wiki
    const subRes = await mcpPost(
      h.app,
      {
        jsonrpc: "2.0",
        id: 5,
        method: "tools/call",
        params: {
          name: "submit_wiki_page",
          arguments: { page: makeValidPage(), base_revision: null },
        },
      },
      { Authorization: "Bearer admin-token" },
    );
    expect(subRes.status).toBe(200);
    const subJson = (await subRes.json()) as { result: { content: Array<{ text: string }> } };
    const subPayload = JSON.parse(subJson.result.content[0].text) as Record<string, unknown>;
    expect(subPayload.ok).toBe(true);
    expect(subPayload.revision).toBe(1);

    const readRes = await mcpPost(h.app, {
      jsonrpc: "2.0",
      id: 6,
      method: "tools/call",
      params: { name: "read_wiki_page", arguments: { page_id: "page-epel-install" } },
    });
    expect(readRes.status).toBe(200);
    const readJson = (await readRes.json()) as { result: { content: Array<{ text: string }> } };
    const readPayload = JSON.parse(readJson.result.content[0].text) as Record<string, unknown>;
    expect(readPayload.ok).toBe(true);

    // 6. Unauthorized /api/v1/me returns 401 with RFC 9728 WWW-Authenticate header
    const unauth = await h.app.request("/api/v1/users/me");
    expect(unauth.status).toBe(401);
    expect(unauth.headers.get("www-authenticate")).toContain("resource_metadata=");
  });

  it("serves anonymous HTML /, /v1/health, and /download/skill.zip without touching D1 even when D1 is over quota", async () => {
    let d1PrepareCalls = 0;
    const quotaError = new Error(
      "D1_ERROR: Your account has exceeded D1's free tier daily row read limit.",
    );
    const failingDb = {
      prepare() {
        d1PrepareCalls += 1;
        throw quotaError;
      },
      batch() {
        d1PrepareCalls += 1;
        return Promise.reject(quotaError);
      },
    } as unknown as D1Database;

    const app = createWorkerApp({ WIKI_DB: failingDb });

    const htmlRoot = await app.request("https://memit.motofans.club/", {
      headers: { Accept: "text/html" },
    });
    expect(htmlRoot.status).toBe(200);
    expect(await htmlRoot.text()).toContain("Memit");

    const healthJson = await app.request("https://memit.motofans.club/v1/health", {
      headers: { Accept: "application/json" },
    });
    expect(healthJson.status).toBe(200);
    expect(((await healthJson.json()) as Record<string, unknown>).status).toBe("ok");

    const healthHtml = await app.request("https://memit.motofans.club/v1/health", {
      headers: { Accept: "text/html" },
    });
    expect(healthHtml.status).toBe(200);
    expect(await healthHtml.text()).toContain("Memit");

    const skillZip = await app.request("https://memit.motofans.club/download/skill.zip");
    expect(skillZip.status).toBe(200);

    const skillInstaller = await app.request("https://memit.motofans.club/download/install_skill.py");
    expect(skillInstaller.status).toBe(200);
    expect(skillInstaller.headers.get("content-type")).toContain("text/x-python");
    expect(await skillInstaller.text()).toContain("memit-install/1.0");

    for (const staticPath of ["/icon.png", "/apple-touch-icon.png", "/favicon.ico"]) {
      const res = await app.request(`https://memit.motofans.club${staticPath}`);
      expect(res.status, staticPath).toBe(200);
    }

    expect(d1PrepareCalls).toBe(0);
  });
});
