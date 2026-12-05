# Memit

[English](README.md) | **简体中文**

**面向 AI Agent 优先设计、让人类也能放心查阅的结构化循证知识库。**

AI 助手很擅长解决眼前的问题，却常常记不住上个月究竟是怎么修好的——经验最终散落在聊天记录、零碎的 Markdown 文件或似是而非的总结里。**Memit** 为你的 AI Agent 提供了一座共享的、自带核验机制的知识库，把零散的对话、邮件、PDF 手册和排障记录，沉淀为可追溯、可检索、有保质期的可靠知识。

## Memit 有什么特色？

- **有据可查，拒绝幻觉**：Memit 拒收含糊的占位描述与编造出处。每条结论都必须对应可定位的真实来源（例如原始邮件、PDF 具体页码或实测记录），每篇页面也会标注预计保质期，让读者清楚信息的时效性。
- **服务端自动把关**：任何内容在成为正式版本前，都会先经过服务端的结构校验与 AI 内容审核。证据不足或字段缺失的提交会被退回，并明确告知需要补充哪些材料。
- **精确 + 语义双通道检索**：无论是精确查找版本号、CVE 编号、命令行，还是用自然语言描述故障现象，Memit 都能快速命中；在新建记录前还会主动提示相似已有页面，减少重复建设。
- **“连横合纵”的知识网络**：知识不是孤立的文档堆。通过统一标签、跨页引用与影响范围分析，把分散记录编织成可追踪的知识图谱——当某个上游来源或步骤变化时，可以立刻看清哪些页面会受影响。
- **多入口协同：MCP、邮件与 HTTP API**：
  - **MCP**：直接接入 Claude、Cursor、Codex 等 AI 客户端，让 Agent 在日常协作中随时检索、核对并沉淀知识。
  - **邮件接入**：把原始邮件、报告或 PDF 附件转发到指定邮箱，由获授权的 Agent 整理归档，同时完整保留原件。
  - **HTTP API**：方便脚本、自动化流程与外部系统集成调用。
- **统一账号与细粒度权限**：支持本地邮箱注册登录与 OpenID Connect（OIDC）单点登录，同一已验证邮箱自动匹配绑定；每位用户都能自助生成自己的个人 MCP Token 供 AI 客户端使用，管理员也可按页面、分类、标签、用户或来源 IP 精细控制访问权限。
- **轻量零运维**：专为 Cloudflare 免费层设计，个人与小团队无需维护服务器、独立数据库或 Redis 集群即可稳定自托管。

## 如何部署自己的 Memit

你只需要一个免费的 Cloudflare 账号、Node.js（用于运行 `wrangler`）、`uv`，以及一个兼容 OpenAI API 的大模型 Key（用于服务端内容审核）。

1. **获取代码并登录 Cloudflare**：
   ```bash
   git clone https://github.com/anonsaber/memit.git
   cd memit
   npx wrangler login
   ```
2. **创建 Cloudflare 资源**（D1 数据库、R2 存储桶与 Vectorize 向量索引）：
   ```bash
   npx wrangler d1 create memit-wiki
   # 将返回的 database_id 填入 wrangler.jsonc
   npx wrangler r2 bucket create memit-wiki-blobs
   npx wrangler vectorize create memit-vectors --dimensions 1024 --metric cosine
   npx wrangler d1 migrations apply memit-wiki --remote
   ```
3. **配置审核模型并部署**：
   - 在 `wrangler.jsonc` 中填写 `LLM_BASE_URL` 和 `LLM_MODEL`，并通过加密 Secret 保存 API Key：
     ```bash
     npx wrangler secret put LLM_API_KEY
     ```
   - 部署到 Cloudflare Workers：
     ```bash
     uv run pywrangler sync
     npx wrangler deploy
     ```
   - *（可选）* 如需在本地邮箱登录之外开启 OpenID Connect（OIDC）单点登录，在 Worker 环境变量中配置 `OIDC_ISSUER` 与 `OIDC_AUDIENCE` 即可。

## 如何使用 Memit

1. **注册账号并生成个人 MCP Token**：
   - 调用 `POST /api/v1/auth/register` 提交 `email`、`password` 和 `display_name` 完成注册（首位注册用户会自动成为管理员）。
   - 调用 `POST /api/v1/auth/login` 登录获取会话 Token，再调用 `POST /api/v1/users/me/tokens` 生成个人专属 MCP Token。
   - *（如果启用了 OIDC）* 直接使用 OIDC Access Token 即可——Memit 会按已验证邮箱自动绑定本地同邮箱账号，首次登录的未知已验证邮箱会自动创建为普通用户。
2. **接入你的 AI 客户端**（Claude、Cursor、Codex 等）：
   - 在 MCP 客户端中配置服务地址 `https://<你的 Worker 域名>/mcp`（Streamable HTTP），并在请求头中携带 `Authorization: Bearer <你的 MCP Token>`。
   - 从 `https://<你的 Worker 域名>/download/skill.zip` 下载内置 Agent Skill（或直接参考 [skill/SKILL.md](skill/SKILL.md)），让 AI 客户端立刻掌握检索、引用出处与提交规范。
3. **日常使用方式**：
   - **先查后写**：让 AI 在记录新知识前先检索已有页面与相似内容，避免重复。
   - **沉淀已验证经验**：每次排障或总结完成后，让 AI 提交到 Memit，服务端会自动核验引用来源与完整性。
   - **邮件与 PDF 归档**：把原始资料或 PDF 附件发往配置的 Memit 邮箱，由获授权的 AI Agent 整理成结构化页面并保留原件可取回。

## 项目文档

- [第一性原理](docs/mirror-cn/FIRST_PRINCIPLES.md)
- [基本需求](docs/mirror-cn/REQUIREMENTS.md)
- [结构化数据契约](docs/mirror-cn/STRUCTURED_DATA.md)
- [验收标准](docs/mirror-cn/ACCEPTANCE.md)
- [实施计划](docs/mirror-cn/PLANS.md)
- [已废弃方案](docs/mirror-cn/DEPRECATED.md)
