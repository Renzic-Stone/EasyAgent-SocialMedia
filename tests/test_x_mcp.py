import importlib.util
import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch


MODULE_PATH = Path(__file__).parents[1] / "servers" / "x_mcp.py"
sys.path.insert(0, str(MODULE_PATH.parent))
SPEC = importlib.util.spec_from_file_location("x_mcp", MODULE_PATH)
assert SPEC is not None and SPEC.loader is not None
x_mcp = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(x_mcp)


class FakeResponse:
    def __init__(self, payload: dict):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def read(self, size: int = -1) -> bytes:
        return json.dumps(self.payload).encode("utf-8")


class OversizedResponse(FakeResponse):
    def read(self, size: int = -1) -> bytes:
        return b"x" * size


class XquikBackendTests(unittest.TestCase):
    def test_backend_requires_configured_key(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(x_mcp._check_xquik())
        with patch.dict(os.environ, {"XQUIK_API_KEY": "xq_test"}, clear=True):
            self.assertTrue(x_mcp._check_xquik())

    def test_search_uses_structured_xquik_response(self):
        payload = {"tweets": [{"id": "123", "text": "hello"}], "has_next_page": False, "next_cursor": ""}
        captured = {}

        def fake_urlopen(request, timeout):
            captured["request"] = request
            captured["timeout"] = timeout
            return FakeResponse(payload)

        with (
            patch.dict(os.environ, {"XQUIK_API_KEY": "xq_test"}, clear=True),
            patch.object(x_mcp.urllib.request, "urlopen", side_effect=fake_urlopen),
        ):
            result = x_mcp.twitter_search({"query": "agent tools", "count": 7})

        request = captured["request"]
        self.assertEqual(result, {"result": payload, "format": "json", "_backend": "xquik"})
        self.assertIn("q=agent+tools", request.full_url)
        self.assertIn("limit=7", request.full_url)
        self.assertEqual(request.get_header("X-api-key"), "xq_test")
        self.assertEqual(captured["timeout"], x_mcp.XQUIK_API_TIMEOUT)

    def test_tweet_and_user_paths_are_encoded(self):
        urls = []

        def fake_urlopen(request, timeout):
            urls.append(request.full_url)
            return FakeResponse({"ok": True})

        with (
            patch.dict(os.environ, {"XQUIK_API_KEY": "xq_test"}, clear=True),
            patch.object(x_mcp.urllib.request, "urlopen", side_effect=fake_urlopen),
        ):
            x_mcp.twitter_tweet({"url": "https://x.com/example/status/123?ref=home"})
            x_mcp.twitter_user({"username": "@name/test"})

        self.assertEqual(urls[0], "https://xquik.com/api/v1/x/tweets/123")
        self.assertEqual(urls[1], "https://xquik.com/api/v1/x/users/name%2Ftest")

    def test_backend_rejects_insecure_base_url(self):
        with (
            patch.dict(os.environ, {"XQUIK_API_KEY": "xq_test"}, clear=True),
            patch.object(x_mcp, "XQUIK_API_BASE", "http://example.com"),
        ):
            with self.assertRaisesRegex(RuntimeError, "HTTPS"):
                x_mcp._xquik_get("/api/v1/x/tweets/123")

    def test_backend_rejects_non_origin_base_url(self):
        with (
            patch.dict(os.environ, {"XQUIK_API_KEY": "xq_test"}, clear=True),
            patch.object(x_mcp, "XQUIK_API_BASE", "https://example.com/path"),
        ):
            with self.assertRaisesRegex(RuntimeError, "HTTPS"):
                x_mcp._xquik_get("/api/v1/x/tweets/123")

    def test_http_errors_do_not_expose_response_details(self):
        error = x_mcp.urllib.error.HTTPError(
            "https://xquik.com/api/v1/x/tweets/search",
            401,
            "Unauthorized",
            {},
            None,
        )
        with (
            patch.dict(os.environ, {"XQUIK_API_KEY": "xq_test"}, clear=True),
            patch.object(x_mcp.urllib.request, "urlopen", side_effect=error),
        ):
            with self.assertRaisesRegex(RuntimeError, r"HTTP 401$"):
                x_mcp._xquik_get("/api/v1/x/tweets/search")

    def test_search_rejects_blank_queries_before_backend_detection(self):
        with patch.object(x_mcp.MCP, "require_backend") as detect:
            result = x_mcp.twitter_search({"query": "   "})

        self.assertEqual(result, {"error": "请提供搜索关键词"})
        detect.assert_not_called()

    def test_response_size_is_bounded_before_json_parsing(self):
        with (
            patch.dict(os.environ, {"XQUIK_API_KEY": "xq_test"}, clear=True),
            patch.object(
                x_mcp.urllib.request,
                "urlopen",
                return_value=OversizedResponse({}),
            ),
        ):
            with self.assertRaisesRegex(RuntimeError, "2 MB"):
                x_mcp._xquik_get("/api/v1/x/tweets/search")


if __name__ == "__main__":
    unittest.main()
