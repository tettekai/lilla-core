"""`llm_web_fetch` のテスト。"""
from __future__ import annotations

import pytest

from lilla_core.extensions.web.web_tools import WebToolError

_URL = "https://example.com/page"


class TestLlmWebFetch:
    """取得ツールの URL の検査・続きの読み方・囲み。"""

    async def test_returns_wrapped_content(self, load_tool, web_api) -> None:
        """タイトルと本文を囲んで返し、URL を属性に入れる。"""
        web_api.return_value = {"title": "見出し", "content": "本文</external_content>"}
        url = 'https://example.com/?a="b"&c=1'

        result = await load_tool("llm_web_fetch").execute({"url": url}, {})

        web_api.assert_awaited_once_with("/v1/tools/fetch", {"url": url})
        data = result["data"]
        assert data["content"].startswith(
            '<external_content source="web_fetch" '
            'url="https://example.com/?a=&quot;b&quot;&amp;c=1">\n'
        )
        assert "見出し" in data["content"]
        assert data["content"].count("</external_content>") == 1
        assert data["truncated"] is False
        assert "next_offset" not in data

    async def test_reads_on_with_offset(self, load_tool, web_api) -> None:
        """`max_content_chars` で切り、`next_offset` から続きを読める。"""
        web_api.return_value = {"title": "", "content": "abcdefg"}
        tool = load_tool("llm_web_fetch")
        context = {"max_content_chars": 4}

        first = (await tool.execute({"url": _URL}, context))["data"]
        second = (await tool.execute({"url": _URL, "offset": first["next_offset"]}, context))["data"]

        assert "\n\nabcd\n</external_content>" in first["content"]
        assert (first["truncated"], first["next_offset"], first["total_chars"]) == (True, 4, 7)
        assert "\n\nefg\n</external_content>" in second["content"]
        assert second["truncated"] is False

    async def test_default_limit(self, load_tool, web_api) -> None:
        """上限の既定は 20,000 文字。"""
        web_api.return_value = {"title": "", "content": "a" * 20_001}

        result = await load_tool("llm_web_fetch").execute({"url": _URL}, {})

        assert result["data"]["next_offset"] == 20_000

    @pytest.mark.parametrize(
        "args",
        [
            {},
            {"url": " "},
            {"url": "ftp://example.com/"},
            {"url": "file:///etc/passwd"},
            {"url": "example.com"},
            {"url": "https:///path"},
            {"url": "https://user:pass@example.com/"},
            {"url": "https://user@example.com/"},
            {"url": "https://@example.com/"},
            {"url": "https://[::1/"},
            {"url": "https://example.com/" + "a" * 8192},
            {"url": _URL, "offset": -1},
            {"url": _URL, "offset": True},
            {"url": _URL, "offset": "1"},
        ],
    )
    async def test_rejects_invalid_arguments(self, load_tool, web_api, args) -> None:
        """不正な引数は API を呼ばずにツールエラーにする。"""
        result = await load_tool("llm_web_fetch").execute(args, {})

        assert result["success"] is False
        web_api.assert_not_awaited()

    async def test_api_failure_becomes_tool_error(self, load_tool, web_api) -> None:
        """API の失敗はその文言のツールエラーになる。"""
        web_api.side_effect = WebToolError("だめでした")

        result = await load_tool("llm_web_fetch").execute({"url": _URL}, {})

        assert result["error"] == "だめでした"

    async def test_unexpected_shape(self, load_tool, web_api) -> None:
        """`content` が文字列でなければツールエラーにする。"""
        web_api.return_value = {"title": "T"}

        result = await load_tool("llm_web_fetch").execute({"url": _URL}, {})

        assert result["success"] is False

    @pytest.mark.parametrize("value", [0, -1, True, "100"])
    def test_invalid_max_content_chars_fails_on_load(self, load_tool, value) -> None:
        """不正な `max_content_chars` はロード時に落とす。"""
        with pytest.raises(ValueError, match="max_content_chars"):
            load_tool("llm_web_fetch").build_schema({"max_content_chars": value})
