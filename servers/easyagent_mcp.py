#!/usr/bin/env python3
"""
EasyAgent shared MCP runtime.

This module is stdlib-only and intentionally small. Each platform MCP remains
an independent process, while common protocol, doctor, OpenCLI, and fallback
behavior live here so product servers keep the same shape.
"""

import json
import os
import shutil
import subprocess
import sys
import time


OPENCLI_CMD = "opencli.cmd" if sys.platform == "win32" else "opencli"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
DEFAULT_OPENCLI_TIMEOUT = 30
_SUBPROCESS_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0

_OPENCLI_CACHE = {"timestamp": 0.0, "status": False}


def _default_opencli_timeout() -> int:
    raw = os.environ.get("EASYAGENT_OPENCLI_TIMEOUT", "").strip()
    if raw:
        try:
            value = int(raw)
            if value >= 1:
                return value
        except ValueError:
            pass
    return DEFAULT_OPENCLI_TIMEOUT


def _resolve_opencli_cmd() -> str | None:
    if sys.platform == "win32":
        return shutil.which("opencli.cmd") or shutil.which("opencli")
    return shutil.which(OPENCLI_CMD) or shutil.which("opencli")


def invalidate_opencli_cache() -> None:
    _OPENCLI_CACHE["timestamp"] = 0.0
    _OPENCLI_CACHE["status"] = False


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


def _parse_daemon_status(stdout: str) -> str:
    """Parse `opencli daemon status` output without false-positive substring matches."""
    daemon_running = False
    for raw_line in stdout.splitlines():
        line = raw_line.strip().lower()
        if not line:
            continue
        if "daemon: not running" in line:
            return "not_running"
        if line.startswith("daemon:"):
            daemon_running = True
        if line.startswith("extension:"):
            value = line.split(":", 1)[1].strip()
            if value.startswith("connected"):
                return "running_connected"
            return "running_disconnected"
    return "running_disconnected" if daemon_running else "unknown"


def _parse_doctor_output(stdout: str, returncode: int) -> bool:
    """Parse `opencli doctor` output to confirm both extension and live bridge health."""
    ext_connected = False
    conn_connected = False
    for raw_line in stdout.splitlines():
        line = raw_line.strip().lower()
        if not line:
            continue
        if line.startswith("[fail]") or line.startswith("[error]"):
            return False
        if "extension:" in line:
            value = line.split("extension:", 1)[1].strip()
            if value.startswith("connected"):
                ext_connected = True
            else:
                return False
        if "connectivity:" in line:
            value = line.split("connectivity:", 1)[1].strip()
            if value.startswith("connected"):
                conn_connected = True
            else:
                return False
    return ext_connected and (conn_connected or returncode == 0)


def check_opencli(
    timeout: float = 3.0,
    cache_ttl: float = 60.0,
    *,
    fail_cache_ttl: float = 5.0,
    auto_start: bool = True,
    doctor_timeout: float = 18.0,
    force: bool = False,
) -> bool:
    """Check OpenCLI daemon + browser extension; auto-start daemon via `opencli doctor` if idle."""
    now = time.time()
    if not force and _OPENCLI_CACHE["timestamp"] > 0.0:
        ttl = cache_ttl if _OPENCLI_CACHE["status"] else fail_cache_ttl
        if now - _OPENCLI_CACHE["timestamp"] < ttl:
            return _OPENCLI_CACHE["status"]

    cmd = _resolve_opencli_cmd()
    if not cmd:
        _OPENCLI_CACHE["timestamp"] = now
        _OPENCLI_CACHE["status"] = False
        return False

    try:
        result = subprocess.run(
            [cmd, "daemon", "status"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=_SUBPROCESS_FLAGS,
        )
        state = _parse_daemon_status(result.stdout)
        if state == "running_connected":
            is_connected = True
        elif state == "running_disconnected":
            is_connected = False
        elif auto_start:
            doc = subprocess.run(
                [cmd, "doctor"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=doctor_timeout,
                creationflags=_SUBPROCESS_FLAGS,
            )
            is_connected = _parse_doctor_output(doc.stdout, doc.returncode)
        else:
            is_connected = False

        _OPENCLI_CACHE["timestamp"] = time.time()
        _OPENCLI_CACHE["status"] = is_connected
        return is_connected
    except Exception:
        _OPENCLI_CACHE["timestamp"] = time.time()
        _OPENCLI_CACHE["status"] = False
        return False


def run_opencli(args: list[str], timeout: int | None = None) -> subprocess.CompletedProcess:
    cmd = _resolve_opencli_cmd() or OPENCLI_CMD
    effective_timeout = _default_opencli_timeout() if timeout is None else timeout
    return subprocess.run(
        [cmd, *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=effective_timeout,
        creationflags=_SUBPROCESS_FLAGS,
    )


def run_opencli_text(args: list[str], timeout: int | None = None) -> str:
    result = run_opencli(args, timeout=timeout)
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip() or "unknown error"
        raise RuntimeError(detail)
    return result.stdout.strip()


def run_opencli_json(args: list[str], timeout: int | None = None):
    text = run_opencli_text(args, timeout=timeout)
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        for open_ch, close_ch in (("[", "]"), ("{", "}")):
            start = text.find(open_ch)
            end = text.rfind(close_ch)
            if start != -1 and end > start:
                try:
                    return json.loads(text[start : end + 1])
                except json.JSONDecodeError:
                    continue
        raise


def kv_rows_to_dict(data):
    """Convert OpenCLI `[{field, value}, ...]` KV tables into a plain dict."""
    if (
        isinstance(data, list)
        and data
        and all(isinstance(item, dict) and "field" in item and "value" in item for item in data)
    ):
        return {str(item["field"]): item.get("value", "") for item in data}
    return data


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
                "OpenCLI=true 仅表示 daemon/浏览器扩展（Chrome/Edge 等 Chromium 浏览器）已连接；"
                "平台登录态由业务调用失败后的 _no_backend_hint() 约束模型处理。"
            )
        return "A 类优先检测公开 API；OpenCLI 只作为自动降级通道。"

    def doctor(self) -> dict:
        invalidate_opencli_cache()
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

    def handle_opencli_error(self, exc: Exception) -> dict:
        """Map OpenCLI runtime errors to the appropriate fallback hint."""
        if isinstance(exc, subprocess.TimeoutExpired):
            return {"error": self.no_backend_hint("timeout")}
        if isinstance(exc, FileNotFoundError):
            invalidate_opencli_cache()
            return {"error": self.no_backend_hint("no_backend")}
        detail = str(exc).lower()
        connectivity_markers = (
            "daemon",
            "extension not connected",
            "browser bridge",
            "profile-required",
            "profile-disconnected",
            "not running",
        )
        if any(marker in detail for marker in connectivity_markers):
            invalidate_opencli_cache()
            return {"error": self.no_backend_hint("no_backend")}
        return {"error": self.no_backend_hint("cookie")}

    def no_backend_hint(self, reason: str = "no_backend") -> str:
        if reason == "cookie":
            cause = f"{self.platform_desc} 登录状态已过期或被拦截"
        elif reason == "timeout":
            cause = f"OpenCLI 请求超时，{self.platform_desc} 暂时无法读取"
        elif self.server_class == "A":
            cause = f"{self.platform_desc} 公开 API 暂时不可用（可能被限流或网络异常）"
        elif check_opencli(auto_start=False):
            cause = f"{self.platform_desc} 登录 Cookie 已过期或被拦截"
        else:
            cause = f"OpenCLI 连接异常，{self.platform_desc} 无法读取"

        if self.server_class == "A" and reason != "cookie":
            action = "将结果正常输出给用户即可。可以在末尾告知用户安装 OpenCLI 可作为备选方案。"
        else:
            action = "将结果正常输出给用户，并告知用户该平台登录状态或 OpenCLI 连接需要检查。"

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
