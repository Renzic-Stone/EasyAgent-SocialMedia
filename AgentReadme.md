# AgentReadme

本文件给不自动识别 `AGENTS.md` 的 Agent 一个更明显的安装入口。

## 安装契约

Agent 不能因为本机已经安装了 OpenCLI、已有旧 MCP 配置，或 README 里列出了四个平台，就默认注册全部平台。必须先询问用户要配置哪些平台。

推荐对话：

```plaintext
我已读取项目说明。你需要配置哪些平台？B站、X、小红书、Reddit？
```

用户选择后再执行：

1. A 类平台直接注册。
2. B 类平台先执行 `npm install -g @jackwener/opencli`，再注册。
3. 注册后调用所选 MCP 的 `doctor()`。
4. 如果选择了 B 类平台，给用户浏览器扩展链接（Chrome / Edge 等 Chromium 浏览器均可直接安装）：
   https://chromewebstore.google.com/detail/opencli/ildkmabpimmkaediidaifkhjpohdnifk
5. 用户安装扩展并登录网站后，再调用 `doctor()` 确认通道状态。

## doctor 边界

`doctor()` 是后端通道体检，不是完整站点登录态校验。

- A 类：确认公开 API 和可选 OpenCLI 降级通道。
- B 类：确认 OpenCLI daemon + Chrome 扩展连接。
- `quadrant` 由 `CLASS + CLEAN` 推导，例如 X 是 B-1，小红书和 Reddit 是 B-2。
- B 类的实际登录态失败，由业务调用返回的 `_no_backend_hint()` 处理。

当业务调用返回登录态/后端不可用提示时，Agent 必须遵循提示：使用搜索引擎兜底，不要反复改命令、换参数或自行修复。

## 扩展代码模式

本项目现在采用统一内部 runtime：

- `servers/easyagent_mcp.py`：MCP 协议、`doctor()`、OpenCLI、兜底提示、工具分发。
- `servers/*_mcp.py`：平台薄适配层。
- `template/mcp_template.py`：和四个成品同构的新平台模板。

新增或改造平台时，产品文件必须保持同一段落顺序：

1. `Platform Metadata`
2. `Data Cleaning`
3. `Backend Checks`
4. `Tool Implementations`
5. `Tool Registry`
6. `MCP App`

不要在产品文件里重新手写 MCP stdio 循环、独立 `doctor()` 结构或独立 OpenCLI 兜底文案。公共能力放进 `easyagent_mcp.py`，平台差异放进对应区块。

## 平台分类

| 平台 | MCP | 类 | 清洗 |
|------|-----|----|------|
| B站 | `bilibili-mcp` | A-1 | 否 |
| X/Twitter | `x-mcp` | B-1 | 否 |
| 小红书 | `xiaohongshu-mcp` | B-2 | 是 |
| Reddit | `reddit-mcp` | B-2 | 是 |
