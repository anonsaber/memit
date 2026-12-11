#!/usr/bin/env node
/**
 * Brand capitalization guard: ensures user-facing UI pages use BRAND_NAME ("Memit")
 * rather than inconsistent casing like "MEMIT" or "memIT" in visible prose.
 */

import fs from "node:fs";
import path from "node:path";

const ROOT = process.cwd();
const BUILD_INFO_PATH = path.join(ROOT, "src/wiki/build-info.ts");
const UI_FILES = [
  "src/wiki/page-style.ts",
  "src/wiki/landing-page.ts",
  "src/wiki/health-page.ts",
  "src/wiki/admin-page.ts",
  "src/wiki/dash-page.ts",
  "src/wiki/auth-pages.ts",
  "src/wiki/oauth-pages.ts",
  "src/wiki/seo-geo.ts",
];

const errors = [];

const buildInfoText = fs.readFileSync(BUILD_INFO_PATH, "utf8");
if (!buildInfoText.includes('export const BRAND_NAME = "Memit"')) {
  errors.push('src/wiki/build-info.ts must export BRAND_NAME = "Memit".');
}

const BAD_BRAND_RE = /\b(MEMIT|MeMit|memIT|mEmit)\b/g;

for (const rel of UI_FILES) {
  const full = path.join(ROOT, rel);
  if (!fs.existsSync(full)) {
    errors.push(`Missing UI file: ${rel}`);
    continue;
  }
  const lines = fs.readFileSync(full, "utf8").split("\n");
  lines.forEach((line, idx) => {
    // Allow CSS/HTML identifiers, URLs, cookie names, and env var references.
    if (line.includes("MEMIT_") || line.includes("memit-") || line.includes("memit_")) {
      return;
    }
    const matches = line.match(BAD_BRAND_RE);
    if (matches) {
      errors.push(`${rel}:${idx + 1}: unexpected brand casing ${matches.join(", ")}`);
    }
  });
}

if (errors.length > 0) {
  console.error("[check:brand] FAILED:\n" + errors.map((e) => `  - ${e}`).join("\n"));
  process.exit(1);
}

console.log(`[check:brand] PASS: verified BRAND_NAME="Memit" across ${UI_FILES.length} UI modules.`);
