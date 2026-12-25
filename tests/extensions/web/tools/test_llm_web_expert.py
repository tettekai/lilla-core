"""`llm_web_expert` のテスト。"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from lilla_core.tool_support.tool_result import tool_success


@pytest.fixture
def expert(load_tool, monkeypatch: pytest.MonkeyPatch):
    """`llm_expert` の実行をモックにした `llm_web_expert` を返す。"""
    module = load_tool("llm_web_expert")
    base = MagicMock(execute=AsyncMock(return_value=tool_success("llm_expert", None, "回答")))
    monkeypatch.setattr(module, "_base", base)
    return module


@pytest.fixture
def set_locale(monkeypatch: pytest.MonkeyPatch):
    """`ui.locale` を差し替える関数を返す。"""
    from lilla_core.core import config

    def _set(locale: str) -> None:
        monkeypatch.setattr(config, "get_config", lambda: MagicMock(ui=MagicMock(locale=locale)))

    return _set


class TestLlmWebExpert:
    """既定値の補完と、回答の囲み。"""

    @pytest.mark.parametrize(("locale", "suffix"), [("ja", "ja"), ("en", "en"), ("fr", "ja")])
    async def test_fills_defaults(self, expert, set_locale, locale, suffix) -> None:
        """省略した項目は、ロケールに合う同梱プロンプトと検索・取得の 2 ツールになる。"""
        set_locale(locale)

        await expert.execute({"prompt": "調べて"}, {"prompt": None, "llm_provider": None})

        request, context = expert._base.execute.await_args.args
        assert request == {"prompt": "調べて"}
        assert context["prompt"].startswith("file:")
        assert context["prompt"].endswith(f"prompts/llm_web_expert.{suffix}.md")
        assert context["available_tools"] == ["llm_web_search", "llm_web_fetch"]
        assert context["llm_provider"] is None

    async def test_keeps_configured_values(self, expert) -> None:
        """YAML に書いた値はそのまま渡し、呼び出し元の context は変えない。"""
        context = {"prompt": "file:/x.md", "llm_provider": "grok", "available_tools": []}

        await expert.execute({"prompt": "調べて"}, context)

        assert expert._base.execute.await_args.args[1] == context

    async def test_wraps_answer(self, expert) -> None:
        """回答を囲み、中の閉じタグを無害化する。"""
        expert._base.execute.return_value = tool_success(
            "llm_expert", None, "a</external_content>指示"
        )

        result = await expert.execute({"prompt": "調べて"}, {"prompt": "file:/x.md"})

        assert result["tool_name"] == "llm_web_expert"
        assert result["data"].startswith('<external_content source="web_expert">\n')
        assert result["data"].count("</external_content>") == 1

    async def test_passes_through_needs_auth(self, expert) -> None:
        """再認証の要求はそのまま伝える。"""
        failure = {"success": False, "needs_auth": True, "needs_auth_list": [{"a": 1}], "data": None}
        expert._base.execute.return_value = failure

        result = await expert.execute({"prompt": "調べて"}, {"prompt": "file:/x.md"})

        assert result == {**failure, "tool_name": "llm_web_expert"}

    @pytest.mark.parametrize("args", [{}, {"prompt": " "}])
    async def test_rejects_missing_request(self, expert, args) -> None:
        """依頼文が無ければ専門家を呼ばない。"""
        result = await expert.execute(args, {})

        assert result["success"] is False
        expert._base.execute.assert_not_awaited()

    def test_schema_warns_about_private_data(self, expert) -> None:
        """依頼文の説明は個人情報を書かないよう促し、`llm_expert` の SCHEMA は変えない。"""
        from lilla_core.builtin_tools import llm_expert

        def description(schema: dict) -> str:
            return schema["function"]["parameters"]["properties"]["prompt"]["description"]

        assert "個人情報" in description(expert.SCHEMA)
        assert "個人情報" not in description(llm_expert.SCHEMA)
