#!/usr/bin/env python3
"""Unit tests for EasyAgent-SocialMedia MCP runtime and platform adapters."""

import subprocess
import sys
import unittest
import warnings
from pathlib import Path
from unittest import mock

SERVERS_DIR = Path(__file__).resolve().parents[1] / "servers"
if str(SERVERS_DIR) not in sys.path:
    sys.path.insert(0, str(SERVERS_DIR))

import bilibili_mcp
import easyagent_mcp
import reddit_mcp
import x_mcp
import xiaohongshu_mcp


class TestEasyAgentRuntime(unittest.TestCase):
    def setUp(self):
        easyagent_mcp.invalidate_opencli_cache()

    def test_parse_daemon_status_distinguishes_connected_and_disconnected(self):
        self.assertEqual(
            easyagent_mcp._parse_daemon_status("Daemon: not running\n"),
            "not_running",
        )
        self.assertEqual(
            easyagent_mcp._parse_daemon_status(
                "Daemon: running (PID 123)\nExtension: connected (v1.0.27)\n"
            ),
            "running_connected",
        )
        # Regression: "disconnected" contains substring "connected"
        self.assertEqual(
            easyagent_mcp._parse_daemon_status(
                "Daemon: running (PID 123)\nExtension: disconnected\n"
            ),
            "running_disconnected",
        )
        self.assertEqual(
            easyagent_mcp._parse_daemon_status(
                "Daemon: running (PID 123)\n"
                "Extension: 2 profiles connected, none selected — run `opencli profile use <name>`\n"
            ),
            "running_disconnected",
        )
        self.assertEqual(
            easyagent_mcp._parse_daemon_status(
                "Daemon: running (PID 123)\n"
                "Extension: requested profile not connected — run `opencli profile use <name>`\n"
            ),
            "running_disconnected",
        )

    def test_parse_doctor_output(self):
        ok_output = (
            "opencli v1.8.6 doctor (node v24.16.0)\n\n"
            "[OK] Daemon: running on port 19825 (v1.8.6)\n"
            "[OK] Extension: connected (v1.0.27)\n"
            "[OK] Connectivity: connected in 8.7s\n"
        )
        self.assertTrue(easyagent_mcp._parse_doctor_output(ok_output, 0))
        fail_output = (
            "[OK] Daemon: running on port 19825\n"
            "[FAIL] Extension: disconnected\n"
        )
        self.assertFalse(easyagent_mcp._parse_doctor_output(fail_output, 1))

    @mock.patch("easyagent_mcp._resolve_opencli_cmd", return_value="opencli.cmd")
    @mock.patch("easyagent_mcp.subprocess.run")
    def test_check_opencli_auto_starts_via_doctor_when_daemon_idle(self, mock_run, _mock_cmd):
        mock_run.side_effect = [
            subprocess.CompletedProcess(["opencli.cmd", "daemon", "status"], 0, "Daemon: not running\n", ""),
            subprocess.CompletedProcess(
                ["opencli.cmd", "doctor"],
                0,
                "[OK] Daemon: running\n[OK] Extension: connected (v1.0.27)\n[OK] Connectivity: connected in 5.0s\n",
                "",
            ),
        ]
        self.assertTrue(easyagent_mcp.check_opencli())
        self.assertEqual(mock_run.call_count, 2)
        self.assertEqual(mock_run.call_args_list[1].args[0], ["opencli.cmd", "doctor"])

        # Cached result should avoid re-spawning subprocesses
        self.assertTrue(easyagent_mcp.check_opencli())
        self.assertEqual(mock_run.call_count, 2)

    @mock.patch("easyagent_mcp._resolve_opencli_cmd", return_value="opencli.cmd")
    @mock.patch("easyagent_mcp.subprocess.run")
    def test_check_opencli_does_not_call_doctor_when_extension_disconnected(self, mock_run, _mock_cmd):
        mock_run.return_value = subprocess.CompletedProcess(
            ["opencli.cmd", "daemon", "status"],
            0,
            "Daemon: running (PID 99)\nExtension: disconnected\n",
            "",
        )
        self.assertFalse(easyagent_mcp.check_opencli())
        self.assertEqual(mock_run.call_count, 1)

    def test_kv_rows_to_dict(self):
        rows = [{"field": "title", "value": "Hello"}, {"field": "likes", "value": "42"}]
        self.assertEqual(easyagent_mcp.kv_rows_to_dict(rows), {"title": "Hello", "likes": "42"})
        non_kv = [{"id": "1", "title": "Hello"}]
        self.assertEqual(easyagent_mcp.kv_rows_to_dict(non_kv), non_kv)

    def test_run_opencli_json_extracts_payload_from_noisy_stdout(self):
        noisy = "notice: banner\n[{\"a\": 1}]\n"
        with mock.patch("easyagent_mcp.run_opencli_text", return_value=noisy):
            self.assertEqual(easyagent_mcp.run_opencli_json(["dummy"]), [{"a": 1}])

    def test_doctor_invalidates_opencli_cache(self):
        easyagent_mcp._OPENCLI_CACHE["timestamp"] = 9999999999.0
        easyagent_mcp._OPENCLI_CACHE["status"] = False
        called = []

        def fake_check():
            called.append(easyagent_mcp._OPENCLI_CACHE["timestamp"])
            return True

        app = easyagent_mcp.EasyAgentMCP(
            server_name="test-mcp",
            server_version="0.2.0",
            platform_desc="Test",
            search_domain="example.com",
            server_class="B",
            clean=False,
            backends=["opencli"],
            check_funcs={"opencli": fake_check},
            tools=[],
            handlers={},
        )
        res = app.doctor()
        self.assertEqual(called, [0.0])
        self.assertTrue(res["backends"]["opencli"])
        self.assertFalse(res["all_dead"])


class TestXMcp(unittest.TestCase):
    @mock.patch.object(x_mcp.MCP, "require_backend", return_value=("opencli", None))
    @mock.patch("x_mcp.run_opencli_text", return_value="- id: '1'")
    def test_twitter_commands_match_opencli_cli(self, mock_run, _mock_req):
        res_search = x_mcp.twitter_search({"query": "antigravity", "count": 3})
        self.assertEqual(res_search["format"], "yaml")
        mock_run.assert_called_with(["twitter", "search", "antigravity", "--limit", "3", "-f", "yaml"])

        x_mcp.twitter_tweet({"url": "https://x.com/shenfux/status/2126584874467508374?s=46"})
        mock_run.assert_called_with(["twitter", "thread", "2126584874467508374", "-f", "yaml"])

        x_mcp.twitter_user({"username": "@ShenfuX"})
        mock_run.assert_called_with(["twitter", "profile", "ShenfuX", "-f", "yaml"])


class TestBilibiliMcp(unittest.TestCase):
    def test_search_parses_result_groups_and_strips_html(self):
        payload = {
            "code": 0,
            "data": {
                "result": [
                    {"result_type": "tips", "data": []},
                    {
                        "result_type": "video",
                        "data": [
                            {
                                "title": '学 <em class="keyword">Python</em> &amp; AI',
                                "bvid": "BV1abc123",
                                "author": "Tester",
                                "play": 1000,
                                "video_review": 25,
                                "duration": "10:00",
                                "pic": "//i0.hdslb.com/test.jpg",
                            }
                        ],
                    },
                ]
            },
        }
        with mock.patch("bilibili_mcp._bili_api", return_value=payload):
            items = bilibili_mcp.bilibili_search({"query": "Python", "count": 5})
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["title"], "学 Python & AI")
        self.assertEqual(items[0]["bvid"], "BV1abc123")
        self.assertEqual(items[0]["pic"], "https://i0.hdslb.com/test.jpg")

    def test_video_fallback_converts_kv_rows(self):
        kv_rows = [
            {"field": "bvid", "value": "BV1abc123"},
            {"field": "title", "value": "Demo Video"},
        ]
        with (
            mock.patch("bilibili_mcp._bili_api", return_value={"code": -412}),
            mock.patch("bilibili_mcp.check_opencli", return_value=True),
            mock.patch("bilibili_mcp.run_opencli_json", return_value=kv_rows),
        ):
            detail = bilibili_mcp.bilibili_video({"bvid": "https://www.bilibili.com/video/BV1abc123"})
        self.assertEqual(detail, {"bvid": "BV1abc123", "title": "Demo Video"})


class TestXiaohongshuMcp(unittest.TestCase):
    @mock.patch.object(xiaohongshu_mcp.MCP, "require_backend", return_value=("opencli", None))
    @mock.patch("xiaohongshu_mcp.run_opencli_json")
    def test_search_preserves_xsec_url_and_parses_counts(self, mock_run, _mock_req):
        url = "https://www.xiaohongshu.com/explore/697f6c74000000001a02b3c4?xsec_token=abc123"
        mock_run.return_value = [
            {
                "rank": 1,
                "title": "实测笔记",
                "author": "作者A",
                "likes": "1.2万",
                "published_at": "2026-11-28",
                "url": url,
            }
        ]
        items = xiaohongshu_mcp.xiaohongshu_search({"query": "AI", "count": 3})
        mock_run.assert_called_with(["xiaohongshu", "search", "AI", "--limit", "3", "-f", "json"])
        self.assertEqual(items[0]["url"], url)
        self.assertEqual(items[0]["id"], "697f6c74000000001a02b3c4")
        self.assertEqual(items[0]["likes"], 12000)
        self.assertEqual(items[0]["published_at"], "2026-11-28")

    @mock.patch.object(xiaohongshu_mcp.MCP, "require_backend", return_value=("opencli", None))
    @mock.patch("xiaohongshu_mcp.run_opencli_json")
    def test_note_preserves_full_url_and_parses_kv_rows(self, mock_run, _mock_req):
        url = "https://www.xiaohongshu.com/explore/697f6c74000000001a02b3c4?xsec_token=secret"
        mock_run.return_value = [
            {"field": "title", "value": "标题"},
            {"field": "author", "value": "博主"},
            {"field": "content", "value": "正文内容"},
            {"field": "likes", "value": "256"},
            {"field": "collects", "value": "88"},
            {"field": "comments", "value": "19"},
            {"field": "tags", "value": "#AI, #效率"},
        ]
        note = xiaohongshu_mcp.xiaohongshu_note({"url_or_id": url})
        mock_run.assert_called_with(["xiaohongshu", "note", url, "-f", "json"])
        self.assertEqual(note["id"], "697f6c74000000001a02b3c4")
        self.assertEqual(note["url"], url)
        self.assertEqual(note["title"], "标题")
        self.assertEqual(note["content"], "正文内容")
        self.assertEqual(note["likes"], 256)
        self.assertEqual(note["collected"], 88)
        self.assertEqual(note["comments_count"], 19)
        self.assertEqual(note["tags"], ["#AI", "#效率"])


class TestRedditMcp(unittest.TestCase):
    @mock.patch.object(reddit_mcp.MCP, "require_backend", return_value=("opencli", None))
    @mock.patch("reddit_mcp.run_opencli_json")
    def test_hot_uses_subreddit_flag_and_reads_post_id(self, mock_run, _mock_req):
        mock_run.return_value = [
            {
                "postId": "1abc123",
                "title": "Hot post",
                "subreddit": "python",
                "author": "alice",
                "score": 99,
                "comments": 12,
                "url": "https://www.reddit.com/r/python/comments/1abc123/hot/",
                "created_utc": 1735689600,
            }
        ]
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            posts = reddit_mcp.reddit_hot({"subreddit": "r/python", "limit": 5})
        mock_run.assert_called_with(
            ["reddit", "hot", "--limit", "5", "-f", "json", "--subreddit", "python"]
        )
        self.assertEqual(posts[0]["id"], "1abc123")
        self.assertEqual(posts[0]["author"], "u/alice")
        self.assertEqual(posts[0]["created"], "2025-01-01")
        self.assertEqual([w for w in caught if issubclass(w.category, DeprecationWarning)], [])

    @mock.patch.object(reddit_mcp.MCP, "require_backend", return_value=("opencli", None))
    @mock.patch("reddit_mcp.run_opencli_json")
    def test_subreddit_uses_subreddit_subcommand_and_upvotes(self, mock_run, _mock_req):
        mock_run.return_value = [
            {
                "id": "xyz",
                "title": "Sub post",
                "subreddit": "LocalLLaMA",
                "author": "bob",
                "upvotes": 420,
                "comments": 30,
            }
        ]
        posts = reddit_mcp.reddit_subreddit({"name": "r/LocalLLaMA", "limit": 3})
        mock_run.assert_called_with(["reddit", "subreddit", "LocalLLaMA", "--limit", "3", "-f", "json"])
        self.assertEqual(posts[0]["score"], 420)

    @mock.patch.object(reddit_mcp.MCP, "require_backend", return_value=("opencli", None))
    @mock.patch("reddit_mcp.run_opencli_json")
    def test_post_keeps_body_and_comments_from_read_rows(self, mock_run, _mock_req):
        url = "https://www.reddit.com/r/python/comments/1abc123/demo/"
        mock_run.return_value = [
            {
                "type": "POST",
                "author": "op_user",
                "score": 150,
                "text": "Post Title\n\nPost body paragraph.",
                "preview_image_url": "https://i.redd.it/demo.png",
            },
            {
                "type": "L0",
                "author": "commenter1",
                "score": 45,
                "text": "Great point!",
            },
            {
                "type": "L1",
                "author": "commenter2",
                "score": 12,
                "text": "  > Agreed.",
            },
        ]
        post = reddit_mcp.reddit_post({"url": url})
        mock_run.assert_called_with(["reddit", "read", url, "-f", "json"])
        self.assertEqual(post["title"], "Post Title")
        self.assertEqual(post["selftext"], "Post body paragraph.")
        self.assertEqual(post["comments_count"], 2)
        self.assertEqual(post["comments"][0]["author"], "u/commenter1")
        self.assertEqual(post["comments"][1]["level"], "L1")


if __name__ == "__main__":
    unittest.main()
