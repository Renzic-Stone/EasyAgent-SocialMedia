#!/usr/bin/env python3
"""
xiaohongshu-mcp — EasyAgent SocialMedia MCP server.

Class: B-2 — 需登录态（OpenCLI/浏览器）+ 数据清洗
Backend chain: OpenCLI → search fallback hint
"""

import re

from easyagent_mcp import (
    EasyAgentMCP,
    check_opencli,
    kv_rows_to_dict,
    make_tool,
    normalize_int,
    run_opencli_json,
    unwrap_items,
)


# ───────────────────────── Platform Metadata ─────────────────────────

SERVER_NAME = "xiaohongshu-mcp"
SERVER_VERSION = "0.2.0"
PLATFORM_DESC = "小红书"
SEARCH_DOMAIN = "xiaohongshu.com"
CLASS = "B"
CLEAN = True
BACKENDS = ["opencli"]


# ───────────────────────── Data Cleaning ─────────────────────────

def _first_text(*values) -> str:
    for value in values:
        if isinstance(value, str) and value.strip():
            return value.strip()
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return str(int(value))
    return ""


def _parse_count(value) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value)
    if not isinstance(value, str):
        return None
    raw = value.strip().replace(",", "").replace("，", "").rstrip("+")
    if not raw:
        return None
    if raw.isdigit():
        return int(raw)
    match = re.match(r"^(\d+(?:\.\d+)?)([wWkK万千])$", raw)
    if not match:
        return None
    number = float(match.group(1))
    unit = match.group(2).lower()
    multiplier = 10000 if unit in ("w", "万") else 1000
    return int(round(number * multiplier))


def _first_int(*values) -> int:
    for value in values:
        parsed = _parse_count(value)
        if parsed is not None:
            return parsed
    return 0


def _extract_note_id(url_or_id: str) -> str:
    text = str(url_or_id).strip()
    if re.match(r"^[a-f0-9]{10,32}$", text, re.I):
        return text
    for pattern in (
        r"/(?:explore|search_result|discovery/item|item|note)/([a-f0-9]{10,32})",
        r"note_id=([a-f0-9]{10,32})",
        r"id=([a-f0-9]{10,32})",
    ):
        match = re.search(pattern, text, re.I)
        if match:
            return match.group(1)
    return text


def _normalize_note_target(url_or_id: str) -> str:
    """Preserve full note URLs (with xsec_token) required by OpenCLI Xiaohongshu adapters."""
    text = str(url_or_id).strip()
    if re.match(r"^https?://", text, re.I):
        return text
    return _extract_note_id(text)


def _clean_note(raw, *, fallback_url: str = "") -> dict:
    raw = kv_rows_to_dict(raw)
    if not isinstance(raw, dict):
        raw = {}
    note = raw.get("note") if isinstance(raw.get("note"), dict) else {}
    data = raw.get("data") if isinstance(raw.get("data"), dict) else {}
    user = raw.get("author") or raw.get("user") or raw.get("owner") or {}
    if not isinstance(user, dict):
        user = {"name": str(user)}
    interact = raw.get("interact_info") if isinstance(raw.get("interact_info"), dict) else {}

    tags = []
    for tag_source in (raw.get("tags"), raw.get("tag_list"), raw.get("tagList"), raw.get("hashtags")):
        if isinstance(tag_source, str) and tag_source.strip():
            tags = [part.strip() for part in re.split(r"[,，]", tag_source) if part.strip()]
            if tags:
                break
            continue
        if not isinstance(tag_source, list):
            continue
        for tag in tag_source:
            if isinstance(tag, dict):
                name = _first_text(
                    tag.get("name"), tag.get("tag_name"), tag.get("tag"),
                    tag.get("tagName"), tag.get("id"),
                )
            else:
                name = str(tag).strip() if tag else ""
            if name:
                tags.append(name)
        if tags:
            break

    images = []
    for image_list in (
        raw.get("images"), raw.get("image_list"), raw.get("imageList"),
        raw.get("imgs"), raw.get("img_list"), raw.get("imgList"), raw.get("pictures"),
    ):
        if not isinstance(image_list, list):
            continue
        for image in image_list:
            if isinstance(image, str):
                images.append(image)
                continue
            if not isinstance(image, dict):
                continue
            info_list = image.get("info_list")
            info_url = ""
            if isinstance(info_list, list) and info_list and isinstance(info_list[0], dict):
                info_url = info_list[0].get("url", "")
            file_info = image.get("file") if isinstance(image.get("file"), dict) else {}
            image_info = image.get("image") if isinstance(image.get("image"), dict) else {}
            url = _first_text(
                image.get("url"), image.get("url_default"), image.get("urlDefault"),
                image.get("original"), info_url, file_info.get("url"), image_info.get("url"),
            )
            if url:
                images.append(url)
        if images:
            break

    note_url = _first_text(raw.get("url"), raw.get("note_url"), raw.get("noteUrl"), fallback_url)
    note_id = _first_text(
        raw.get("id"), raw.get("note_id"), raw.get("noteId"), raw.get("xsec_token_id"),
    )
    if not note_id and note_url:
        extracted = _extract_note_id(note_url)
        if extracted != note_url:
            note_id = extracted

    result = {
        "id": note_id,
        "title": _first_text(raw.get("title"), raw.get("display_title"), raw.get("note_title")),
        "author": _first_text(
            user.get("nickname"), user.get("name"), user.get("nick_name"),
            user.get("nick"), user.get("nickName"), user.get("user_name"), user.get("username"),
        ),
        "likes": _first_int(
            raw.get("likes"), raw.get("liked_count"), raw.get("like_count"),
            raw.get("like_num"), raw.get("likedCount"), raw.get("likesCount"),
            interact.get("liked_count"), interact.get("likedCount"),
        ),
        "collected": _first_int(
            raw.get("collected"), raw.get("collects"), raw.get("collected_count"),
            raw.get("fav_count"), raw.get("favorite_count"), raw.get("collectedCount"),
            raw.get("favoriteCount"), raw.get("favCount"),
            interact.get("collected_count"), interact.get("collectedCount"),
        ),
        "comments_count": _first_int(
            raw.get("comments_count"), raw.get("comments"), raw.get("comment_count"),
            raw.get("comments_num"), raw.get("commentsCount"), raw.get("commentCount"),
            interact.get("comment_count"), interact.get("commentCount"),
        ),
    }

    if note_url:
        result["url"] = note_url
    published_at = _first_text(raw.get("published_at"), raw.get("publishedAt"), raw.get("time"))
    if published_at:
        result["published_at"] = published_at

    content = _first_text(
        raw.get("content"), raw.get("desc"), raw.get("description"), raw.get("text"),
        raw.get("desc_text"), note.get("desc"), data.get("desc"),
    )
    if content:
        result["content"] = content[:1000]
    if tags:
        result["tags"] = list(dict.fromkeys(tags))
    if images:
        result["images"] = images

    return {
        key: value
        for key, value in result.items()
        if key in ("id", "title") or value not in ("", [], None)
    }


def _clean_comment(raw: dict) -> dict:
    if not isinstance(raw, dict):
        raw = {}
    user = raw.get("user") or raw.get("author") or raw.get("user_info") or {}
    if not isinstance(user, dict):
        user = {"name": str(user)}
    result = {
        "id": _first_text(raw.get("id"), raw.get("comment_id"), raw.get("commentId"), raw.get("cid")),
        "user": _first_text(user.get("nickname"), user.get("name"), user.get("nick_name"), user.get("nick")),
        "content": _first_text(
            raw.get("content"), raw.get("text"), raw.get("comment_content"),
            raw.get("commentContent"), raw.get("desc"),
        )[:500],
        "likes": _first_int(
            raw.get("likes"), raw.get("like_count"), raw.get("liked_count"),
            raw.get("likeCount"), raw.get("likedCount"),
        ),
    }
    time_text = _first_text(raw.get("time"), raw.get("create_time"), raw.get("createTime"))
    if time_text:
        result["time"] = time_text
    if raw.get("is_reply"):
        result["is_reply"] = True
    reply_to = _first_text(raw.get("reply_to"), raw.get("replyTo"))
    if reply_to:
        result["reply_to"] = reply_to
    return {key: value for key, value in result.items() if key == "id" or value not in ("", [], None)}


# ───────────────────────── Backend Checks ─────────────────────────

def _check_primary_backend() -> bool:
    return check_opencli()


# ───────────────────────── Tool Implementations ─────────────────────────

def xiaohongshu_search(args: dict):
    _, error = MCP.require_backend()
    if error:
        return error

    query = str(args.get("query", "")).strip()
    count = normalize_int(args.get("count"), 5, minimum=1, maximum=50)
    try:
        data = run_opencli_json(
            ["xiaohongshu", "search", query, "--limit", str(count), "-f", "json"]
        )
        return [_clean_note(item) for item in unwrap_items(data, ("results", "data", "items", "notes", "list"))[:count]]
    except Exception as exc:
        return MCP.handle_opencli_error(exc)


def xiaohongshu_note(args: dict):
    _, error = MCP.require_backend()
    if error:
        return error

    raw_target = str(args.get("url_or_id", "")).strip()
    target = _normalize_note_target(raw_target)
    fallback_url = raw_target if re.match(r"^https?://", raw_target, re.I) else ""
    try:
        data = run_opencli_json(["xiaohongshu", "note", target, "-f", "json"])
        normalized = kv_rows_to_dict(data)
        if isinstance(normalized, dict):
            return _clean_note(normalized, fallback_url=fallback_url)
        items = unwrap_items(normalized, ("data", "items", "notes", "list"))
        return _clean_note(items[0] if items else {}, fallback_url=fallback_url)
    except Exception as exc:
        return MCP.handle_opencli_error(exc)


def xiaohongshu_comments(args: dict):
    _, error = MCP.require_backend()
    if error:
        return error

    target = _normalize_note_target(args.get("note_id", ""))
    limit = normalize_int(args.get("limit"), 20, minimum=1, maximum=50)
    try:
        data = run_opencli_json(
            ["xiaohongshu", "comments", target, "--limit", str(limit), "-f", "json"]
        )
        return [_clean_comment(item) for item in unwrap_items(data, ("comments", "data", "items", "list"))[:limit]]
    except Exception as exc:
        return MCP.handle_opencli_error(exc)


# ───────────────────────── Tool Registry ─────────────────────────

TOOLS = [
    make_tool(
        "xiaohongshu_search",
        "搜索小红书笔记",
        {
            "query": {"type": "string", "description": "搜索关键词"},
            "count": {"type": "number", "default": 5, "description": "返回数量"},
        },
        ["query"],
    ),
    make_tool(
        "xiaohongshu_note",
        "获取小红书笔记详情（标题/正文/作者/互动数据）",
        {
            "url_or_id": {
                "type": "string",
                "description": "笔记完整 URL（推荐，含 xsec_token）或笔记 ID",
            }
        },
        ["url_or_id"],
    ),
    make_tool(
        "xiaohongshu_comments",
        "获取小红书笔记评论",
        {
            "note_id": {
                "type": "string",
                "description": "笔记完整 URL（推荐，含 xsec_token）或笔记 ID",
            },
            "limit": {"type": "number", "default": 20, "description": "返回评论数量"},
        },
        ["note_id"],
    ),
]

TOOL_HANDLERS = {
    "xiaohongshu_search": xiaohongshu_search,
    "xiaohongshu_note": xiaohongshu_note,
    "xiaohongshu_comments": xiaohongshu_comments,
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
