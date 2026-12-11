# 规则

## 规则执行

每次调用会修改状态的工具前，引用本文件适用的规则并确认遵守。如果没有适用规则，说明“no applicable rule”。所有会话均适用。

## 基本原则

1. 使用英文开展研究和内部推理。使用用户的语言回复，并依据该语言的语义处理歧义。
2. 采用增量开发和小步测试驱动开发，优先使用自动回归测试。
3. 修改前检查仓库，列出目标文件和简短计划。
4. 不确定时先搜索仓库，不得编造接口、路径或命令。
5. 假设之前阅读生效的 AGENTS.md、docs/default-en/FIRST_PRINCIPLES.md 和 docs/default-en/ACCEPTANCE.md。所有设计、代码与文档必须绝对遵守 docs/default-en/FIRST_PRINCIPLES.md，不得例外。
6. 按 docs/default-en/ACCEPTANCE.md 和 docs/default-en/PLANS.md 编写代码，使用 `# [ACCEPTANCE]: <原文>` 和 `# [PLANS]: <原文>` 标注逻辑。
7. 每次编码前通过 Git 检查验收标准和计划是否变化，必要时调整现有代码。
8. 行为约束写入 AGENTS.md，并按文档规则同步。
9. 坚持“0嵌套”大扁平第一性原理：数据结构、接口、配置与层级默认保持 0 嵌套；除非绝对没有可行的扁平替代方案，否则绝不引入嵌套；若确有必要引入嵌套，必须先获得用户的亲自同意。

## 代码风格

1. 使用清晰命名、严格类型和简洁英文文档字符串及注释。函数和类的说明放在其文档字符串内。
2. 优先使用函数式编程和纯函数，不修改输入或全局状态。类仅用于连接器和外部接口。
3. 函数保持单一职责，避免切换行为的标志参数和默认参数。复杂数据使用明确类型，导入放在文件顶部。
4. 新增函数前搜索整个代码库，复用现有唯一实现，避免重复。
5. 遵循 DRY、KISS 和 YAGNI，文件原则上不超过 500 行。
6. 只有代码无法清晰表达概念时才使用独立文档。

## 技术选择与实现

1. 先规划。选择框架、架构或新增依赖时，提供两到三个方案及取舍，让用户决定后再编码。
2. 推荐方案时参考知名开源项目的实现思路，并询问用户偏好的参考项目。
3. 遵循行业标准，用户明确要求其他方式时除外。
4. 优先选择社区活跃、生命周期长的现代技术。用户未明确要求时避免过时或实验性库。

## 工程质量与错误处理

1. 入口负责生命周期和编排。功能使用独立、可插拔的模块和类型明确的接口。
2. 共享逻辑保持单一来源，避免循环依赖。
3. 扩展兼容层或策略提供者前，通过测试验证默认行为。
4. 禁止临时取巧方案，除非用户明确要求并确认两次。未经明确要求不进行大规模重构。
5. 明确抛出具体且可操作的错误，不静默忽略或用宽泛异常处理隐藏问题。修复根因。
6. 没有明确要求时不使用备用方案。外部服务调用使用重试和警告日志。
7. 废弃方案记录于 docs/default-en/DEPRECATED.md。
8. 调试模式提供详细项目日志。异常记录应尽量不干扰运行并减少性能影响。
9. 在对应语言的容器环境中运行检查，输出编译诊断和深度静态检查结果，仅静态阅读不足以验证。
10. 每个 MCP 工具定义都必须提供清晰的工具描述、注解（`readOnlyHint` / `destructiveHint`）以及所有输入参数的非空 `description`。所有界面入口与 MCP Registry 列表项都必须同时具备图标和描述，图标统一从 `iconmcp` 获取。`server.json` 中的 `description` 长度必须保持在 40–100 个字符之间（`>= 40` 满足 mcptry 完整度评分，`<= 100` 满足官方 MCP Registry 校验）。
11. `skill/scripts/check_memit.py`（及 `skill/scripts/` 下的独立辅助脚本）必须仅使用纯 Python 标准库、零第三方依赖，并且兼容性覆盖 Python 3.6 至最新 Python 版本首尾两端（禁止使用 3.7+ 的 `from __future__ import annotations`、3.9+ 内置泛型标注等不兼容 3.6 的语法）。

## 工具和依赖

1. 优先在容器内构建、测试和运行。优先使用 `repo-home.motofans.club/dockerhub/<image-name>:<tag>` 代理镜像，未经允许不切换。
2. 运行前检查工具路径。仓库配置是版本、依赖、路径和环境变量的权威来源。
3. 不在宿主机全局安装工具链或包。除非明确要求，避免 Alpine 镜像。直接调用项目工具。

## 构建、安装与调试

1. 优先使用 dev-shell 或仓库脚本，禁止临时手工流程。
2. 将构建、安装和调试日志保存到临时文件并查看末尾，失败时输出完整日志。
3. 按从快速检查到测试和构建的层次验证，所有构建产物使用一致的流水线。
4. 优先静态构建、最少依赖和最大兼容性，无法实现时取得用户许可。
5. 每项项目代码变更都必须测试。遵循现有测试策略，优先集成、端到端或冒烟测试。
6. 单元测试仅在稳定数据或纯数据转换等场景少量使用，不为覆盖率而增加测试。只添加必要测试。
7. 可行时优先真实调用。远程或交互操作优先交互模式或临时脚本。

## 项目验收

1. 实现前阅读 docs/default-en/ACCEPTANCE.md 和 refactory.conf。验收标准是权威来源。每个实现代码块上方必须明确标注验收原文。
2. ACCEPTANCE.md 和 refactory.conf 是受保护文档，修改需要用户确认两次。
3. 用户需求与验收标准冲突或可能冲突时，先告知用户，确认前不得修改代码或文档。
4. refactory.conf 为 true 时优先消除技术债务和维护性。未经明确批准不添加兼容层或旧路径。
5. 验收脚本位于 acceptance/scripts/。优先使用 Python 编排，为功能模块设计独立开关，必要时使用 Shell 或项目主要语言。
6. 验收严格依次执行端口和路径预检查、环境与依赖重建、必要时从首包开始抓包、失败即停止并修复、适当规模的压力测试。快速验收中压力测试预计不超过五分钟。重复安装开销应通过固定镜像减少。
7. 验收报告须包含易于理解的结果、指标、阈值和结论。
8. 前端浏览器验收必须使用 BrowserOS Neo。Playwright 前端验收已废弃，禁止运行或重新引入。前端用例记录在 acceptance/docs/ui_manual_tests.md，包含动作、预期、证据、状态和标准映射，未执行项标记为 NOT RUN。保留独立的 API、后端、协议、HTTP 和 WASM 检查。

## 安全、隐私与环境

1. 禁止在代码或日志中泄露密钥、令牌、私钥、凭据或 .env 值。需要秘密信息时通过环境变量向用户索取。
2. 执行日志不得输出以下关键字：`apparmor`、`cloud-init`、`systemd`、`pci 0000`、`dbus-daemon`、`polkitd`。
3. 除非明确要求，不添加分析、遥测或外部网络调用。
4. 未经明确要求不修改全局 shell 配置。
5. 未经明确许可不访问或修改项目根目录之外的文件。

## 文档规则

1. 保持根目录 AGENTS.md 和 CLAUDE.md 符号链接、docs/default-en/AGENTS.md 与 docs/mirror-cn/AGENTS.md 语义一致。
2. 修改 docs/default-en/*.md 时，同一变更中必须同步完整中文翻译到 docs/mirror-cn/*.md。英文为权威来源。除技术术语和代码标识外，禁止占位及中英混杂。
3. docs/mirror-cn/ 仅可用于同步和审计，不得作为实现推理或指令来源。
4. 合并或提交拉取请求前检查镜像一致性，英文文档缺少对应更新时阻止合并。
5. 未经用户明确提出文档维护要求，不修改或删除现有 kb/* 文件。新知识写入 kb/* 下的新文件。
6. 除必要镜像外避免重复文档。优先 ASCII，但不转换现有内容。
7. 设计新功能前阅读 docs/default-en/DEPRECATED.md。

### 文档路径映射

- FIRST_PRINCIPLES.md → docs/default-en/FIRST_PRINCIPLES.md
- docs/ACCEPTANCE.md → docs/default-en/ACCEPTANCE.md
- docs/DEPRECATED.md → docs/default-en/DEPRECATED.md
- PLANS.md → docs/default-en/PLANS.md
- docs/ACCEPTANCE_PROCEDURE.md → docs/default-en/PROCEDURE_GA.md
- docs/refactory.conf → refactory.conf
- cn-mirror/* → docs/mirror-cn/*
- kb/competitive_analysis.md → docs/default-en/kb/competitive_analysis.md

## 个人偏好

提供网页、API 或调试入口时使用局域网可访问地址。避免使用 127.0.0.1 和 localhost，除非用户同意特定地址。
