#!/usr/bin/env python3
"""
EasyAgent SocialMedia MCP template.

Copy this file into `servers/new_platform_mcp.py`, then edit the metadata,
cleaning functions, backend checks, tool implementations, and tool registry.

The four product MCPs use the same structure:
  1. Platform Metadata
  2. Data Cleaning
  3. Backend Checks
  4. Tool Implementations
  5. Tool Registry
  6. MCP App
"""

try:
    from easyagent_mcp import (
        EasyAgentMCP,
        check_opencli,
        make_tool,
        normalize_int,
        run_opencli_json,
        unwrap_items,
    )
except ModuleNotFoundError:
    import sys
    from pathlib import Path

    sys.path.append(str(Path(__file__).resolve().parents[1] / "servers"))
    from easyagent_mcp import (
        EasyAgentMCP,
        check_opencli,
        make_tool,
        normalize_int,
        run_opencli_json,
        unwrap_items,
    )


# ───────────────────────── Platform Metadata ─────────────────────────

SERVER_NAME = "platform-mcp"
SERVER_VERSION = "0.1.0"
PLATFORM_DESC = "平台中文名"
SEARCH_DOMAIN = "example.com"
CLASS = "B"      # A=零配置/公开 API, B=需登录态/OpenCLI
CLEAN = False    # False=透传, True=清洗/提取
PUBLIC_API_BACKEND = "api (零依赖)"
BACKENDS = ["opencli"] if CLASS == "B" else [PUBLIC_API_BACKEND, "opencli"]


# ───────────────────────── Data Cleaning ─────────────────────────

def _clean_item(raw: dict) -> dict:
    """按平台返回结构提取稳定字段。透传平台可直接 return raw。"""
    if not isinstance(raw, dict):
        return {}
    return raw


def _clean_items(data) -> list:
    """把平台返回包装层拆成列表，再逐条清洗。"""
    return [_clean_item(item) for item in unwrap_items(data, ("data", "items", "results", "list"))]


# ───────────────────────── Backend Checks ─────────────────────────

def _check_public_api() -> bool:
    """A 类平台实现真实公开 API 探测；B 类可保留 False。"""
    return False


def _check_primary_backend() -> bool:
    """B 类平台通常只需要 OpenCLI 通道探测。"""
    return check_opencli()


# ───────────────────────── Tool Implementations ─────────────────────────

def platform_search(args: dict):
    query = str(args.get("query", "")).strip()
    count = normalize_int(args.get("count"), 5, minimum=1, maximum=50)

    if CLASS == "A" and _check_public_api():
        # TODO: replace with public API call and return _clean_items(data)[:count].
        pass

    _, error = MCP.require_backend()
    if error:
        return error

    try:
        data = run_opencli_json(["platform", "search", query, "--limit", str(count), "-f", "json"])
        return _clean_items(data)[:count]
    except Exception:
        return {"error": MCP.no_backend_hint("cookie")}


# ───────────────────────── Tool Registry ─────────────────────────

TOOLS = [
    make_tool(
        "platform_search",
        f"搜索 {PLATFORM_DESC} 内容",
        {
            "query": {"type": "string", "description": "搜索关键词"},
            "count": {"type": "number", "default": 5, "description": "返回数量"},
        },
        ["query"],
    ),
]

TOOL_HANDLERS = {
    "platform_search": platform_search,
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
    check_funcs={PUBLIC_API_BACKEND: _check_public_api, "opencli": _check_primary_backend},
    tools=TOOLS,
    handlers=TOOL_HANDLERS,
)


def main():
    MCP.run()


if __name__ == "__main__":
    main()
