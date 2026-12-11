/**
 * Build the distributable skill.zip in memory from the embedded skill package.
 *
 * Uses fflate with fixed 1980-01-01 timestamps and sorted entries so the
 * generated archive is deterministic and carries live contract metadata.
 */

import { strToU8, zipSync, type Zippable } from "fflate";
import { BUILD_INFO } from "./build-info.js";
import { API_VERSION, FIELD_COUNT, SCHEMA_VERSION } from "./contract.js";
import { SKILL_FILES } from "./skill-package.js";

export const MANIFEST_NAME = "memit/skill.json";
const ZIP_EPOCH = new Date(Date.UTC(1980, 0, 1, 0, 0, 0));

export function skillManifest(): Record<string, unknown> {
  return {
    api_version: API_VERSION,
    built_at: BUILD_INFO.commit_time || BUILD_INFO.deployed_at || "",
    field_count: FIELD_COUNT,
    name: "memit",
    schema_version: SCHEMA_VERSION,
    source: "https://github.com/anonsaber/memit",
    version: BUILD_INFO.commit_sha || "local-dev",
  };
}

let cachedZipBytes: Uint8Array | null = null;

export function buildSkillZipBytes(): Uint8Array {
  if (cachedZipBytes) return cachedZipBytes;
  const manifestObj = skillManifest();
  const sortedManifest: Record<string, unknown> = {};
  for (const key of Object.keys(manifestObj).sort()) {
    sortedManifest[key] = manifestObj[key];
  }
  const manifestText = `${JSON.stringify(sortedManifest, null, 2)}\n`;

  const entries: Zippable = {};
  for (const name of Object.keys(SKILL_FILES).sort()) {
    entries[name] = [strToU8(SKILL_FILES[name]!), { mtime: ZIP_EPOCH, level: 6 }];
  }
  entries[MANIFEST_NAME] = [strToU8(manifestText), { mtime: ZIP_EPOCH, level: 6 }];

  cachedZipBytes = zipSync(entries);
  return cachedZipBytes;
}
