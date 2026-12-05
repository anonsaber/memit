# 运行时、平台与套餐层级限制说明

本文档记录在开发、测试与运维 Memit 过程中实际验证过的运行时、平台及套餐层级限制。除非特别注明（如 Cloudflare 免费层与付费层差异），否则默认适用于所有层级。

## 1. Cloudflare Workers 与 Python（Pyodide）运行时

### WebCrypto PBKDF2 迭代次数上限（`100,000`）
- **适用范围**：所有 Cloudflare Workers 套餐层级（`workerd` 原生 WebCrypto 实现）。
- **限制说明**：`crypto.subtle.deriveBits` 在使用 `PBKDF2` 算法时，将 `iterations` 上限限制为 **`100,000`**。传入更高迭代次数（例如 `600,000`）会在运行时抛出 `NotSupportedError`（导致注册/登录返回 `500 Internal Server Error`）。
- **规避方案**：在 [users.py](../../src/wiki/auth/users.py) 中将 `WEBCRYPTO_PBKDF2_ITERATIONS` 设为 `100_000`；在缺少 `js.crypto.subtle` 的纯 Python 测试环境中，回退到标准库 `hashlib.pbkdf2_hmac`（`50,000` 次迭代）。

### Pyodide `to_js` 对象与二进制缓冲区转换
- **适用范围**：Cloudflare Python Workers（Pyodide FFI）。
- **限制说明**：`pyodide.ffi.to_js(py_dict)` 默认会将 Python `dict` 转为 JavaScript `Map`，而不是普通 JS 对象（`{...}`）。将 `Map` 传给期望普通配置对象的 WebCrypto API（`subtle.importKey`、`subtle.deriveBits`）会引发 `TypeError` 或 `NotSupportedError`。同理，传给 `BufferSource` 的 `bytes` 需用 `to_js(salt)` 包装，返回的 `ArrayBuffer` 需通过 `bytes(js.Uint8Array.new(bits).to_py())` 读取。
- **规避方案**：所有 JS 配置字典均显式传入 `dict_converter=js.Object.fromEntries`，数组参数显式使用 `to_js([...])`。

### Workers CPU 时间预算（免费层 vs 付费层）
- **免费层（Free Tier）**：单次 HTTP 请求 CPU 时间上限为 `10 ms`。
  - 纯 Python 实现的 PBKDF2 无法在 `10 ms` 内完成，因此必须卸载到原生 WebCrypto。
  - 精确查询（CVE、版本号、命令、单词）必须直接走 D1 FTS5，避免触发向量/嵌入调用。
  - 检索与列表接口仅查询精简摘要字段，避免反序列化完整历史修订内容。
- **付费层（Workers Paid）**：提供更高的 HTTP 与 Cron CPU 时间上限（如最高 30 秒），但 Memit 默认架构以兼容免费层为基准。

### 纯 Python 依赖兼容性（`pywrangler` / `pylock.toml`）
- **适用范围**：所有 Cloudflare Python Workers 套餐层级。
- **限制说明**：通过 `uv run pywrangler sync` 打包进 `python_modules/` 的依赖必须是纯 Python wheel 或 Pyodide（`wasm32`）官方支持的包，无法在 Workers 中加载未适配的原生 C 扩展 wheel。

## 2. Cloudflare D1（SQLite）

### 复合 `SELECT` 语句项数限制（`SQLITE_ERROR [code: 7500]`）
- **适用范围**：所有 D1 套餐层级。
- **限制说明**：在单条 SQL 中串联过多 `SELECT ... UNION ALL SELECT ...` 子句会触发 `too many terms in compound SELECT: SQLITE_ERROR [code: 7500]`。
- **规避方案**：将多表统计或巡检查询拆分为独立查询或小批次执行。

### 免费层与付费层读写配额及写放大控制
- **免费层**：受限于每日行读取/行写入配额以及单库存储上限。
- **规避方案**：
  - `D1UserStore.get_token_and_user_by_hash` 使用单次 `JOIN` 查询同时校验 Token 与用户状态，减少读取次数。
  - Token 的 `last_used_at` 更新采用节流策略（`TOKEN_LAST_USED_THROTTLE_SECONDS = 900`，即 15 分钟），避免每次认证请求都触发 D1 写入。
  - 权限规则采用 Isolate 内存缓存并在规则变更时主动失效。

### API Token 权限隔离与手动 D1 迁移（`code 7403`）
- **适用范围**：CI / Wrangler 自动化流程。
- **限制说明**：仅授予 Workers 部署权限的 `CLOUDFLARE_API_TOKEN` 在执行 `wrangler d1 migrations apply --remote` 时会收到 Cloudflare API 报错 `code: 7403`。
- **规避方案**：CI（`.github/workflows/deploy.yml`）已移除自动迁移步骤，线上 D1 迁移改由有权限的操作人按需手动授权执行。

## 3. Cloudflare Vectorize

### Wrangler `--preset` 合法枚举限制
- **适用范围**：Wrangler CLI（`4.171.0`）及所有套餐层级。
- **限制说明**：`wrangler vectorize create --preset` 仅支持 `@cf/baai/bge-small-en-v1.5`、`@cf/baai/bge-base-en-v1.5`、`@cf/baai/bge-large-en-v1.5`、`openai/text-embedding-ada-002` 与 `cohere/embed-multilingual-v2.0`，**不支持** `@cf/baai/bge-m3`。
- **规避方案**：使用显式维度与度量参数创建 1024 维索引：
  ```bash
  npx wrangler vectorize create memit-vectors --dimensions 1024 --metric cosine
  ```

### 部署前索引必须已存在
- **适用范围**：所有套餐层级。
- **限制说明**：只要 `wrangler.jsonc` 中声明了 `vectorize` 绑定，就必须先在目标 Cloudflare 账号下创建对应索引，否则 `wrangler deploy` 会失败。

## 4. 边缘 WAF 与容器网络

### Cloudflare 边缘 WAF 拦截 Python 默认 `urllib`
- **适用范围**：访问 `*.workers.dev` 的外部 HTTP 客户端。
- **限制说明**：使用 Python `urllib.request` 默认 `User-Agent`（`Python-urllib/...`）发起请求时，往往会在到达 Worker 前被 Cloudflare 边缘 WAF 返回 HTTP `403` 拦截。
- **规避方案**：验证线上接口时使用 `curl`、`httpx` 或显式设置常规 `User-Agent`。

### 容器内 Node.js / Wrangler IPv6 超时
- **适用范围**：无出网 IPv6 路由的 Docker / 开发容器环境。
- **限制说明**：容器内运行 `wrangler`（Node.js）默认可能优先解析 IPv6 地址，导致连接 `api.cloudflare.com` 超时。
- **规避方案**：在容器内执行 `wrangler` 时附加环境变量 `NODE_OPTIONS=--dns-result-order=ipv4first`。

## 5. 外发邮件

### Workers 上 SMTP 25 端口被封禁
- **适用范围**：所有 Cloudflare Workers 套餐层级。
- **限制说明**：Worker 无法建立到 `25` 端口的出站 TCP 连接，无法直接向收件人 MX 服务器投递邮件，也无法运行邮件服务器。
- **规避方案**：将邮件交给提交服务器（submission server）投递，而不是直接投递。

### 465/587 端口的 SMTP 需要 TCP sockets API
- **适用范围**：所有 Cloudflare Workers 套餐层级；特别是 Python Workers。
- **限制说明**：提交端口 `465`（隐式 TLS）与 `587`（STARTTLS）只能通过 TCP sockets API（`cloudflare:sockets` 的 `connect()`）访问。JavaScript Worker 可配合 `nodejs_compat` 使用（如 nodemailer），但 Python Worker 没有等价的邮件库：SMTP 只能通过 Pyodide FFI 在 JS socket 上手写实现，脆弱且未经验证。
- **规避方案**：不要在 Worker 里用 SMTP，改用 HTTP 接口发邮件（见下）。

### 免费层 Cloudflare Email Sending 只能发给已验证地址
- **适用范围**：Cloudflare Workers 免费层与付费层。
- **限制说明**：免费层 Email Sending 只能发给账号内已验证的目标地址（最多 200 个，每个地址须先点击验证链接）。发给其他地址会抛出 `E_RECIPIENT_PLAN_RESTRICTED`。发给任意收件人（例如给注册用户的邮箱发验证码或找回密码链接）需要 Workers Paid（每月 5 美元起，含 3000 封，超出部分 0.35 美元/千封）。
- **规避方案**：在免费层不要依赖 Cloudflare Email Sending 发用户邮件，改用 HTTP 邮件接口（见下）。

### 外发邮件必须走 HTTP 接口
- **适用范围**：所有 Cloudflare Workers 套餐层级。
- **限制说明**：Worker 能依赖的传输方式只有 HTTPS `fetch()`（`443` 端口）。25 端口被直接封禁，465/587 的 SMTP 需要 TCP sockets API 加邮件库，而 Python 运行时没有可用的邮件库。
- **规避方案**：调用 HTTP 邮件 API 发邮件。凭据（API key 或 token）必须存为 Worker secret（`wrangler secret put`），不得写进 `wrangler.jsonc` 或代码。发件身份与送达率（SPF/DKIM/DMARC）属于邮件服务方，不属于 Worker。

### 外发邮件走 JMAP（自建服务器）
- **适用范围**：所有 Cloudflare Workers 套餐层级。
- **当前做法**：Worker 通过自建 JMAP 服务器经 HTTPS（`fetch()`，`443` 端口）发送用户邮件（注册验证、密码重置、已注册提醒），遵循 RFC 8620/8621：先 `GET` 会话 URL 发现 `apiUrl` 与邮件账号，再一次 `POST` 携带 `Email/set`（创建邮件）与 `EmailSubmission/set`（提交发送）。不涉及 SMTP，也不依赖 Cloudflare Email Sending。
- **配置**：`JMAP_SESSION_URL`、`JMAP_USERNAME`、`JMAP_PASSWORD`（Worker secret，`wrangler secret put`）；可选 `JMAP_FROM_EMAIL`（默认取用户名）。代码里不硬编码任何主机。三项必填值缺任何一项即禁用发信，账号流程退化为不发邮件的通用响应。
- **令牌**：邮件链接携带无状态 HS256 签名令牌（Worker secret `MEMIT_EMAIL_TOKEN_SECRET`）。密码重置令牌 1 小时过期，验证令牌 24 小时过期；每个令牌绑定当前密码哈希，改密码后自动失效。
- **迁移说明**：注册验证需要 `0007_email_verified.sql` 迁移新增的 `email_verified` 列。迁移尚未应用时代码会优雅降级（验证报告不可用，而非报错），已有用户回填为已验证。登录从不以验证为前提。
