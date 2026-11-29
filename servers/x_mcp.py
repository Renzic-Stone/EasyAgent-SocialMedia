#!/usr/bin/env python3
"""
x-mcp — EasyAgent SocialMedia MCP server.

Class: B-1 — 需登录态（OpenCLI/浏览器）+ 透传
Backend chain: OpenCLI → search fallback hint
"""

from easyagent_mcp import (
    EasyAgentMCP,
    check_opencli,
    make_tool,
    normalize_int,
    run_opencli_text,
)


# ───────────────────────── Platform Metadata ─────────────────────────

SERVER_NAME = "x-mcp"
SERVER_VERSION = "0.2.0"
PLATFORM_DESC = "X/Twitter"
SEARCH_DOMAIN = "twitter.com"
CLASS = "B"
CLEAN = False
BACKENDS = ["opencli"]


# ───────────────────────── Data Cleaning ─────────────────────────

def _passthrough_yaml(text: str, backend: str = "opencli") -> dict:
    return {"result": text.strip(), "format": "yaml", "_backend": backend}


def _extract_tweet_id(url_or_id: str) -> str:
    text = str(url_or_id).strip().split("?")[0].split("#")[0].rstrip("/")
    if "/" in text:
        return text.split("/")[-1]
    return text


# ───────────────────────── Backend Checks ─────────────────────────

def _check_primary_backend() -> bool:
    return check_opencli()


# ───────────────────────── Tool Implementations ─────────────────────────

def twitter_search(args: dict):
    _, error = MCP.require_backend()
    if error:
        return error

    query = str(args.get("query", "")).strip()
    count = normalize_int(args.get("count"), 5, minimum=1, maximum=50)
    try:
        text = run_opencli_text(
            ["twitter", "search", query, "--limit", str(count), "-f", "yaml"]
        )
        return _passthrough_yaml(text)
    except Exception as exc:
        return MCP.handle_opencli_error(exc)


def twitter_tweet(args: dict):
    _, error = MCP.require_backend()
    if error:
        return error

    tweet_id = _extract_tweet_id(args.get("url", ""))
    try:
        text = run_opencli_text(["twitter", "thread", tweet_id, "-f", "yaml"])
        return _passthrough_yaml(text)
    except Exception as exc:
        return MCP.handle_opencli_error(exc)


def twitter_user(args: dict):
    _, error = MCP.require_backend()
    if error:
        return error

    username = str(args.get("username", "")).strip().lstrip("@")
    command = ["twitter", "profile"]
    if username:
        command.append(username)
    command.extend(["-f", "yaml"])
    try:
        text = run_opencli_text(command)
        return _passthrough_yaml(text)
    except Exception as exc:
        return MCP.handle_opencli_error(exc)


# ───────────────────────── Tool Registry ─────────────────────────

TOOLS = [
    make_tool(
        "twitter_search",
        "搜索 X/Twitter 上的推文。",
        {
            "query": {"type": "string", "description": "搜索关键词"},
            "count": {"type": "number", "default": 5, "description": "返回数量"},
        },
        ["query"],
    ),
    make_tool(
        "twitter_tweet",
        "读取推文及其上下文对话（主贴与回复链）。",
        {
            "url": {
                "type": "string",
                "description": "推文完整 URL 或推文 ID，如 https://x.com/user/status/1234567890",
            }
        },
        ["url"],
    ),
    make_tool(
        "twitter_user",
        "查询 X/Twitter 用户资料。",
        {"username": {"type": "string", "description": "用户名（不含 @ 前缀）"}},
        ["username"],
    ),
]

TOOL_HANDLERS = {
    "twitter_search": twitter_search,
    "twitter_tweet": twitter_tweet,
    "twitter_user": twitter_user,
}


# ───────────────────────── MCP App ─────────────────────────

MCP = EasyAgentMCP(
    server_name=SERVER_NAME,
    server_version=SERVER_VERSION,
    platform_desc=PLATFORM_DESC,
    search_domain=SEARCH_DOMAIN,
    server_class=CLASS,
    clean=CLEAN,
    backends=BACKENDS,
    check_funcs={"opencli": _check_primary_backend},
    tools=TOOLS,
    handlers=TOOL_HANDLERS,
)


def main():
    MCP.run()


if __name__ == "__main__":
    main()
