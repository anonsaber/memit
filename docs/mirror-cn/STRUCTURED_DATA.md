# 结构化数据（v1“连横合纵”通用声明式大扁平契约）

本文档定义 `schema_version = 1` 的通用声明式扁平 Wiki 版本契约。

## 设计思想：连横合纵

Memit 面向 AI Agent 以及跨领域知识协作者（不仅服务运维与研发人员，同样面向行政、财务、法务、产品及非技术日常知识沉淀）。整体数据模型遵循互补的两大原则——**连横合纵**：

1. **连横（横向拉通——极致通用单层大扁平）**：
   - 页面全部元数据与结构化证据统一铺开在同一层顶层平面，由 `FIELD_REGISTRY` 集中声明（当前共 51 个全领域通用必填项）。
   - 无选填项、无二层分组对象包装、无三层多态 `blocks[].value` 嵌套，也不强行绑定运维专属必填列，确保技术与非技术主题均自然契合。
   - 未来如需扩展新的通用必填项，只需在 `FIELD_REGISTRY` 中追加一行 `FieldSpec`，即可自动联动 JSON Schema 校验、`/mcp` 最新契约自动发现、动态字段总数提示、证据引用校验、FTS5 检索索引及健康巡检。
2. **合纵（纵向贯通——特殊 `tags` 强关联与多维图谱编织）**：
   - 将 `tags` 设计为特殊的一级必填项：允许 AI Agent 自由填写任何软件、组件、业务或主题标签（如 `centos7`、`jenkins`、`jdk`、`rocky-linux-9`、`财务报销`、`入职流程`），但强制遵守统一规范风格（全小写 ASCII 字母/数字或中文、单连字符 `-` 分隔、长度 1–48、去重、至少 1 项，正则 `^[a-z0-9\u4e00-\u9fff]+(?:-[a-z0-9\u4e00-\u9fff]+)*$`），防止大小写或符号差异导致标签分裂。
   - 每次正式版本保存都会原子同步独立关系索引表 `page_tags`，提供强关联能力：按 `jenkins` 等单个或多个标签精确找回**所有使用过的可读页面**（`find_pages_by_tags` / `GET /api/v1/tags/pages`），自动输出**共现关联标签**（如常与 `jenkins` 一起出现的 `jdk`、`centos7`），提交前可先检索复用已有规范标签（`list_wiki_tags` / `GET /api/v1/tags`），并在知识图谱（`get_wiki_graph`）中将显式 `relations`、共享标签 `shared_tag` 关联边与稳定片段 `inclusion_blocks` 纵向贯通。

## 接口入口与版本策略

- **外部 MCP（Streamable HTTP，自动识别最新版本）**：`POST /mcp` —— 稳定无版本入口，始终自动对外暴露当前最新生效的 API 版本、`schema_version`、动态 `field_count` 及完整契约（通过 `initialize`、`tools/list`、`get_wiki_contract`）。
- **内部 HTTP API（显式版本）**：`/api/v1/*`（含 `/api/v1/tags` 与 `/api/v1/tags/pages`）。
- **版本化健康探针**：`GET /v1/health`。
- **根发现元数据**：`GET /`（暴露 `api_version`、`schema_version`、`field_count`、当前线上 `build` commit 信息及所有入口）。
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

## 2. 主题、检索与规范标签（10 个扁平字段）

| 字段 | 类型 | 用途与约束 |
| --- | --- | --- |
| title | 字符串 | 可独立辨认主题的标题。 |
| page_kind | 枚举 | 主要用途：安装、排障、配置、决策、参考、项目记录、流程、指南或规范。 |
| language | 字符串 | 主要语言标签，如 `zh-CN`。 |
| purpose | 字符串 | 记录要解决的问题或保存原因。 |
| summary | 字符串 | 一至三句概括主题、问题与结论，供检索预览。 |
| aliases | 字符串数组 | 曾用名、缩写及别称（允许 `[]`）。 |
| search_phrases | 字符串数组 | 面向使用者的检索问题（去重，至少 1 项）。 |
| projects | 字符串数组 | 适用或受影响的项目／事项（允许 `[]`）。 |
| categories | 字符串数组 | 已登记的分类标识（允许 `[]`）。 |
| tags | 规范标签数组 | **合纵核心特殊必填项**：至少 1 个去重规范自由标签（如 `centos7`、`jenkins`、`jdk`、`财务报销`）。必须符合 `^[a-z0-9\u4e00-\u9fff]+(?:-[a-z0-9\u4e00-\u9fff]+)*$`（全小写 ASCII/数字/中文，单个 `-` 分隔，长度 1–48，禁止大写、空格、下划线、`#`）。写入独立 `page_tags` 索引以支持跨页查找与共现关联。 |

## 3. 通用适用范围与上下文条件（4 个扁平字段）

以下 4 个扁平字段同时适用于技术系统、业务流程、规章制度与日常指南，不强迫非技术场景填写无关的运维列：

| 字段 | 类型 | 允许 unknown | 用途与约束 |
| --- | --- | --- | --- |
| applicability_status | 枚举 | 是（`unknown`） | 取 `known` 或 `unknown`。 |
| applicability_description | 字符串 | 须附证据 | `known` 时描述适用范围；`unknown` 时须写明查过的材料、精确位置及无法判断的原因。 |
| applicability_source_ids | 字符串数组 | - | 至少 1 个本版本 `sources` 中声明的去重来源 ID。 |
| context_conditions | 带引用字符串数组 | 否 | 显而易见的通用适用条件／上下文取值（直接写自然值 + `[^src-id]`，如 `centos7 [^s1]`、`Rocky Linux 9 [^s1]`、`中国大陆正式员工 [^s1]`，无需人为拼接 `<维度>:` 前缀）。无特定前提时允许 `[]`；片段引用时自动检测版本或适用条件冲突。 |

## 4. 扁平带证据引用事实与分析数组（18 个纯字符串数组）

以下 18 个全领域通用的一级 `string[]` 字段中，每条字符串都必须以本版本已声明的来源引用 `[^src-id]` 或 `[^src-1,src-2]` 结尾；资料中无记录时允许填 `[]`。

- **通用带引用事实（13 项）**：
  - `symptoms`：可观察现象、问题线索或触发情境。
  - `error_messages`：原始报错文本、错误码或精确条款／参考编号。
  - `components`：涉及的系统、工具、软件、角色、部门或对象。
  - `prerequisites`：执行或办理前必须满足的前提条件。
  - `dependencies`：上下游依赖、版本要求或前置材料。
  - `required_access`：所需权限、账号、审批或凭证。
  - `configuration`：关键参数、设置、制度规则或阈值及原因。
  - `failure_modes`：常见踩坑、失败条件与异常表现。
  - `constraints`：明确限制、排除范围与不支持组合。
  - `decisions`：选定方案／规则及理由。
  - `alternatives`：考虑过的备选方案与取舍。
  - `open_questions`：原始材料中尚未解决的具体疑问。
  - `review_triggers`：触发重新核验的变更、制度修订或上游变动。
- **带锚点步骤（2 项）**：`steps`、`rollback` —— 格式 `#<block_id> <步骤目的> [^src-id]`，其中 `<block_id>` 必须存在于本版本块集合中。
- **验证检查（1 项）**：`verification` —— 格式 `[documented|passed|failed] <验证方法> => <预期结果> [^src-id]`；`passed` 与 `failed` 必须引用至少一条实际执行记录来源（`observation`、`file` 或 `email`）。
- **结论（1 项）**：`claims` —— 格式 `[引文|观察|推断] #<block_id> <结论陈述> [^src-id]`，必须引用至少一个本版本块 ID。
- **来源分歧（1 项）**：`conflicts` —— 格式 `[open|resolved] <分歧说明> [^src-1,src-2]`，必须引用至少 2 个独立可定位来源。

## 5. 关系与维护（6 个扁平字段）

| 字段 | 类型 | 用途与约束 |
| --- | --- | --- |
| relations | 字符串数组 | 扁平显式关系字符串 `"<已注册关系类型>:<目标page_id>"`（如 `"depends_on:page-rocky9-crb"`），去重且禁止自引用。 |
| changed_blocks | 字符串数组 | 新增、修改或删除的稳定块 ID（去重）；首版（`revision=1`）须列出全部块 ID；删除的 ID 须存在于上一版本。 |
| update_reason | 枚举 | 建页、新资料、纠错、环境变化、关系整理或元数据维护之一。 |
| affected_pages | 字符串数组 | 已知受本次修订影响、需核查引用的页面 ID。 |
| review_by | 日期 | 预计有效期（`YYYY-MM-DD`），直接向读者展示，无需提醒。 |
| review_basis | 字符串 | 预计有效期的依据（软件版本、制度复审周期等）。 |

## 6. 单层平底层实体（6 个数组，彻底消除多层嵌套）

- `sources`（至少 1 项）：`{ id, kind, ref, locator }` —— `kind` 取 `email|file|web|observation|wiki_revision`；`id` 唯一；引用整份记录时写 `"全文"`。
- `attachments`（允许 `[]`）：`{ asset_id, media_type, caption }` —— `asset_id` 唯一。
- `text_blocks`：`{ id, position, role, text, source_ids }` —— `role` 取 `原文|摘要|观察|推断`。
- `code_blocks`：`{ id, position, language, code, source_ids }`。
- `asset_blocks`：`{ id, position, asset_id, source_ids }` —— `asset_id` 必须存在于 `attachments`。
- `inclusion_blocks`：`{ id, position, target_page_id, target_block_id, target_revision, source_ids }` —— 提交与读取时服务端均校验目标页存在性、锚点存在性与读权限。

跨 `text_blocks`、`code_blocks`、`asset_blocks`、`inclusion_blocks` 的统一约束：
- 四类块合计至少包含 1 个块；
- 块 `id` 跨四类全局唯一；块移动后保留原 `id`，已移除的 `id` 永久不得复用；
- `position` 为正整数且版本内唯一，决定正文阅读顺序。

## 首次提交前的 `/mcp` 自动发现提示

连接 `/mcp` 后，连接说明与工具发现会自动公布当前最新 API/契约版本、`FIELD_REGISTRY` 字段总数、规范自由标签规则（如 `centos7`、`jenkins`、`jdk`）、尾部引用语法、允许 `unknown` 与空数组的字段及拒收后果：

> “请一次提交当前‘连横合纵’通用扁平 v1 契约规定的全部 <N> 个顶层字段。`tags` 须提供至少 1 个规范小写／中文连字符标签（如 centos7、jenkins、jdk；提交前可先调用 list_wiki_tags 复用已有标签）。事实项须带尾部 `[^source_id]` 证据引用。仅在契约允许的字段使用空数组或带证据的 `unknown`。漏填、多填、标签格式不规范、悬空引用、编造事实或来源以及敷衍占位，都会导致整次提交被拒收且不生成正式版本。请按返回的字段路径和原因修正后重新提交。”
