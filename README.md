# EasyAgent-SocialMedia

> Agent 请先读 [AGENTS.md](AGENTS.md)，再执行安装。不识别 `AGENTS.md` 的工具请读 [AgentReadme.md](AgentReadme.md)。不要在询问用户平台选择前注册 MCP。

**把 AI Agent 的互联网社交平台能力拆成一个个独立的 MCP server，而不是塞进一个大一统框架。**

> `EasyAgent` 是一系列轻量 MCP 工具集的总称。
> `SocialMedia` 是这个系列的第一套：B站、X、小红书、Reddit。

> **如果你想了解项目，请往下看。如果你只想直接获取这个 MCP 服务，请直接对你的 AI Agent 提出要求，而非阅读这份文档。**

---

```
                     数据干净（透传）    需数据清洗（提取/去冗余）
                     ─────────────────   ─────────────────────────
零配置（公开 API）     A-1: B站           A-2: 模板就绪
需登录（Cookie/CLI）   B-1: X             B-2: 小红书, Reddit
```

每个 MCP server 是独立进程，互不影响，按需启动，零 token 注入。

---

## 故事

> 灵感来源于 [Agent-Reach](https://github.com/Panniantong/Agent-Reach)，一个非常优秀的项目——它让你的 AI Agent 能读取 15 个互联网平台，一站式安装、体检、路由。
>
> 但在实际使用中我发现一个问题：**它太重了。**
>
> 框架本身加上所有渠道的检测逻辑、SKILL.md + 6 个 references 每次对话注入 ~30KB token、不需要的平台也占空间、更新依赖上游节奏…… 我只需要其中三个平台（B站、X、小红书），不想为整个框架买单。
>
> 我提出拆成独立的 MCP server——每个平台一个，进程隔离，按需加载。我的 AI 助手（Hermes Agent）负责落地：写代码、搭模板、做规范化。
>
> **结果好得超出预期：**
> - MCP 是独立进程，不占 context，不耗 token
> - 每个 server 按需注册，要哪个配哪个
> - 统一内部 runtime + OpenCLI 后端 + 搜索引擎兜底，废弃独立 CLI
> - 一个崩了不影响其他
>
> 用着用着，Reddit 也加进来了。代码慢慢规范化，形成了"四象限分类"的模板体系。
>
> 这就是 EasyAgent-SocialMedia 的由来——**不是另一个框架，而是一组你可以自由搭配的 MCP server，每台只干一件事，但干得漂亮。**

## 架构

```bash
Hermes Agent / Claude Code / Codex / Cursor …
        │
   MCP 网关（进程隔离，按需启动）
        │
   ├── bilibili-mcp   →  [A-1] 公开API → 自动降级 OpenCLI → 搜索引擎兜底
   ├── x-mcp          →  [B-1] Xquik API → OpenCLI → 搜索引擎兜底
   ├── xiaohongshu-mcp → [B-2] OpenCLI → [Cookie失效] 搜索引擎兜底
   └── reddit-mcp     →  [B-2] OpenCLI → [Cookie失效] 搜索引擎兜底
```

每个 MCP server 作为独立进程运行；backend 检测、降级、doctor 和协议层由同一套内部 runtime 承载，平台文件只描述自己的差异。

代码层面统一为一套可复制框架：

```bash
servers/easyagent_mcp.py      # 统一 MCP runtime：协议、doctor、OpenCLI、兜底、工具分发
servers/*_mcp.py              # 平台薄适配层：元信息、清洗、后端检查、业务函数、工具注册
template/mcp_template.py      # 与成品同构的新平台模板
```

四个成品文件都保持同一段落顺序：`Platform Metadata` → `Data Cleaning` → `Backend Checks` → `Tool Implementations` → `Tool Registry` → `MCP App`。平台差异只放在这些明确区域里，方便 Agent 学习和改编。

## 四象限分类

| 象限 | 登录 | 数据清洗 | 示例 |
|------|------|---------|------|
| **A-1** | 无需登录 | 无需清洗（直接透传） | B站（公开 API） |
| **A-2** | 无需登录 | **需要清洗** | 模板就绪（知乎等） |
| **B-1** | **需要登录** | 无需清洗 | X |
| **B-2** | **需要登录** | **需要清洗** | 小红书, Reddit |

每个 MCP 文件头标注 `CLASS` + `CLEAN` + `QUADRANT`，`doctor()` 输出也包含这些字段。`doctor()` 只确认后端通道状态；B 类平台的登录态失败由业务调用报错触发 `_no_backend_hint()`，从而约束模型走搜索兜底并提示用户更新登录态。

## 成品一览

| MCP | 类 | 文件 | 链路 |
|-----|-----|------|------|
| bilibili-mcp | A-1 | `servers/bilibili_mcp.py` | 公开API → 自动降级 OpenCLI → 搜索引擎兜底 |
| x-mcp | B-1 | `servers/x_mcp.py` | Xquik API → OpenCLI → 搜索引擎兜底 |
| xiaohongshu-mcp | B-2 | `servers/xiaohongshu_mcp.py` | OpenCLI → [Cookie失效] 搜索引擎兜底 |
| reddit-mcp | B-2 | `servers/reddit_mcp.py` | OpenCLI → [Cookie失效] 搜索引擎兜底 |

每个 MCP server 提供 4-5 个 tool（搜索、详情、评论、状态诊断），均源自同一套模板。

## 一句话启动

下载这个项目后，告诉你的 AI Agent：

> 「帮我配置 EasyAgent-SocialMedia，项目在 [路径]/EasyAgent-SocialMedia。」

Agent 请按以下流程执行：

### Agent 安装流程

```plaintext
1. 读取 `AGENTS.md` 和本 README，理解项目结构
2. 询问用户：需要配置哪些平台？（如 B站、X、小红书、Reddit）
3. 根据用户选择的平台，按以下规则操作：
   - [A 类] 零配置，直接注册即可使用
   - [B 类] X 可选配置 `XQUIK_API_KEY`；未配置时安装 OpenCLI，再注册
   - [B 类] 其他平台先安装 OpenCLI，再注册
4. 全部注册完成后，调每个 MCP 的 `doctor()` 确认后端通道状态
5. 告知用户需装 Chrome 扩展，**必须提供可以直接点击的完整超链接**：
   https://chromewebstore.google.com/detail/opencli/ildkmabpimmkaediidaifkhjpohdnifk
6. 用户装完扩展、登录对应网站后，调 `doctor()` 逐一确认通道；不要把 OpenCLI connected 直接等同于平台已登录
7. 列出校验结果：
   ✅ 已就绪的平台（A 类 API 可用，或 B 类通道可用且业务调用未触发登录态错误）
   ❌ 需处理的平台（每个给出根域名可点击链接，方便用户点开登录）
   ```

> **Agent 要点：** OpenCLI 的安装（`npm install -g @jackwener/opencli`）由你自动执行，不需要用户动手。
> 用户只需要做两件事：装 Chrome 扩展 + 登录网站。等用户说"装好了"时，先调 `doctor()` 确认通道；若后续业务调用返回 `_no_backend_hint()`，按提示兜底，不要自行修复。

### 注册命令参考

```bash
# Agent 自行执行，不需要用户手动输入
hermes mcp add bilibili-mcp --command python --args {项目路径}/servers/bilibili_mcp.py
hermes mcp add x-mcp --command python --args {项目路径}/servers/x_mcp.py
hermes mcp add xiaohongshu-mcp --command python --args {项目路径}/servers/xiaohongshu_mcp.py
hermes mcp add reddit-mcp --command python --args {项目路径}/servers/reddit_mcp.py
```

### 用户看到的体验

```plaintext
你: "帮我配置 EasyAgent-SocialMedia，项目在 ~/EasyAgent-SocialMedia"
Agent: "好的，你需要哪些平台？B站、X、小红书、Reddit？"
你: "B站和 X 吧"
Agent: "B站已就绪。正在安装 OpenCLI... 装好了。
       请装 Chrome 扩展（点击链接安装）：
       https://chromewebstore.google.com/detail/opencli/ildkmabpimmkaediidaifkhjpohdnifk
       然后在 Chrome 里登录对应网站，登录完告诉我。"
你: "装好了"
Agent: 调 doctor() → "通道情况如下：
       ✅ B站 —— 零配置，直接可用
       ✅ X —— OpenCLI 通道已连接；登录态由实际搜索确认
       ❌ 小红书 —— 未配置，如果需要请告诉我
       链接快速直达：https://x.com"
你: "好，够了"
```

## 模板结构

```
template/mcp_template.py
├── Platform Metadata（SERVER_NAME / CLASS / CLEAN / BACKENDS）
├── Data Cleaning（_clean_item / _clean_items）
├── Backend Checks（_check_public_api / _check_primary_backend）
├── Tool Implementations（平台业务函数）
├── Tool Registry（TOOLS / TOOL_HANDLERS）
└── MCP App（EasyAgentMCP 实例 + main）

servers/easyagent_mcp.py
├── MCP stdio JSON-RPC 协议层
├── doctor() 输出契约
├── OpenCLI 检测与调用
├── _no_backend_hint() 模型行为约束
└── 工具分发与 JSON 文本响应
```

## 附：手动注册参考

以下命令仅供了解 Agent 在背后做了什么。正常使用你不需要手动执行它们——告诉 Agent 一句话，它会代劳。

```bash
# 注册 B站（零配置，直接可用）
hermes mcp add bilibili-mcp --command python --args /path/to/servers/bilibili_mcp.py

# 安装 OpenCLI（解锁 X + 小红书 + Reddit 的登录态）
npm install -g @jackwener/opencli
# 装 Chrome 扩展：https://chromewebstore.google.com/detail/opencli/ildkmabpimmkaediidaifkhjpohdnifk

# 注册其他平台
hermes mcp add x-mcp --command python --args /path/to/servers/x_mcp.py
hermes mcp add xiaohongshu-mcp --command python --args /path/to/servers/xiaohongshu_mcp.py
hermes mcp add reddit-mcp --command python --args /path/to/servers/reddit_mcp.py
```

### 扩展流程（从模板创建新 MCP）

1. 复制模板：`cp template/mcp_template.py servers/new_platform_mcp.py`
2. 设置 `SERVER_NAME`、`PLATFORM_DESC`、`SEARCH_DOMAIN`、`CLASS`、`CLEAN`、`BACKENDS`
3. 按需要实现 `Data Cleaning` 和 `Backend Checks`
4. 在 `Tool Implementations` 中写平台业务函数
5. 在 `Tool Registry` 中登记 `TOOLS` 和 `TOOL_HANDLERS`
6. 保持 `MCP = EasyAgentMCP(...)` 和 `main()` 结构不变
7. 注册到网关（Agent 会自动执行这一步）

MCP 协议层、`doctor()`、OpenCLI 检测、兜底提示和工具分发都在 `servers/easyagent_mcp.py`，新平台只需要照模板填平台差异。

## 对比 Agent-Reach

| 维度 | Agent-Reach | EasyAgent-SocialMedia |
|------|------------|------------|
| 架构 | 大一统框架 + 15 渠道 | **独立 MCP server，按需组合** |
| Token 开销 | ~30KB（skill + refs） | **0**（MCP 是独立进程） |
| 进程模型 | 单进程 | **多进程，隔离运行** |
| 依赖 | pip install agent-reach | **零外部框架依赖，只装底层 CLI；内部 runtime 统一代码模式** |
| 扩展 | 改项目代码 | **加一个 MCP server 配置** |
| 维护 | 等上游更新 | **各自独立，坏了修哪个** |

## Tools 参考

| Tool | 用途 | 适用 MCP |
|------|------|---------|
| `bilibili_search` / `bilibili_hot` / `bilibili_video` | 搜索 / 热门 / 详情 | bilibili-mcp |
| `twitter_search` / `twitter_tweet` / `twitter_user` | 搜索 / 读推文 / 用户 | x-mcp |
| `xiaohongshu_search` / `xiaohongshu_note` / `xiaohongshu_comments` | 搜索 / 笔记 / 评论 | xiaohongshu-mcp |
| `reddit_hot` / `reddit_search` / `reddit_post` / `reddit_subreddit` | 热门 / 搜索 / 阅读 / 版块 | reddit-mcp |
| `doctor` | 后端状态诊断 | 全部 |

## Xquik 结构化 X 后端（可选）

`x-mcp` 会优先使用 [Xquik](https://xquik.com) 的结构化 REST API。它返回 JSON，
不需要把浏览器 Cookie 交给 MCP 进程。未配置 API key 时，现有 OpenCLI 路径保持不变。

1. 在 [Xquik Dashboard](https://dashboard.xquik.com) 创建 API key。
2. 只在启动 MCP 的环境中设置 key，不要写入仓库：

```bash
export XQUIK_API_KEY="..."
python servers/x_mcp.py
```

可选的自托管兼容端点可通过 `XQUIK_API_BASE` 配置；它必须是无内嵌凭据的 HTTPS
地址。默认值是 `https://xquik.com`。`doctor()` 只检查 key 是否配置，不会为了健康检查
发起计费请求。

当前映射：

| MCP tool | Xquik route |
|----------|-------------|
| `twitter_search` | `GET /api/v1/x/tweets/search` |
| `twitter_tweet` | `GET /api/v1/x/tweets/{id}` |
| `twitter_user` | `GET /api/v1/x/users/{username}` |

API 参数和响应结构以 [Xquik API 文档](https://docs.xquik.com/api-reference/overview)
为准。

Xquik is an independent third-party service. Not affiliated with X Corp.
"Twitter" and "X" are trademarks of X Corp.

## License

MIT
