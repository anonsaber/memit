# Memit

[English](README.md) | **简体中文**

面向 AI Agent 的结构化 Wiki，部署在 Cloudflare Python Workers 上，提供 MCP（`POST /mcp`）、Email Routing 邮件接入与版本化 HTTP API（`/api/v1/*`）三个入口。

## 核心特性

- **连横合纵（Horizontal-Vertical Weaving）扁平 v1 契约**：36 个收敛、零嵌套的必填顶层字段统一注册于 `FIELD_REGISTRY`（`src/wiki/contract.py`），以规范化 `tags` 驱动跨页关联、知识图谱、权限控制与片段冲突检测。
- **服务端自动校验**：在保存任何正式版本前，均执行结构化契约校验与兼容 OpenAI API 的服务端 LLM 内容审核。
- **Cloudflare 免费层架构**：基于 Python Workers + D1（关系数据 + FTS5 全文检索）+ R2（不可变原始邮件/PDF 归档）+ Vectorize（通过 Workers AI 使用 `@cf/baai/bge-m3`）+ Cron Trigger 定时维护。
- **解耦的身份与授权体系**：支持可替换的本地邮箱/密码认证与个人 MCP Token、静态 Bearer Token，以及基于邮箱自动绑定的 OIDC JWKS；支持 7 项独立操作权限（`read`、`write`、`modify`、`delete`、`create`、`lock`、`unlock`）及 `manage_permissions`。

## 文档导航

- [第一性原理](docs/mirror-cn/FIRST_PRINCIPLES.md)
- [基本需求](docs/mirror-cn/REQUIREMENTS.md)
- [结构化数据契约](docs/mirror-cn/STRUCTURED_DATA.md)
- [验收标准](docs/mirror-cn/ACCEPTANCE.md)
- [实施计划](docs/mirror-cn/PLANS.md)
- [已废弃方案](docs/mirror-cn/DEPRECATED.md)
- [Agent Skill 与自托管指南](skill/SKILL.md)

## 快速检查（开发容器）

```bash
scripts/dev-container.sh build
scripts/dev-container.sh lint
scripts/dev-container.sh test
```
