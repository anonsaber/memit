# 结构化数据（v1“连横合纵”37 字段精炼大扁平契约）

本文档定义 `schema_version = 1` 的收敛版通用声明式大扁平 Wiki 版本契约。

## 设计思想：连横合纵

Memit 面向 AI Agent 以及跨领域知识协作者（覆盖运维、研发、行政、财务、法务、产品及日常知识沉淀），严格贯彻 **“大扁平优先”第一性原理**（除非绝对没有可行的扁平替代方案并获用户亲自同意，否则绝不引入嵌套），核心采用 **连横合纵** 架构：

1. **连横（横向拉通——37 项零重叠单层大扁平）**：
   - 页面全部元数据与结构化证据铺开在单一顶层平面，由 `FIELD_REGISTRY` 统一声明（当前精炼收敛为 37 个（含 quality_score）零语义重叠、跨领域通用的必填字段）。
   - 无选填项、无二层分组对象包装、无三层多态 `blocks[].value` 嵌套，也不强行绑定运维专属列。
   - 未来如需扩展新的通用必填项，只需在 `FIELD_REGISTRY` 中追加一行 `FieldSpec`，自动联动 JSON Schema 校验、`/mcp` 最新契约自动发现、动态字段总数提示、证据引用校验、FTS5 检索索引及健康巡检。
2. **合纵（纵向贯通——特殊复数 `tags` 一物四用与多维图谱编织）**：
   - 全仓统一使用复数 `tags` 作为核心纵向贯通字段：AI Agent 可自由填写任何软件、环境、项目或业务主题标签（如 `centos7`、`jenkins`、`jdk`、`rocky-linux-9`、`财务报销`、`入职流程`），只需遵守统一规范风格（全小写 ASCII/数字/中文、单连字符 `-` 分隔、长度 1–48、去重、至少 1 项，正则 `^[a-z0-9\u4e00-\u9fff]+(?:-[a-z0-9\u4e00-\u9fff]+)*$`）。
   - `tags` 同时承载四大能力：（1）自由分类与环境/项目上下文标记；（2）独立关系索引表 `page_tags` 驱动跨页强关联查询（`find_pages_by_tags`、`list_wiki_tags` 与共现 `related_tags`）；（3）权限规则匹配；（4）片段引用时的版本标签冲突自动检测（如 `centos7` vs `centos8`、`rocky-linux-9` vs `rocky-linux-10`）以及知识图谱自动生成 `shared_tag` 关联边。

## 接口入口与版本策略

- **外部 MCP（Streamable HTTP，自动识别最新版本）**：`POST /mcp` —— 稳定无版本入口，接入后自动暴露当前最新 API 版本、`schema_version`、动态 `field_count` 及完整契约（`initialize`、`tools/list`、`get_wiki_contract`）。
- **内部 HTTP API（显式版本）**：`/api/v1/*`（含扁平字段投影 `GET /api/v1/pages/{page_id}?fields=...`、版本 Diff `GET /api/v1/pages/{page_id}/diff?from=1&to=2`、四维影响面 `GET /api/v1/pages/{page_id}/impact`、标签索引 `GET /api/v1/tags` 与 `GET /api/v1/tags/pages?tags=jenkins,jdk&match=all`、来源反查 `GET /api/v1/sources/pages?ref=...&locator=...`，以及 PDF 单页精准提取 `GET /api/v1/assets/{asset_id}?page_id=...&locator=page+7&extract_page=true`）。
- **版本化健康探针**：`GET /v1/health`。
- **根发现元数据**：`GET /`（API 客户端请求 `Accept: */*` 时暴露 `api_version`、`schema_version`、`field_count`、当前线上 `build` commit 信息及所有入口；浏览器请求 `Accept: text/html` 时返回双语落地页）。
- 所有 HTTP 响应均附带版本头 `X-Memit-API-Version: v1` 与 `X-Memit-Schema-Version: 1`。

## 1. 版本与权限（7 个标量字段）

| 字段 | 类型 | 用途与约束 |
| --- | --- | --- |
| schema_version | 整数 | 字段契约版本（固定为 `1`），用于解释历史数据。 |
| page_id | 字符串 | 页面稳定标识，改名与修订沿用同一标识。 |
| revision | 正整数 | 页内版本号，从 1 递增；更新请求须声明 `base_revision` 防止并发覆盖。 |
| recorded_at | 时间戳 | Agent 声明的 UTC 时间戳（`Z` 或 `+00:00`）。 |
| actor_id | 字符串 | 提交者稳定标识，必须与已认证身份一致。 |
| policy_ref | 字符串 | 权限策略引用；历史版本、片段引用与标签关联查询均严格执行读权限。 |
| change_note | 字符串 | 变更内容与依据，首次建页说明建页原因。 |

## 2. 主题、检索与规范 `tags`（7 个扁平字段）

| 字段 | 类型 | 用途与约束 |
| --- | --- | --- |
| title | 字符串 | 可独立辨认主题的标题。 |
| page_kind | 枚举数组 | 页面动机：这页为什么存在；至少一个，可多选。规范值为英文：question, requirement, research, evidence, analysis, discussion, draft, conclusion, phenomenon, decision, experience, guide, record, idea, definition, specification, retrospective, hypothesis, archive, troubleshooting, configuration；中文动机名可提交，服务端自动转换。 |
| language | 字符串 | 主要语言标签，如 `zh-CN`。 |
| summary | 字符串 | 一至三句概括主题、记录目的、问题与结论，供检索预览。 |
| search_phrases | 字符串数组 | 面向使用者的检索问句、别名与缩写（去重，至少 1 项）。 |
| categories | 字符串数组 | 用于分类与权限策略的分类标识（允许 `[]`）。 |
| tags | 规范标签数组 | **合纵核心特殊必填项**：至少 1 个去重规范自由标签，承载工具、环境、项目与业务主题（如 `centos7`、`jenkins`、`jdk`、`rocky-linux-9`、`财务报销`）。须匹配 `^[a-z0-9\u4e00-\u9fff]+(?:-[a-z0-9\u4e00-\u9fff]+)*$`（长度 1–48），写入 `page_tags` 索引以支持跨页查找、共现标签、图谱联动与版本冲突检测。 |

## 3. 适用范围（3 个扁平字段）

| 字段 | 类型 | 允许 unknown | 用途与约束 |
| --- | --- | --- | --- |
| applicability_status | 枚举 | 是（`unknown`） | 取 `known` 或 `unknown`。 |
| applicability_description | 字符串 | 须附证据 | `known` 时描述适用边界；`unknown` 时须写明查过的材料、精确位置及无法判断的原因。 |
| applicability_source_ids | 字符串数组 | - | 至少 1 个本版本 `sources` 中声明的去重来源 ID。 |

## 4. 扁平带证据引用事实与分析数组（8 个纯字符串数组）

以下 8 个收敛后的全领域通用一级 `string[]` 字段中，每条字符串都必须以本版本已声明的来源引用 `[^src-id]` 或 `[^src-1,src-2]` 结尾；资料中无记录时允许填 `[]`。

- **通用带引用事实（4 项）**：
  - `symptoms`：可观察现象、触发情境、原始报错文本、错误码或精确参考条款。
  - `prerequisites`：开始前需满足的前置条件、依赖、涉及对象／角色及所需权限／审批。
  - `constraints`：明确限制、排除范围、不支持组合及常见坑点／失败模式。
  - `decisions`：选定方案／制度规则、考虑过的备选方案、取舍与理由。
- **带锚点步骤（1 项）**：
  - `steps`：有序操作、配置或回退步骤 —— 格式 `#<block_id> <步骤目的> [^src-id]`，`<block_id>` 必须存在于本版本块集合中。
- **验证检查（1 项）**：
  - `verification`：格式 `[documented|passed|failed] <验证方法> => <预期结果> [^src-id]`；`passed` 与 `failed` 必须引用至少一条实际执行记录来源（`observation`、`file` 或 `email`）。
- **结论（1 项）**：
  - `claims`：格式 `[quote|observation|inference] #<block_id> <结论陈述> [^src-id]`，必须引用至少一个本版本块 ID。
- **来源分歧（1 项）**：
  - `conflicts`：格式 `[open|resolved] <分歧说明> [^src-1,src-2]`，必须引用至少 2 个独立可定位来源。

## 5. 关系与维护（6 个扁平字段）

| 字段 | 类型 | 用途与约束 |
| --- | --- | --- |
| relations | 字符串数组 | 扁平显式关系字符串 `"<已注册关系类型>:<目标page_id>"`（如 `"depends_on:page-rocky9-crb"`），去重且禁止自引用。 |
| changed_blocks | 字符串数组 | 新增、修改或删除的稳定块 ID（去重）；首版（`revision=1`）须列出全部块 ID；删除的 ID 须存在于上一版本。 |
| update_reason | 枚举 | create、new_material、correction、environment_change、relation_maintenance、metadata_maintenance 之一；中文值可提交，服务端自动转换。 |
| review_by | 日期 | 预计有效期（`YYYY-MM-DD`），直接向读者展示，无需提醒。 |
| review_basis | 字符串 | 预计有效期的依据及触发重新核验的条件或事件。 |
| quality_score | 数值 | 证据与质量得分：`[0, 100]` 区间内的有限小数，或 `-1`。客户端通常提交 `-1` 作为必填占位值；只要评分器可用，服务端就会用真实得分覆盖它（仅当 Decisions API 不可用时才保留 `-1`）。 |

## 6. 单层平底层实体（6 个数组，彻底消除多层嵌套）

- `sources`（至少 1 项）：`{ id, kind, ref, locator }` —— `kind` 取 `email|file|web|observation|wiki_revision`；`id` 唯一；引用整份记录时写 `"全文"`。
- `attachments`（允许 `[]`）：`{ asset_id, media_type, caption }` —— `asset_id` 唯一。
- `text_blocks`：`{ id, position, role, text, source_ids }` —— `role` 取 `source|summary|observation|inference`（中文角色名可提交，服务端自动转换）。
- `code_blocks`：`{ id, position, language, code, source_ids }`。
- `asset_blocks`：`{ id, position, asset_id, source_ids }` —— `asset_id` 必须存在于 `attachments`。
- `inclusion_blocks`：`{ id, position, target_page_id, target_block_id, target_revision, source_ids }` —— 提交与读取时服务端均校验目标页存在性、锚点存在性与读权限。

跨 `text_blocks`、`code_blocks`、`asset_blocks`、`inclusion_blocks` 的统一约束：
- 四类块合计至少包含 1 个块；
- 块 `id` 跨四类全局唯一；块移动后保留原 `id`，已移除的 `id` 永久不得复用；
- `position` 为正整数且版本内唯一，决定正文阅读顺序。

## 首次提交前的 `/mcp` 自动发现提示

连接 `/mcp` 后，连接说明与工具发现会自动公布当前最新 API/契约版本、`FIELD_REGISTRY` 字段总数（`37`）、规范自由 `tags` 规则（如 `centos7`、`jenkins`、`jdk`）、尾部引用语法、允许 `unknown` 与空数组的字段及拒收后果。
