#!/usr/bin/env python3
"""
bilibili-mcp — EasyAgent SocialMedia MCP server.

Class: A-1 — 零配置（公开 API）+ 透传
Backend chain: public API → OpenCLI → search fallback hint
"""

import html
import json
import re
import urllib.request
from urllib.parse import quote

from easyagent_mcp import (
    EasyAgentMCP,
    check_opencli,
    kv_rows_to_dict,
    make_tool,
    normalize_int,
    run_opencli_json,
    UA,
)


# ───────────────────────── Platform Metadata ─────────────────────────

SERVER_NAME = "bilibili-mcp"
SERVER_VERSION = "0.2.0"
PLATFORM_DESC = "B站"
SEARCH_DOMAIN = "bilibili.com"
CLASS = "A"
CLEAN = False
PUBLIC_API_BACKEND = "api (零依赖)"
BACKENDS = [PUBLIC_API_BACKEND, "opencli"]

BILIBILI_API = "https://api.bilibili.com/x/web-interface"


# ───────────────────────── Data Cleaning ─────────────────────────

def _clean_text(value) -> str:
    text = str(value or "")
    text = re.sub(r"<[^>]+>", "", text)
    return html.unescape(text).strip()


def _normalize_pic(value) -> str:
    pic = str(value or "").strip()
    if pic.startswith("//"):
        return f"https:{pic}"
    return pic


def _extract_bvid(raw: str) -> str:
    text = str(raw).strip()
    match = re.search(r"(BV[A-Za-z0-9]+)", text)
    return match.group(1) if match else text


def _video_summary(raw: dict) -> dict:
    stat = raw.get("stat", {}) if isinstance(raw.get("stat"), dict) else {}
    owner = raw.get("owner", {}) if isinstance(raw.get("owner"), dict) else {}
    return {
        "title": _clean_text(raw.get("title", "")),
        "bvid": raw.get("bvid", ""),
        "author": raw.get("author") or owner.get("name", ""),
        "views": raw.get("play") or stat.get("view", 0),
        "danmaku": raw.get("video_review") or stat.get("danmaku", 0),
        "duration": raw.get("duration", ""),
        "pic": _normalize_pic(raw.get("pic", "")),
    }


def _video_detail(raw: dict) -> dict:
    stat = raw.get("stat", {}) if isinstance(raw.get("stat"), dict) else {}
    owner = raw.get("owner", {}) if isinstance(raw.get("owner"), dict) else {}
    return {
        "title": _clean_text(raw.get("title", "")),
        "desc": _clean_text(raw.get("desc", ""))[:500],
        "author": owner.get("name", ""),
        "views": stat.get("view", 0),
        "likes": stat.get("like", 0),
        "coins": stat.get("coin", 0),
        "favorites": stat.get("favorite", 0),
        "danmaku": stat.get("danmaku", 0),
        "duration": raw.get("duration", 0),
        "pic": _normalize_pic(raw.get("pic", "")),
        "tags": [t.get("tag_name", "") for t in raw.get("tags", []) if isinstance(t, dict)],
    }


def _extract_search_videos(payload: dict) -> list[dict]:
    """Extract video items from Bilibili `search/all/v2` response."""
    videos = []
    body = payload.get("data", {})
    if not isinstance(body, dict):
        return videos

    result_groups = body.get("result")
    if isinstance(result_groups, list):
        for group in result_groups:
            if not isinstance(group, dict):
                continue
            if group.get("result_type") == "video" and isinstance(group.get("data"), list):
                for item in group["data"]:
                    if isinstance(item, dict):
                        videos.append(_video_summary(item))
            elif group.get("type") == "video":
                videos.append(_video_summary(group))
        if videos:
            return videos

    sections = body.get("sections")
    if isinstance(sections, list):
        for section in sections:
            if not isinstance(section, dict):
                continue
            for item in section.get("items", []):
                if isinstance(item, dict) and item.get("type") == "video":
                    videos.append(_video_summary(item))
    return videos


# ───────────────────────── Backend Checks ─────────────────────────

def _bili_api(path: str, params: dict | None = None) -> dict:
    url = f"{BILIBILI_API}/{path}"
    if params:
        query = "&".join(f"{key}={quote(str(value))}" for key, value in params.items())
        url += f"?{query}"
    try:
        request = urllib.request.Request(
            url,
            headers={
                "User-Agent": UA,
                "Referer": "https://www.bilibili.com/",
            },
        )
        with urllib.request.urlopen(request, timeout=5) as response:
            return json.loads(response.read())
    except Exception as exc:
        return {"code": -1, "error": str(exc)}


def _check_public_api() -> bool:
    return _bili_api("popular", {"ps": 1}).get("code") == 0


# ───────────────────────── Tool Implementations ─────────────────────────

def bilibili_search(args: dict):
    query = str(args.get("query", "")).strip()
    count = normalize_int(args.get("count"), 5, minimum=1, maximum=50)

    data = _bili_api("search/all/v2", {"keyword": query, "page": 1})
    if data.get("code") == 0:
        return _extract_search_videos(data)[:count]

    if check_opencli():
        try:
            return run_opencli_json(
                ["bilibili", "search", query, "--limit", str(count), "-f", "json"]
            )
        except Exception as exc:
            return MCP.handle_opencli_error(exc)
    return {"error": MCP.no_backend_hint()}


def bilibili_video(args: dict):
    raw_bvid = str(args.get("bvid", "")).strip()
    bvid = _extract_bvid(raw_bvid)

    data = _bili_api("view", {"bvid": bvid})
    if data.get("code") == 0:
        return _video_detail(data.get("data", {}))

    if check_opencli():
        try:
            result = run_opencli_json(["bilibili", "video", raw_bvid, "-f", "json"])
            return kv_rows_to_dict(result)
        except Exception as exc:
            return MCP.handle_opencli_error(exc)
    return {"error": MCP.no_backend_hint()}


def bilibili_hot(args: dict):
    count = normalize_int(args.get("count"), 10, minimum=1, maximum=50)

    data = _bili_api("popular")
    if data.get("code") == 0:
        videos = [
            _video_summary(item)
            for item in data.get("data", {}).get("list", [])
            if isinstance(item, dict)
        ]
        return videos[:count]

    if check_opencli():
        try:
            return run_opencli_json(
                ["bilibili", "hot", "--limit", str(count), "-f", "json"]
            )
        except Exception as exc:
            return MCP.handle_opencli_error(exc)
    return {"error": MCP.no_backend_hint()}


# ───────────────────────── Tool Registry ─────────────────────────

TOOLS = [
    make_tool(
        "bilibili_search",
        "搜索B站视频",
        {
            "query": {"type": "string", "description": "搜索关键词"},
            "count": {"type": "number", "default": 5, "description": "返回数量"},
        },
        ["query"],
    ),
    make_tool(
        "bilibili_video",
        "获取B站视频详情（标题/描述/播放数据）",
        {"bvid": {"type": "string", "description": "视频BV号或完整视频链接，如 BV1xx"}},
        ["bvid"],
    ),
    make_tool(
        "bilibili_hot",
        "获取B站热门视频",
        {"count": {"type": "number", "default": 10, "description": "返回数量"}},
    ),
]

TOOL_HANDLERS = {
    "bilibili_search": bilibili_search,
    "bilibili_video": bilibili_video,
    "bilibili_hot": bilibili_hot,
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
    check_funcs={PUBLIC_API_BACKEND: _check_public_api, "opencli": check_opencli},
    tools=TOOLS,
    handlers=TOOL_HANDLERS,
)


def main():
    MCP.run()


if __name__ == "__main__":
    main()
