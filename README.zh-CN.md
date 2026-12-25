# Memit

[English](README.md) | **简体中文**

**面向 AI Agent 优先设计、让人类也能放心查阅的结构化循证知识库。**

AI 助手很擅长解决眼前的问题，却常常记不住上个月究竟是怎么修好的。**Memit** 把零散的对话、邮件、PDF 手册和排障记录，沉淀为可追溯、可检索、有保质期的结构化知识页面。

## Memit 有什么特色？

差别不在接口。主流工具大多已支持 MCP 接入，Memit 真正切入的是两类现有方案之间的空白地带：

- **人类向 AI 笔记 / Second Brain**（Notion、Obsidian、Mem.ai 等）：强在人类阅读与排版，弱在自由文本没有硬约束——AI 写进去容易产生重复页、丢失上下文，也难以稳定更新。
- **Agent Memory / RAG 记忆层**（Mem0、Zep、Letta 等）：强在自动抽记忆给 Agent 用，但往往是向量或图谱黑盒——人类很难像翻 Wiki 一样审阅“这条结论是哪封邮件第几页来的、何时过期、谁在什么前提下改过”。

Memit 把约束直接卡在**写入之前**，让 Agent 的记忆沉淀为人类也可审计的正式 Wiki 版本：

- **先过关，再成页**：每次提交必须满足一个无嵌套、全字段必填的扁平契约（当前 37 个字段；实际数量以 `get_wiki_contract` 实时返回为准）——包括标题、摘要、为什么留、解决了什么问题、标签、关键词、严格分离的原文/观察/推断块以及真实引用来源——由工具硬性校验，而不是在提示词里商量。成页之前还要经过结构校验与服务端 LLM 审核，专门拦截 AI 写文档最容易出现的**编造出处、把推断当事实、用占位符敷衍**；撞上相似页面会先发出警告，避免重复建设。
- **合进已有页面，不另起一页**：新内容会合并进它本该属于的已有页面，而不是再建一个差不多的新页面。一个主题只有一页，不是一堆重叠的笔记。
- **证据带保质期**：每条结论都要对应可定位的真实来源，每页都标保质期，过期了看得出来，不会悄悄放着变质。
- **精确查和语义查一起用**：CVE、版本号、命令行能精确命中，意思相近的也能找回来。
- **“连横合纵”的知识网络**：以规范化标签、跨页引用与依赖追踪串联页面，并保留不可变版本历史。
- **三入口协同**：**MCP**（`POST /mcp`）、**邮件接入**（投递原始邮件/PDF 并永久保留原件）与 **HTTP API**（`/api/v1/*`）。
- **统一账号与细粒度权限**：本地邮箱注册登录 + OIDC（已验证邮箱自动绑定）、每用户独立个人 MCP Token，以及按页面/分类/标签/用户/IP 的权限规则（默认公开可读）。
- **轻量零运维**：基于 Cloudflare 免费额度运行（Workers、D1、R2、Vectorize），无需维护 Redis 或容器集群。*（注意：R2 虽有 10 GB 免费额度，但部署前需先在 Cloudflare 账号中开通 R2 订阅/绑定支付方式。）*

## 从这里开始：安装 Skill 与体验只读 MCP Wiki

最快上手方式是先安装 **Agent Skill**，再直接连接线上只读 MCP 查阅两篇公开文档（只读无需 Token）：

1. **安装 Agent Skill**：下载 `https://memit.motofans.club/download/skill.zip`（或让 AI 客户端读取 [skill/SKILL.md](skill/SKILL.md)），Claude、Cursor、Codex 等客户端即可开箱掌握检索、引用出处与提交规范。
2. **连接并阅读线上只读 Wiki（无需登录）**：
   - MCP 地址：`https://memit.motofans.club/mcp`（Streamable HTTP）
   - 让你的 AI 客户端调用 `read_wiki_page`（或 `search_wiki`）查阅以下两篇入门页面：
     - `memit-how-to-use` — 如何使用 Memit（MCP、HTTP API 与邮件入口指南）
     - `memit-development-philosophy` — Memit 开发理念与第一性原理（连横合纵架构说明）
   - 对应的公开 HTTP 读取接口：`GET /api/v1/pages/memit-how-to-use` 与 `GET /api/v1/pages/memit-development-philosophy`。

## 如何部署自己的 Memit

1. 确保你的 Cloudflare 账号已预先开通 **R2 订阅**（包含 10 GB 免费额度，未开通会导致一键部署被拦截）。
2. 点击下方 **Deploy to Cloudflare** 按钮，并按如下说明填写/留空向导参数：
   - **Vectorize 索引（`memit-vectors`）**：手动填入 **`dimensions = 1024`**、**`metric = cosine`**（对应 `@cf/baai/bge-m3` 向量模型，留空或填错会导致语义搜索失效）。
   - **Build command（构建命令）**：**明确留空**（保持默认的 Deploy command `npx wrangler deploy` 即可；Worker 是 TypeScript，不需要构建步骤）。
   - **`BOOTSTRAP_ADMIN_EMAILS`**：填写你的管理员邮箱（多个邮箱用英文逗号分隔）——Cloudflare 一键部署向导中该项为必填，只有列表中的邮箱才能初始化 `/admin`。
   - 部署阶段无需填写任何 LLM Key 或其他环境变量。

[![Deploy to Cloudflare](https://deploy.workers.cloudflare.com/button)](https://deploy.workers.cloudflare.com/?url=https://github.com/anonsaber/memit)

3. 部署完成后，直接在浏览器打开你部署好的 Worker 下的 `/admin` 页面，创建首个管理员账号（免邮箱验证）并配置审核模型（`LLM_BASE_URL`、`LLM_MODEL`、`LLM_API_KEY`）、开放注册开关及邮件/OIDC 等全部运行配置——所有配置直接保存在 D1 中（应用层会在首次访问 D1 时自动执行单向前进的数据库迁移，无需手动运行 `wrangler d1 migrations apply`）。注意：公开示例站（`https://memit.motofans.club`）已关闭自助注册（`allow_self_registration: false`），仅供只读体验；如需写入，请部署自己的实例，或先通过 `GET /api/v1/auth/status` / MCP `check_registration_status` 检查目标实例是否开放注册。完整命令行部署步骤见 [skill/references/setup.md](skill/references/setup.md)。

## 写入与管理自己的实例

1. **账号、`/dash` 用户中心与个人 MCP Token**：在浏览器打开 `/dash`（或调用接口 `POST /api/v1/auth/register`、`GET /api/v1/auth/verify-email?token=...`、`POST /api/v1/auth/login`、`POST /api/v1/users/me/tokens`），即可生成个人 MCP Token（`memit_mcp_*`）或创建 Cloud MCP（如 Gemini）所需的 OAuth 客户端（`Client ID` + `Client Secret`）。未验证邮箱前仅允许登录与读取，MCP 写入、修改密码与重置密码均需先完成邮箱验证；启用 OIDC 时已验证邮箱会自动绑定。
2. **通过 MCP 写入**：在 MCP 客户端配置 `Authorization: Bearer <你的 MCP Token>`，遵循“先查后写”（`search_wiki` / `find_similar_pages` -> `submit_wiki_page`）即可沉淀已验证知识。

## 相关文档

- [Agent Skill](skill/SKILL.md)
- [第一性原理](docs/FIRST_PRINCIPLES.md)
- [基本需求](docs/REQUIREMENTS.md)
- [结构化数据契约](docs/STRUCTURED_DATA.md)
- [验收标准](docs/ACCEPTANCE.md)
- [运行时限制说明](docs/LIMITED.md)
