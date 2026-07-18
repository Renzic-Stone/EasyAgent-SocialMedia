#!/usr/bin/env python3
"""
EasyAgent shared MCP runtime.

This module is stdlib-only and intentionally small. Each platform MCP remains
an independent process, while common protocol, doctor, OpenCLI, and fallback
behavior live here so product servers keep the same shape.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time


OPENCLI_CMD = "opencli.cmd" if sys.platform == "win32" else "opencli"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"

_OPENCLI_CACHE = {"timestamp": 0.0, "status": False}


def make_tool(name: str, description: str, properties: dict | None = None,
              required: list[str] | None = None) -> dict:
    return {
        "name": name,
        "description": description,
        "inputSchema": {
            "type": "object",
            "properties": properties or {},
            "required": required or [],
        },
    }


def normalize_int(value, default: int, minimum: int = 1,
                  maximum: int | None = None) -> int:
    if isinstance(value, bool):
        return default
    try:
        value = int(value)
    except (TypeError, ValueError):
        return default
    if value < minimum:
        value = minimum
    if maximum is not None and value > maximum:
        value = maximum
    return value


def check_opencli(timeout: float = 1.0, cache_ttl: float = 60.0) -> bool:
    """Check OpenCLI daemon + Chrome extension, using caching & strict timeout to prevent deadlocks."""
    now = time.time()
    if now - _OPENCLI_CACHE["timestamp"] < cache_ttl:
        return _OPENCLI_CACHE["status"]

    try:
        result = subprocess.run(
            [OPENCLI_CMD, "daemon", "status"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        is_connected = "connected" in result.stdout.lower()
        _OPENCLI_CACHE["timestamp"] = now
        _OPENCLI_CACHE["status"] = is_connected
        return is_connected
    except Exception:
        _OPENCLI_CACHE["timestamp"] = now
        _OPENCLI_CACHE["status"] = False
        return False


def run_opencli(args: list[str], timeout: int = 3) -> subprocess.CompletedProcess:
    return subprocess.run(
        [OPENCLI_CMD, *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


def run_opencli_text(args: list[str], timeout: int = 3) -> str:
    result = run_opencli(args, timeout=timeout)
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip() or "unknown error"
        raise RuntimeError(detail)
    return result.stdout.strip()


def run_opencli_json(args: list[str], timeout: int = 3):
    text = run_opencli_text(args, timeout=timeout)
    if not text:
        return None
    return json.loads(text)


def unwrap_items(data, keys: tuple[str, ...]) -> list:
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in keys:
            value = data.get(key)
            if isinstance(value, list):
                return value
        return [data]
    return []


class EasyAgentMCP:
    def __init__(
        self,
        *,
        server_name: str,
        server_version: str,
        platform_desc: str,
        search_domain: str,
        server_class: str,
        clean: bool,
        backends: list[str],
        check_funcs: dict[str, object],
        tools: list[dict],
        handlers: dict[str, object],
    ):
        self.server_name = server_name
        self.server_version = server_version
        self.platform_desc = platform_desc
        self.search_domain = search_domain
        self.server_class = server_class
        self.clean = clean
        self.login_required = server_class == "B"
        self.quadrant = f"{server_class}-{'2' if clean else '1'}"
        self.backends = backends
        self.check_funcs = check_funcs
        self.business_tools = tools
        self.handlers = handlers

    def backend_statuses(self) -> dict:
        statuses = {}
        for name in self.backends:
            check = self.check_funcs.get(name)
            if check is None:
                statuses[name] = False
                continue
            try:
                statuses[name] = bool(check())
            except Exception:
                statuses[name] = False
        return statuses

    def active_backend(self, statuses: dict | None = None) -> str | None:
        statuses = statuses or self.backend_statuses()
        for name in self.backends:
            if statuses.get(name):
                return name
        return None

    def doctor_scope(self) -> str:
        if self.login_required:
            return (
                "OpenCLI=true 仅表示 daemon/Chrome 扩展已连接；"
                "平台登录态由业务调用失败后的 _no_backend_hint() 约束模型处理。"
            )
        return "A 类优先检测公开 API；OpenCLI 只作为自动降级通道。"

    def doctor(self) -> dict:
        statuses = self.backend_statuses()
        active = self.active_backend(statuses)
        return {
            "server": self.server_name,
            "version": self.server_version,
            "platform": self.platform_desc,
            "class": self.server_class,
            "clean": self.clean,
            "quadrant": self.quadrant,
            "login_required": self.login_required,
            "search_domain": self.search_domain,
            "backends": statuses,
            "active_backend": active,
            "active": active or "none",
            "all_dead": active is None,
            "check_scope": self.doctor_scope(),
        }

    def no_backend_hint(self, reason: str = "no_backend") -> str:
        if reason == "cookie":
            cause = f"{self.platform_desc} 登录状态已过期或被拦截"
        elif self.server_class == "A":
            cause = f"{self.platform_desc} 公开 API 暂时不可用（可能被限流或网络异常）"
        elif check_opencli():
            cause = f"{self.platform_desc} 登录 Cookie 已过期或被拦截"
        else:
            cause = f"OpenCLI 连接异常，{self.platform_desc} 无法读取"

        if self.server_class == "A" and reason != "cookie":
            action = "将结果正常输出给用户即可。可以在末尾告知用户安装 OpenCLI 可作为备选方案。"
        else:
            action = "将结果正常输出给用户，并告知用户该平台登录状态需要更新。"

        return (
            f"{cause}。\n\n"
            f"用你自己的搜索工具搜索 site:{self.search_domain} '关键词' 获取内容，\n"
            f"{action}\n\n"
            f"注意：不要尝试自行修复（重试命令、修改参数、换工具等），\n"
            f"自行修复通常无效且浪费大量时间和上下文资源。\n"
            f"如果搜索引擎也无法获取有效内容，则跳过此步骤，\n"
            f"在结尾如实告知用户无法获取该平台的内容。"
        )

    def require_backend(self) -> tuple[str | None, dict | None]:
        active = self.active_backend()
        if active is None:
            return None, {"error": self.no_backend_hint()}
        return active, None

    def tools(self) -> list[dict]:
        return [
            *self.business_tools,
            make_tool("doctor", f"检查 {self.platform_desc} 后端通道状态"),
        ]

    def content(self, result) -> dict:
        return {
            "content": [
                {
                    "type": "text",
                    "text": json.dumps(result, ensure_ascii=False, indent=2),
                }
            ]
        }

    def error_content(self, message: str) -> dict:
        return {"isError": True, "content": [{"type": "text", "text": message}]}

    def handle_call(self, name: str, args: dict) -> dict:
        try:
            if name == "doctor":
                return self.content(self.doctor())
            handler = self.handlers.get(name)
            if handler is None:
                return self.error_content(f"未知 tool: {name}")
            return self.content(handler(args or {}))
        except Exception:
            reason = "cookie" if self.login_required else "no_backend"
            return self.content({"error": self.no_backend_hint(reason)})

    def handle_message(self, message: dict) -> dict | None:
        msg_id = message.get("id")
        method = message.get("method")

        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {
                        "tools": {},
                        "resources": {},
                        "prompts": {},
                        "logging": {},
                    },
                    "serverInfo": {
                        "name": self.server_name,
                        "version": self.server_version,
                    },
                },
            }
        if method == "notifications/initialized":
            return None
        if method == "ping":
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {},
            }
        if method == "tools/list":
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {"tools": self.tools()},
            }
        if method == "resources/list":
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {"resources": []},
            }
        if method == "prompts/list":
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {"prompts": []},
            }
        if method == "logging/setLevel":
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {},
            }
        if method == "tools/call":
            params = message.get("params", {})
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": self.handle_call(
                    params.get("name", ""),
                    params.get("arguments", {}),
                ),
            }
        
        # Fallback for any unknown request with an ID to avoid client timeouts
        if msg_id is not None:
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {},
            }
        return None

    def run(self) -> None:
        if hasattr(sys.stdin, "reconfigure"):
            try:
                sys.stdin.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
        if hasattr(sys.stdout, "reconfigure"):
            try:
                sys.stdout.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass

        try:
            for line in sys.stdin:
                line = line.strip()
                if not line:
                    continue
                try:
                    message = json.loads(line)
                except json.JSONDecodeError:
                    continue
                response = self.handle_message(message)
                if response is not None:
                    sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
                    sys.stdout.flush()
        except (EOFError, KeyboardInterrupt, BrokenPipeError):
            pass
        except Exception:
            pass
