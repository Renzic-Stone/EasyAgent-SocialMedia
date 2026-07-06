#!/usr/bin/env python3
"""
reddit-mcp — EasyAgent SocialMedia MCP server.

Class: B-2 — 需登录态（OpenCLI/浏览器）+ 数据清洗
Backend chain: OpenCLI → search fallback hint
"""

from datetime import datetime

from easyagent_mcp import (
    EasyAgentMCP,
    check_opencli,
    make_tool,
    normalize_int,
    run_opencli_json,
    unwrap_items,
)


# ───────────────────────── Platform Metadata ─────────────────────────

SERVER_NAME = "reddit-mcp"
SERVER_VERSION = "0.1.0"
PLATFORM_DESC = "Reddit"
SEARCH_DOMAIN = "reddit.com"
CLASS = "B"
CLEAN = True
BACKENDS = ["opencli"]


# ───────────────────────── Data Cleaning ─────────────────────────

def _clean_post(raw: dict) -> dict:
    if not isinstance(raw, dict):
        raw = {}

    author = raw.get("author") or ""
    if isinstance(author, dict):
        author = author.get("name", "") or author.get("username", "")
    if author and not str(author).startswith("u/"):
        author = f"u/{author}"

    subreddit = raw.get("subreddit_name_prefixed") or raw.get("subreddit") or ""
    if isinstance(subreddit, str) and subreddit.startswith("r/"):
        subreddit = subreddit[2:]

    comments = 0
    for value in (raw.get("num_comments"), raw.get("comments")):
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            comments = int(value)
            break
    if comments == 0 and isinstance(raw.get("comments"), list):
        comments = len(raw["comments"])

    url = raw.get("url") or raw.get("permalink") or ""
    if url and not str(url).startswith("http"):
        url = f"https://www.reddit.com{url}"

    created = ""
    timestamp = raw.get("created_utc") or raw.get("created") or raw.get("timestamp")
    if isinstance(timestamp, (int, float)) and not isinstance(timestamp, bool):
        try:
            created = datetime.utcfromtimestamp(timestamp).strftime("%Y-%m-%d")
        except (OSError, ValueError):
            created = str(timestamp)

    preview = (
        raw.get("preview")
        or raw.get("thumbnail")
        or raw.get("preview_image_url")
        or raw.get("url_overridden_by_dest", "")
    )
    if isinstance(preview, dict) and isinstance(preview.get("images"), list):
        for image in preview["images"]:
            if not isinstance(image, dict):
                continue
            source = image.get("source") if isinstance(image.get("source"), dict) else {}
            preview = source.get("url") or image.get("url") or ""
            if preview:
                break

    result = {
        "id": str(raw.get("id") or ""),
        "title": str(raw.get("title") or ""),
        "subreddit": str(subreddit or ""),
        "author": str(author or ""),
        "score": normalize_int(raw.get("score") or raw.get("ups"), 0, minimum=0),
        "comments": comments,
        "url": str(url or ""),
        "selftext": str(raw.get("selftext") or raw.get("body") or "")[:2000],
        "created": created,
    }
    if preview:
        result["preview"] = str(preview)
    return {key: value for key, value in result.items() if key in ("id", "title") or value not in ("", [], None)}


def _clean_posts(data) -> list:
    return [_clean_post(item) for item in unwrap_items(data, ("data", "items", "posts", "children", "list"))]


# ───────────────────────── Backend Checks ─────────────────────────

def _check_primary_backend() -> bool:
    return check_opencli()


# ───────────────────────── Tool Implementations ─────────────────────────

def reddit_hot(args: dict):
    _, error = MCP.require_backend()
    if error:
        return error

    subreddit = str(args.get("subreddit", "")).strip()
    limit = normalize_int(args.get("limit"), 10, minimum=1, maximum=100)
    command = ["reddit", "hot", "--limit", str(limit), "-f", "json"]
    if subreddit:
        command.append(subreddit)
    try:
        return _clean_posts(run_opencli_json(command))
    except Exception:
        return {"error": MCP.no_backend_hint("cookie")}


def reddit_search(args: dict):
    _, error = MCP.require_backend()
    if error:
        return error

    query = str(args.get("query", "")).strip()
    limit = normalize_int(args.get("limit"), 10, minimum=1, maximum=100)
    try:
        return _clean_posts(
            run_opencli_json(["reddit", "search", query, "--limit", str(limit), "-f", "json"])
        )
    except Exception:
        return {"error": MCP.no_backend_hint("cookie")}


def reddit_post(args: dict):
    _, error = MCP.require_backend()
    if error:
        return error

    url = str(args.get("url", "")).strip()
    try:
        data = run_opencli_json(["reddit", "read", url, "-f", "json"])
        items = unwrap_items(data, ("data", "items", "posts", "children", "list"))
        return _clean_post(items[0] if items else data if isinstance(data, dict) else {})
    except Exception:
        return {"error": MCP.no_backend_hint("cookie")}


def reddit_subreddit(args: dict):
    return reddit_hot({"subreddit": args.get("name", ""), "limit": args.get("limit", 10)})


# ───────────────────────── Tool Registry ─────────────────────────

TOOLS = [
    make_tool(
        "reddit_hot",
        "获取 Reddit 热门帖子。可选指定 subreddit（如不传则取全局热门）。",
        {
            "subreddit": {"type": "string", "default": "", "description": "Subreddit 名称（可选）"},
            "limit": {"type": "number", "default": 10, "description": "返回帖子数量"},
        },
    ),
    make_tool(
        "reddit_search",
        "搜索 Reddit 上的帖子。",
        {
            "query": {"type": "string", "description": "搜索关键词"},
            "limit": {"type": "number", "default": 10, "description": "返回数量"},
        },
        ["query"],
    ),
    make_tool(
        "reddit_post",
        "读取 Reddit 帖子内容及评论。",
        {
            "url": {
                "type": "string",
                "description": "帖子完整 URL，如 https://www.reddit.com/r/subreddit/comments/abc123/...",
            }
        },
        ["url"],
    ),
    make_tool(
        "reddit_subreddit",
        "浏览指定 subreddit 的热门帖子。",
        {
            "name": {"type": "string", "description": "Subreddit 名称，如 python"},
            "limit": {"type": "number", "default": 10, "description": "返回帖子数量"},
        },
        ["name"],
    ),
]

TOOL_HANDLERS = {
    "reddit_hot": reddit_hot,
    "reddit_search": reddit_search,
    "reddit_post": reddit_post,
    "reddit_subreddit": reddit_subreddit,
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
