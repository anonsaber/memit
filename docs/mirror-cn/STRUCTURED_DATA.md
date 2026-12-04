# 结构化数据

本文是每篇 Wiki 正式版本的字段契约草案，供逐项评审。每个版本均须具备下列 46 个顶层字段。服务端拒绝缺失字段、额外字段和类型错误。待整理邮件沿用 pending 流程，整理为正式版本时适用本契约。

## 版本与权限

| 字段 | 类型 | 填写方 | 用途与约束 |
| --- | --- | --- | --- |
| schema_version | 整数 | Agent | 字段契约版本，首版为 1，用于解释历史数据。 |
| page_id | 字符串 | Agent | 页面的稳定标识，改名和修订沿用同一标识。 |
| revision | 正整数 | Agent | 页内版本号，从 1 递增。更新请求须声明所依据的版本，避免覆盖并发修改。 |
| recorded_at | 时间戳 | Agent | Agent 声明的版本记录时间，使用 UTC。 |
| actor_id | 字符串 | Agent | 提交本次写入者的稳定标识，须与已认证身份一致，支持追溯后台更新。 |
| policy_ref | 字符串 | Agent | 指向权限系统中的策略，按授权配置确定。读取历史版本和引用片段也须鉴权。 |
| change_note | 字符串 | Agent | 说明本次新增或修改的内容及依据，首次提交说明建页缘由。 |

## 主题与检索

| 字段 | 类型 | 填写方 | 用途与约束 |
| --- | --- | --- | --- |
| title | 字符串 | Agent | 可独立辨认主题的标题。 |
| page_kind | 枚举 | Agent | 页面主要用途，从安装、排障、配置、决策、参考、项目记录中选一项。 |
| language | 字符串 | Agent | 正文的主要语言，使用语言标签，如 zh-CN。 |
| purpose | 字符串 | Agent | 记录要解决的问题及保存原因，支持以后按现象找回。 |
| summary | 字符串 | Agent | 用一至三句概括解决了什么问题、得出了什么结论，供检索结果预览。 |
| aliases | 字符串数组 | Agent | 项目曾用名、缩写及文档中出现的别称。 |
| search_phrases | 字符串数组 | Agent | 从使用者角度描述查找这篇记录时可能输入的问题，至少一项。 |
| projects | 字符串数组 | Agent | 记录适用或受影响的项目名称。 |
| categories | 字符串数组 | Agent | 分类标识，使用系统已登记的分类。 |
| tags | 字符串数组 | Agent | 规范标签标识，同义写法解析后去重。 |

## 适用条件与操作

| 字段 | 类型 | 填写方 | 用途与约束 |
| --- | --- | --- | --- |
| applicability | 对象 | Agent | 说明结论适用的环境、版本或前提。取值见下文。 |
| symptoms | 证据项数组 | Agent | 记录可观察到的故障表现，包括发生条件。 |
| error_messages | 证据项数组 | Agent | 保留有检索价值的原始报错文本或错误码。 |
| components | 证据项数组 | Agent | 涉及的服务、软件包、模块及各自在本场景中的作用。 |
| environments | 环境项数组 | Agent | 分别记录已知的系统、架构、运行时或软件版本约束。 |
| prerequisites | 证据项数组 | Agent | 执行前必须满足的条件，如仓库已启用。 |
| dependencies | 证据项数组 | Agent | 列出依赖项及有依据的版本要求。 |
| required_access | 证据项数组 | Agent | 记录操作目标环境所需的账号权限，与 Wiki 阅读权限分别维护。 |
| steps | 步骤数组 | Agent | 按执行顺序引用具体操作所在的正文块。 |
| configuration | 证据项数组 | Agent | 记录配置键、配置位置及取值理由。示例中的凭据使用占位符。 |
| verification | 检查项数组 | Agent | 给出验证方法和可观察的成功条件，说明是否实际验证过。 |
| rollback | 步骤数组 | Agent | 按执行顺序记录有依据的撤销或恢复步骤。 |
| failure_modes | 证据项数组 | Agent | 记录已知失败条件和表现，便于判断步骤为何未生效。 |
| constraints | 证据项数组 | Agent | 记录明确的使用限制、例外和不支持的组合。 |

## 正文、来源与分析

| 字段 | 类型 | 填写方 | 用途与约束 |
| --- | --- | --- | --- |
| blocks | 数组 | Agent | 按阅读顺序存放正文，至少一个内容块。块标识作为跨页引用的稳定锚点。 |
| sources | 数组 | Agent | 至少一项来源。原始邮件、附件、网页或用户自己的观察均可作为依据。 |
| attachments | 数组 | Agent | 本页关联的原件及展示用途。附件可由多个版本共用。 |
| claims | 结论项数组 | Agent | 将可独立核对的结论关联到正文和原始证据。 |
| decisions | 决策项数组 | Agent | 保留所选方案、选择理由及其证据。 |
| alternatives | 证据项数组 | Agent | 记录实际考虑过的替代方案及取舍。 |
| conflicts | 分歧项数组 | Agent | 保留来源之间尚未消解或已经解释的矛盾。 |
| open_questions | 证据项数组 | Agent | 记录已有材料留下的具体问题及问题出处。 |

## 关系与维护

| 字段 | 类型 | 填写方 | 用途与约束 |
| --- | --- | --- | --- |
| relations | 数组 | Agent | 与其他页面的关系，用于图谱维护。 |
| changed_blocks | 字符串数组 | Agent | 列出此次新增、修改或删除的稳定块标识；首次提交列出全部块。 |
| update_reason | 枚举 | Agent | 本次版本的主要成因，从建页、新资料、纠错、环境变化、关系整理、元数据维护中选一项。 |
| affected_pages | 字符串数组 | Agent | 列出已确定受本次修订影响的页面标识，供后台核查跨页引用。 |
| review_by | 日期 | Agent | 预计有效至哪一天，供读者判断时效。 |
| review_basis | 字符串 | Agent | 估计有效期的理由，写明依赖的软件版本、发布周期或其他依据。 |
| review_triggers | 证据项数组 | Agent | 记录应重新核对结论的具体变化，如上游停止支持某个系统版本。 |

## 复合字段

以下对象同样按所列键严格校验。所有标识均为非空字符串。

- applicability 包含 status、description、source_ids。status 取 known 或 unknown。known 时 description 描述适用范围。unknown 时 description 说明查过哪些位置、为什么仍无法判断，source_ids 必须能定位到这些依据。
- sources 每项包含 id、kind、ref、locator。kind 取 email、file、web、observation 或 wiki_revision。ref 指向可回查的原件、原始观察记录或具体版本，locator 记录页码、章节、邮件段落或时间点；引用整份记录时显式写“全文”。正文使用的 source_ids 必须指向本版本中的来源。
- attachments 每项包含 asset_id、media_type、caption。asset_id 指向持久保存的原件。作为证据时，sources 另行给出原件内的具体位置。
- blocks 每项均包含 id、kind、source_ids、value。kind 取 text、code、asset 或 inclusion。text 的 value 包含 role 和 text，role 取原文、摘要、观察或推断。code 的 value 包含 language 和 code。asset 的 value 包含 asset_id，指向本页附件。inclusion 的 value 包含 page_id、block_id、revision，分别记录目标页面、稳定锚点和本版本采用的目标版本。服务端校验引用目标及读取权限。块移动后保留 id，移除后的 id 不得另作他用。
- relations 每项包含 type 和 page_id，分别指向登记的关系类型和目标页。外部 Agent 通过 MCP、后台维护 Agent 通过内部 API 更新持久化的关系及图谱数据。

## 数组成员的固定字段

下表中每个键都必填。除特别说明外，文本值为非空字符串。source_ids 是本版本来源标识数组，至少含一项。block_id 和 block_ids 指向本版本正文块。changed_blocks 中已删除的标识须能在上一版本找到。

| 成员类型 | 固定键 | 填写规则 |
| --- | --- | --- |
| 证据项 | text、source_ids | 一项表达一个可核对的事实、条件或问题。 |
| 环境项 | dimension、value、source_ids | dimension 描述维度，如系统、架构、软件版本。value 保留确切范围，例如 Rocky Linux 9。 |
| 步骤 | block_id、purpose、source_ids | purpose 说明这一步要达到的目的，具体命令由正文块提供。 |
| 检查项 | method、expected、status、source_ids | status 取 documented、passed 或 failed。后两者必须能定位实际执行记录。 |
| 决策项 | choice、reason、source_ids | 分别填写采取的方案与选择理由。 |
| 结论项 | statement、basis、block_ids、source_ids | basis 取引文、观察或推断，block_ids 至少一项。 |
| 分歧项 | description、status、source_ids | status 取 open 或 resolved，至少引用两个可定位的来源项。已解释的分歧在 description 中写明依据。 |

各类数组均须出现。集合字段记录本版本材料中有依据的成员。没有可记录成员时使用空数组，表示本次材料没有记载该类事项。空的 rollback 不能被解释为操作可逆或无需回滚。Agent 不得为填满集合而虚构操作、测试结果或来源。服务端校验字段类型和引用完整性，并检查材料中已明确的事项是否漏填。

## 首次提交前的 MCP 提示

首次连接时，服务说明应主动告知 Agent 全部字段必填。写入工具的描述应重复该要求及拒收后果，并在输入结构中列全当前版本的必填键，包含各类嵌套对象对应的必填键。Agent 在发现工具时即可获得类型、枚举、证据、空数组及 unknown 的规则，无需先试交一次。

面向 Agent 的提示：“请一次提交全部 46 个顶层字段，并填全各对象规定的键。按来源填写事实和证据。仅在契约允许时使用空数组或有证据的 unknown。漏填、多填、编造事实或来源、用占位文字敷衍字段，都会导致整次提交被拒收，不生成正式版本。请根据返回的字段路径和原因修正后重新提交。”字段数量及规则须与工具当前公布的契约一致。

验收时，让新连接的 Agent 在首次调用写入工具前指出必填字段、合法空值和拒收后果。若提交有多处问题，应一次返回本轮已发现的全部问题，以减少往返。

## 提交与验收

全部 46 个字段由 AI Agent 创建、更新和维护，包括标识、时间、版本号和权限策略引用。外部 Agent 通过 MCP 提交，后台维护 Agent 可直接通过内部 Wiki API 提交。两条路径使用相同的字段契约，MCP 向客户端公布该契约。服务端只按 Agent 提交的数据更新存储。程序对两个入口自动执行鉴权、校验和审核，通过后直接更新，无需人工审批。如果字段缺失、内容不合格或版本冲突，服务端返回原因，由 Agent 修正并重新提交。所有对象禁止额外键。字符串禁止空白占位。附件、分类、标签或关系确实没有成员时提交空数组；服务端审核空数组是否符合原始资料。当前仅 applicability 允许表达“暂无”，使用结构化的 unknown 和可核对的证据。审核通过后才能保存版本。

以引用 PDF 第 7 页的安装笔记验收。清理邮件待办后，仍能通过来源定位到附件原页；新增修订后，旧版本仍保留当时采用的引用版本。校验还应能拒绝未知字段、遗漏字段、悬空引用及无证据的 unknown，并返回对应字段路径和原因。
