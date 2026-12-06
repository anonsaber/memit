# Memit

[English](README.md) | **简体中文**

**面向 AI Agent 优先设计、让人类也能放心查阅的结构化循证知识库。**

AI 助手很擅长解决眼前的问题，却常常记不住上个月究竟是怎么修好的。**Memit** 把零散的对话、邮件、PDF 手册和排障记录，沉淀为可追溯、可检索、有保质期的结构化知识页面。

## Memit 有什么特色？

- **有据可查，拒绝幻觉**：每条结论必须对应可定位的真实来源（邮件、PDF 页码或实测记录）并标注保质期；占位敷衍与编造出处会被直接拒收。
- **服务端自动把关**：提交前先经过结构校验与服务端 LLM 内容审核，不通过不生成正式版本。
- **精确 + 语义双通道检索**：同时支持精确查找（CVE、版本号、命令行）与语义理解，写入前主动提示相似页面，避免重复建设。
- **“连横合纵”的知识网络**：以规范化标签、跨页引用与依赖追踪串联页面，并保留不可变版本历史。
- **三入口协同**：**MCP**（`POST /mcp`）、**邮件接入**（投递原始邮件/PDF 并永久保留原件）与 **HTTP API**（`/api/v1/*`）。
- **统一账号与细粒度权限**：本地邮箱注册登录 + OIDC（已验证邮箱自动绑定）、每用户独立个人 MCP Token，以及按页面/分类/标签/用户/IP 的权限规则（默认公开可读）。
- **轻量零运维**：运行在 Cloudflare 免费层（Workers、D1、R2、Vectorize），无需维护 Redis 或容器集群。

## 从这里开始：安装 Skill 与体验只读 MCP Wiki

最快上手方式是先安装 **Agent Skill**，再直接连接线上只读 MCP 查阅两篇公开文档（只读无需 Token）：

1. **安装 Agent Skill**：下载 `https://memit.motofans.workers.dev/download/skill.zip`（或让 AI 客户端读取 [skill/SKILL.md](skill/SKILL.md)），Claude、Cursor、Codex 等客户端即可开箱掌握检索、引用出处与提交规范。
2. **连接并阅读线上只读 Wiki（无需登录）**：
   - MCP 地址：`https://memit.motofans.workers.dev/mcp`（Streamable HTTP）
   - 让你的 AI 客户端调用 `read_wiki_page`（或 `search_wiki`）查阅以下两篇入门页面：
     - `memit-how-to-use` — 如何使用 Memit（MCP、HTTP API 与邮件入口指南）
     - `memit-development-philosophy` — Memit 开发理念与第一性原理（连横合纵架构说明）
   - 对应的公开 HTTP 读取接口：`GET /api/v1/pages/memit-how-to-use` 与 `GET /api/v1/pages/memit-development-philosophy`。

## 如何部署自己的 Memit

只需要一个免费的 Cloudflare 账号、Node.js、`uv` 与兼容 OpenAI API 的审核模型 Key：

```bash
git clone https://github.com/anonsaber/memit.git && cd memit
npx wrangler login
npx wrangler d1 create memit-wiki          # 将返回的 database_id 填入 wrangler.jsonc
npx wrangler r2 bucket create memit-wiki-blobs
npx wrangler vectorize create memit-vectors --dimensions 1024 --metric cosine
npx wrangler d1 migrations apply memit-wiki --remote
npx wrangler secret put LLM_API_KEY        # 在 wrangler.jsonc 中配置 LLM_BASE_URL 与 LLM_MODEL
uv run pywrangler sync && npx wrangler deploy
```

*（可选）* 配置 `BOOTSTRAP_ADMIN_EMAILS` 指定初始管理员邮箱、`OIDC_ISSUER` / `OIDC_AUDIENCE` 开启 OIDC 登录、`JMAP_SESSION_URL` / `JMAP_USERNAME` / `JMAP_PASSWORD` + `MEMIT_EMAIL_TOKEN_SECRET` 启用验证与重置密码邮件，或配置 `EMAIL_ALLOWED_SENDERS` 限制邮件发件人白名单。

## 写入与管理自己的实例

1. **账号、邮箱验证与个人 MCP Token**：注册（`POST /api/v1/auth/register`；未配置 `BOOTSTRAP_ADMIN_EMAILS` 时首位用户自动成为管理员）、点击收件箱中的验证链接完成邮箱验证（`GET /api/v1/auth/verify-email?token=...`，启用 JMAP 发信时）、登录（`POST /api/v1/auth/login`）并生成个人 MCP Token（`POST /api/v1/users/me/tokens`）。未验证邮箱前仅允许登录与读取，MCP 写入、修改密码与重置密码均需先完成邮箱验证；启用 OIDC 时已验证邮箱会自动绑定。
2. **通过 MCP 写入**：在 MCP 客户端配置 `Authorization: Bearer <你的 MCP Token>`，遵循“先查后写”（`search_wiki` / `find_similar_pages` -> `submit_wiki_page`）即可沉淀已验证知识。

## 相关文档

- [Agent Skill](skill/SKILL.md)
- [第一性原理](docs/mirror-cn/FIRST_PRINCIPLES.md)
- [基本需求](docs/mirror-cn/REQUIREMENTS.md)
- [结构化数据契约](docs/mirror-cn/STRUCTURED_DATA.md)
- [验收标准](docs/mirror-cn/ACCEPTANCE.md)
- [运行时限制说明](docs/mirror-cn/LIMITED.md)
