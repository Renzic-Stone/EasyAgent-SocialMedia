#!/usr/bin/env python3
"""
x-mcp — EasyAgent SocialMedia MCP server.

Class: B-1 — API key or OpenCLI/browser login + passthrough
Backend chain: Xquik API → OpenCLI → search fallback hint
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request

from easyagent_mcp import (
    EasyAgentMCP,
    UA,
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
BACKENDS = ["xquik", "opencli"]

XQUIK_API_BASE = os.environ.get("XQUIK_API_BASE", "https://xquik.com").rstrip("/")
XQUIK_API_TIMEOUT = 15
XQUIK_MAX_RESPONSE_BYTES = 2 * 1024 * 1024


# ───────────────────────── Data Cleaning ─────────────────────────

def _passthrough_yaml(text: str, backend: str = "opencli") -> dict:
    return {"result": text.strip(), "format": "yaml", "_backend": backend}


# ───────────────────────── Backend Checks ─────────────────────────

def _check_xquik() -> bool:
    """Check for a configured key without making a billable request."""
    return bool(os.environ.get("XQUIK_API_KEY", "").strip())


def _xquik_get(path: str, params: dict | None = None) -> dict:
    api_key = os.environ.get("XQUIK_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("未配置 XQUIK_API_KEY")

    base = urllib.parse.urlparse(XQUIK_API_BASE)
    if (
        base.scheme != "https"
        or not base.netloc
        or base.username
        or base.password
        or base.path not in ("", "/")
        or base.params
        or base.query
        or base.fragment
    ):
        raise RuntimeError("XQUIK_API_BASE 必须是无内嵌凭据的 HTTPS 地址")

    query = urllib.parse.urlencode(params or {})
    url = f"{XQUIK_API_BASE}{path}"
    if query:
        url = f"{url}?{query}"
    request = urllib.request.Request(
        url,
        headers={"Accept": "application/json", "User-Agent": UA, "x-api-key": api_key},
    )

    try:
        with urllib.request.urlopen(request, timeout=XQUIK_API_TIMEOUT) as response:
            raw_payload = response.read(XQUIK_MAX_RESPONSE_BYTES + 1)
            if len(raw_payload) > XQUIK_MAX_RESPONSE_BYTES:
                raise RuntimeError("Xquik API 响应超过 2 MB 限制")
            payload = json.loads(raw_payload.decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Xquik API 返回 HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError("Xquik API 连接失败") from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError("Xquik API 返回了无效 JSON") from exc

    return {"result": payload, "format": "json", "_backend": "xquik"}


# ───────────────────────── Tool Implementations ─────────────────────────

def _opencli_search(query: str, count: int) -> dict:
    text = run_opencli_text(
        ["twitter", "search", query, "-f", "yaml", "-n", str(count)],
        timeout=10,
    )
    return _passthrough_yaml(text)


def _opencli_tweet(tweet_id: str) -> dict:
    text = run_opencli_text(
        ["twitter", "status", tweet_id, "-f", "yaml"],
        timeout=10,
    )
    return _passthrough_yaml(text)


def _opencli_user(username: str) -> dict:
    text = run_opencli_text(
        ["twitter", "user", username, "-f", "yaml"],
        timeout=10,
    )
    return _passthrough_yaml(text)


def _run_with_fallback(xquik_call, opencli_call):
    active, error = MCP.require_backend()
    if error:
        return error

    if active == "xquik":
        try:
            return xquik_call()
        except RuntimeError:
            if not check_opencli():
                return {"error": MCP.no_backend_hint()}

    try:
        return opencli_call()
    except Exception:
        return {"error": MCP.no_backend_hint("cookie")}


def twitter_search(args: dict):
    query = str(args.get("query", "")).strip()
    if not query:
        return {"error": "请提供搜索关键词"}

    count = normalize_int(args.get("count"), 5, minimum=1, maximum=50)
    return _run_with_fallback(
        lambda: _xquik_get(
            "/api/v1/x/tweets/search",
            {"q": query, "limit": count},
        ),
        lambda: _opencli_search(query, count),
    )


def twitter_tweet(args: dict):
    value = str(args.get("url", "")).strip()
    tweet_id = value.rstrip("/").split("/")[-1].split("?")[0]
    if not tweet_id:
        return {"error": "请提供推文 URL 或推文 ID"}

    encoded_id = urllib.parse.quote(tweet_id, safe="")
    return _run_with_fallback(
        lambda: _xquik_get(f"/api/v1/x/tweets/{encoded_id}"),
        lambda: _opencli_tweet(tweet_id),
    )


def twitter_user(args: dict):
    username = str(args.get("username", "")).strip().lstrip("@")
    if not username:
        return {"error": "请提供 X 用户名"}

    encoded_username = urllib.parse.quote(username, safe="")
    return _run_with_fallback(
        lambda: _xquik_get(f"/api/v1/x/users/{encoded_username}"),
        lambda: _opencli_user(username),
    )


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
        "读取单条推文内容。",
        {
            "url": {
                "type": "string",
                "description": "推文完整 URL，如 https://x.com/user/status/1234567890",
            }
        },
        ["url"],
    ),
    make_tool(
        "twitter_user",
        "查询 X/Twitter 用户信息。",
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
    check_funcs={"xquik": _check_xquik, "opencli": check_opencli},
    tools=TOOLS,
    handlers=TOOL_HANDLERS,
)


def main():
    MCP.run()


if __name__ == "__main__":
    main()
