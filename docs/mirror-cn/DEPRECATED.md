# 已弃用方案

本文件记录已退役或被否决的设计与工具方案，禁止在后续开发中重新引入。

## 1. Playwright 前端验收

- **状态**：已退役。
- **替代方案**：前端浏览器验收必须使用 BrowserOS Neo（见 [AGENTS.md](AGENTS.md)）。
- **说明**：独立的 API、后端、协议、HTTP 与 WASM 检查继续保留。

## 2. 多层嵌套块结构（Schema）

- **状态**：已弃用，并受 `FIRST_PRINCIPLES.md` 第一条红线禁止。
- **替代方案**：采用单层扁平 `FIELD_REGISTRY`（`schema_version = 1`）与扁平顶层块数组（`text_blocks`、`code_blocks`、`asset_blocks`、`inclusion_blocks`）。

## 3. 通过 R2 发布 `skill.zip`

- **状态**：已退役。
- **替代方案**：Worker 直接从内嵌模块 `src/wiki/skill_package.py` 在内存中打包 `skill/`，并通过 `GET /download/skill.zip` 提供下载。
