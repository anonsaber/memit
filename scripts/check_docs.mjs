#!/usr/bin/env node
/**
 * Documentation hygiene guard: entry-file size budget, no file:line anchors,
 * no broken relative links, no CJK outside whitelisted contexts, no
 * Playwright reintroduction, and required symlinks. Honest gates: reports
 * NOT_AVAILABLE for prerequisites that do not exist instead of passing
 * silently.
 */

import fs from "node:fs";
import path from "node:path";

const ROOT = process.cwd();
const errors = [];
const notes = [];

// 1. Entry instruction file size budget: docs/AGENTS.md <= 4096 bytes.
const ENTRY_FILE = "docs/AGENTS.md";
const entryBytes = fs.statSync(path.join(ROOT, ENTRY_FILE), "utf8").size;
if (entryBytes > 4096) {
  errors.push(`${ENTRY_FILE} is ${entryBytes} bytes, exceeding the 4096-byte budget.`);
}

// 2. AGENTS.md and CLAUDE.md must be symlinks to docs/AGENTS.md.
for (const link of ["AGENTS.md", "CLAUDE.md"]) {
  const full = path.join(ROOT, link);
  const target = fs.readlinkSync(full);
  if (target !== "docs/AGENTS.md") {
    errors.push(`${link} must symlink to docs/AGENTS.md (found: ${target}).`);
  }
}

// 3. No `file:line` anchors in English docs, skill docs, README, CONTRIBUTING.
const ANCHOR_RE = /\.(?:md|ts|mjs|py|sql|json|jsonc):[0-9]+\b/;
const DOC_FILES = [
  ...listFiles("docs"),
  ...listFiles("skill"),
  "README.md",
  "README.zh-CN.md",
  "CONTRIBUTING.md",
];
for (const rel of DOC_FILES) {
  const text = fs.readFileSync(path.join(ROOT, rel), "utf8");
  const lines = text.split("\n");
  lines.forEach((line, idx) => {
    const m = line.match(ANCHOR_RE);
    if (m) {
      errors.push(`${rel}:${idx + 1}: file:line anchor "${m[0]}" forbidden; cite path::symbol instead.`);
    }
  });
}

// 4. No broken relative Markdown links (repo-internal only).
const LINK_RE = /\]\(([^)#\s]+)(?:#[^)]*)?\)/g;
for (const rel of DOC_FILES) {
  if (!rel.endsWith(".md")) continue;
  const text = fs.readFileSync(path.join(ROOT, rel), "utf8");
  const baseDir = path.dirname(path.join(ROOT, rel));
  for (const m of text.matchAll(LINK_RE)) {
    const href = m[1];
    if (/^(https?:|mailto:|\/)/.test(href)) continue;
    const resolved = path.resolve(baseDir, href);
    if (!fs.existsSync(resolved)) {
      errors.push(`${rel}: broken relative link ${href}`);
    }
  }
}

// 5. CJK whitelist: docs and skill/*.md may contain CJK only in
// whitelisted spots (product terms like the weaving names, tag examples,
// Chinese input forms, and the language switcher label).
const CJK_RE = /[\u4e00-\u9fff]/;
const CJK_ALLOW = new RegExp(
  ["连横合纵", "连横", "合纵", "财务报销", "入职流程", "暂无", "待定", "未找到", "简体中文"]
    .map((s) => s.replace(/[\s\S]/g, (ch) => "\\u" + ch.codePointAt(0).toString(16).padStart(4, "0")))
    .join("|")
);
for (const rel of DOC_FILES) {
  if (rel.startsWith("README.zh-CN")) continue;
  const text = fs.readFileSync(path.join(ROOT, rel), "utf8");
  const lines = text.split("\n");
  lines.forEach((line, idx) => {
    if (!CJK_RE.test(line)) return;
    // Strip whitelisted terms, then re-check for leftovers.
    const rest = line.replace(new RegExp(CJK_ALLOW.source, "g"), "");
    if (CJK_RE.test(rest)) {
      errors.push(`${rel}:${idx + 1}: unexpected CJK outside whitelist in English documentation.`);
    }
  });
}

// 6. Playwright ban: no direct dependency or config reintroduction.
const pkg = JSON.parse(fs.readFileSync(path.join(ROOT, "package.json"), "utf8"));
const deps = { ...pkg.dependencies, ...pkg.devDependencies };
for (const name of Object.keys(deps)) {
  if (/playwright/i.test(name)) {
    errors.push(`package.json declares Playwright dependency "${name}" (retired; BrowserOS Neo is mandatory).`);
  }
}
for (const cfg of ["playwright.config.ts", "playwright.config.js", "playwright.config.mjs"]) {
  if (fs.existsSync(path.join(ROOT, cfg))) {
    errors.push(`${cfg} exists: Playwright frontend acceptance is retired.`);
  }
}
// vitest browser mode must not select the playwright provider.
const vitestCfg = ["vitest.config.ts", "vitest.config.mts", "vitest.config.js"]
  .map((c) => path.join(ROOT, c))
  .find((p) => fs.existsSync(p));
if (vitestCfg) {
  const text = fs.readFileSync(vitestCfg, "utf8");
  if (/playwright/i.test(text)) {
    errors.push(`${path.basename(vitestCfg)} references Playwright (retired).`);
  }
} else {
  notes.push("vitest config not found: Playwright provider check NOT_AVAILABLE.");
}

// 7. mirror-cn must not be recreated (English single source of truth).
if (fs.existsSync(path.join(ROOT, "docs/mirror-cn"))) {
  errors.push("docs/mirror-cn/ exists: the Chinese mirror tree was removed; do not recreate it.");
}

// 8. Python helpers under skill/scripts/: standard library only, no 3.7+ syntax.
for (const rel of listFiles("skill/scripts")) {
  if (!rel.endsWith(".py")) continue;
  const text = fs.readFileSync(path.join(ROOT, rel), "utf8");
  if (/\bfrom __future__ import annotations\b/.test(text)) {
    errors.push(`${rel}: "from __future__ import annotations" requires Python 3.7+.`);
  }
  if (/\bimport (?!io|json|sys|urllib|typing|re|os|zipfile\b)[a-z0-9_]+/.test(text.replace(/^import (io|json|sys|urllib(?:\.\w+)?|typing|re|os|zipfile)$/gm, ""))) {
    // heuristic: flag imports outside the known stdlib set used by skill scripts
    const imported = [...text.matchAll(/^\s*import ([a-z0-9_.]+)/gm)].map((m) => m[1]);
    const allowed = new Set(["io", "json", "sys", "urllib.error", "urllib.request", "typing", "re", "os", "zipfile"]);
    for (const mod of imported) {
      if (!allowed.has(mod)) {
        errors.push(`${rel}: import "${mod}" outside the standard-library allowlist.`);
      }
    }
  }
}

if (errors.length > 0) {
  console.error("[check:docs] FAILED:\n" + errors.map((e) => `  - ${e}`).join("\n"));
  process.exit(1);
}
console.log(`[check:docs] PASS: ${DOC_FILES.length} doc files clean (${notes.length} NOT_AVAILABLE notes).`);
for (const n of notes) console.log(`  - ${n}`);

function listFiles(dirRel) {
  const dir = path.join(ROOT, dirRel);
  if (!fs.existsSync(dir)) return [];
  const out = [];
  const walk = (d) => {
    for (const entry of fs.readdirSync(d, { withFileTypes: true })) {
      const full = path.join(d, entry.name);
      const rel = path.relative(ROOT, full);
      if (entry.isDirectory()) walk(full);
      else out.push(rel);
    }
  };
  walk(dir);
  return out;
}
