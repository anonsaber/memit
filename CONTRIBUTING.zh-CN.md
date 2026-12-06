# 为 memit 做贡献

感谢你对 memit 的兴趣。memit 是一个面向 AI 的 wiki：内容粘进来，AI 把它整理成页，之后不管从哪儿想起，都能找到。这份指南说明如何参与贡献，以及哪些是红线。

本文是 [CONTRIBUTING.md](CONTRIBUTING.md) 的中文翻译。

**语言说明。**除 MIT 许可证外，项目文档的理解以中文文档为准，这是对人的解释权。作者是中文母语者，中英文版本含义有出入时，以中文文本为准，还请见谅。在仓库里干活的 AI 则以英文文档为准，见 AGENTS.md。

## 许可证

memit 使用 [MIT 许可证](LICENSE)。提交 Pull Request 即表示你同意你的贡献同样按 MIT 许可证授权。

"memit" 这个名字和 logo 不在 MIT 许可证的覆盖范围内。不要用它们来暗示项目为你背书。

## 合并方式

Pull Request 是请求，不是义务。维护者会审阅每一个 PR，决定哪些能合进这个仓库。PR 写得再好也可能被拒绝，这是正常的，不是对你工作的否定。

如果你的改动没有合进来，你随时可以留在自己的 fork 里：MIT 许可证明确允许这样做。

第一性原理本身的改动只能在复核窗口内提出——见[第一性原理（复核周期）](docs/default-en/FIRST_PRINCIPLES.md)。

## 先读这些

写代码或文档之前，先读这几个文件。它们是这个项目的标准答案：

- `docs/default-en/FIRST_PRINCIPLES.md`——设计原则。所有设计、代码、文档都必须无条件遵守。
- `docs/default-en/ACCEPTANCE.md`——项目必须做到的事。
- `docs/default-en/PLANS.md`——实现遵循的计划。
- `AGENTS.md`——工作规则（这份指南是其中与贡献有关的部分的摘要）。

每次写代码之前，先检查 acceptance 和 plans 有没有变，有变化要相应调整已有代码。

## 红线

以下规则的完整表述在各自的权威文档里，本节只做指向。如果你的改动与其中任何一条冲突，都不会被合并。

- **扁平优先，零嵌套**——[第一性原理 §1](docs/default-en/FIRST_PRINCIPLES.md)。
- **ACCEPTANCE.md 和 refactory.conf 受保护**——[AGENTS.md](AGENTS.md)（项目验收）。不要在 PR 里改它们。
- **不要加统计、遥测、对外网络调用，代码和日志里不要放密钥**——[AGENTS.md](AGENTS.md)（安全、隐私与环境）。
- **没有明确要求，不要写 fallback 方案、不要用 hack、不要大规模重构**——[AGENTS.md](AGENTS.md)（工程质量与错误处理）。
- **每次代码改动都要有测试**——[AGENTS.md](AGENTS.md)（构建、安装与调试）。按层次验证，从最快的检查开始（见下）。
- **文档要配镜像**——[AGENTS.md](AGENTS.md)（文档规则）。
- **代码风格**——[AGENTS.md](AGENTS.md)（代码风格；基本原则）。
- **第一性原理只能在复核窗口内改动**——[第一性原理（复核周期）](docs/default-en/FIRST_PRINCIPLES.md)。

## 改动流程

1. Fork 仓库，建一个聚焦的分支。每个 PR 只做一件事，保持小。
2. 加函数之前先搜整个代码库，复用已有的实现。不要重复造轮子。
3. 先写测试（小步 TDD），再实现。
4. 跑一遍下面的检查，确保通过。
5. 开 PR，说明改了什么、为什么。关联相关的 issue。

## 检查

Python 3.12+（项目用 `uv`）。在仓库根目录执行：

```bash
ruff check src tests acceptance scripts/write_build_info.py
mypy src
PYTHONPATH=src pytest -v
```

CI 跑的是同一套检查。检查不过的 PR 不会被合并。

## 提 issue

Bug、问题或提议都请开 issue。方向性的改动（框架、架构、依赖），先开 issue，让维护者定夺，再写代码。
