# Implementation Plan

1. Establish a reproducible Python Workers development environment and verify official MCP SDK and validation dependencies against the target runtime and free-tier CPU limits.
2. Complete the versioned 46-field contract, including nested constraints and cross-reference validation. Expose the same contract during MCP tool discovery.
3. Implement decoupled identity and authorization, including public-read defaults, explicit restrictions, page/user/IP conditions and separate operations.
4. Implement version storage and a shared authorized submission pipeline with concurrency checks and automated LLM review. Connect external MCP and the internal API to it.
5. Add original email and attachment storage, pending processing, safe retries and evidence retention.
6. Implement stable fragment references, historical views, permission-aware search and graph access.
7. Add unattended agent maintenance and measure the end-to-end scenarios described in [ACCEPTANCE.md](ACCEPTANCE.md).

Current repository state: the Python contract provides initial structural validation. It is not yet connected to MCP, authentication, persistence or review. Each stage must satisfy applicable acceptance criteria through executed checks.
