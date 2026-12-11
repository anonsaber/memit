/**
 * Build and deployment metadata exposed on GET / for deployment verification.
 *
 * # [PLANS]: 1. Establish a reproducible TypeScript Workers development environment and verify official MCP SDK and validation dependencies against the target runtime and free-tier CPU limits.
 */

export interface BuildInfo {
  readonly service: string;
  readonly commit_sha: string;
  readonly commit_short: string;
  readonly commit_subject: string;
  readonly commit_time: string;
  readonly git_ref: string;
  readonly deployed_at: string;
}

export const BRAND_NAME = "Memit";

export const BUILD_INFO: BuildInfo = {
  service: "memit",
  commit_sha: "local-dev",
  commit_short: "local-dev",
  commit_subject: "unreleased local working tree",
  commit_time: "",
  git_ref: "local",
  deployed_at: "",
};
