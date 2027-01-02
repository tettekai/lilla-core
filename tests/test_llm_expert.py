"""builtin_tools/llm_expert.py のテスト。"""
from __future__ import annotations

import importlib
import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

_MODULE_NAME = "lilla_core.builtin_tools.llm_expert"
# ツールループの共通部品。差し替えた llm_client / llm_tool_loader を掴ませるため、
# llm_expert と一緒に読み直す
_TOOL_LOOP_MODULE = "lilla_core.services.tool_loop"


# ---------------------------------------------------------------------------
# フィクスチャ
# ---------------------------------------------------------------------------


@pytest.fixture
def mock_cfg() -> MagicMock:
    """llm_expert が参照する AppConfig モック。"""
    cfg = MagicMock()
    cfg.tools.default_result_max_chars = None
    cfg.llm.max_tool_call_iterations = 3
    cfg.env.config_root = Path("/tmp/test_config_root")
    cfg.ui.timezone = "Asia/Tokyo"
    return cfg


@pytest.fixture
def mock_llm_client() -> MagicMock:
    """lilla_core.api.llm_client モック。"""
    mock = MagicMock()
    mock.chat_to_llm_with_tools = AsyncMock()
    mock.chat_to_llm_responses = AsyncMock()
    return mock


@pytest.fixture
def mock_loader() -> MagicMock:
    """lilla_core.loaders.llm_tool_loader モック。"""
    mock = MagicMock()
    # ツールループは tools の関数名にあるツールだけを実行するため、許可したツール名を関数名にした
    # スキーマを返す。
    mock.build_tools_param = MagicMock(
        side_effect=lambda llm_tools, client_type="discord", allowed_names=None: [
            {"type": "function", "function": {"name": name}} for name in (allowed_names or [])
        ]
    )
    mock.execute_tool_call = AsyncMock()
    mock.RESULT_MAX_CHARS_KEY = "result_max_chars"
    # 既定では許可リストをそのまま返す（展開の中身はコア側のテストが担保する）
    mock.resolve_available_tools = MagicMock(
        side_effect=lambda entries, llm_tools: list(entries)
    )
    return mock


@pytest.fixture
def mock_load_prompt() -> MagicMock:
    """load_text_resources の差し替え用モック。"""
    return AsyncMock(return_value="EXPERT SYSTEM PROMPT")


@pytest.fixture
def with_mocked_modules(
    mock_cfg: MagicMock,
    mock_llm_client: MagicMock,
    mock_loader: MagicMock,
):
    """依存モジュールを patch.dict で差し替える。"""
    with patch.dict(
        sys.modules,
        {
            "lilla_core.core.config": MagicMock(get_config=lambda: mock_cfg),
            "lilla_core.api.llm_client": mock_llm_client,
            "lilla_core.loaders.llm_tool_loader": mock_loader,
        },
    ):
        yield


@pytest.fixture
def llm_expert(with_mocked_modules, mock_load_prompt: MagicMock):
    """patch.dict 有効後に llm_expert をロードする。"""
    # utils.resource_loader は実モジュールを使い、ロード後に load_text_resources を差し替える
    # （sys.modules を MagicMock で汚すと他テストが影響を受けるため）
    sys.modules.pop(_MODULE_NAME, None)
    sys.modules.pop(_TOOL_LOOP_MODULE, None)
    module = importlib.import_module(_MODULE_NAME)
    module.load_text_resources = mock_load_prompt
    yield module
    sys.modules.pop(_MODULE_NAME, None)
    sys.modules.pop(_TOOL_LOOP_MODULE, None)


def _stop_response(text: str = "expert reply") -> dict:
    return {
        "content": text,
        "tool_calls": None,
        "finish_reason": "stop",
        "raw_message": {"role": "assistant", "content": text},
    }


def _tool_call_response(name: str = "llm_health_get", args: str = "{}", call_id: str = "call_1") -> dict:
    return {
        "content": None,
        "finish_reason": "tool_calls",
        "tool_calls": [
            {"id": call_id, "type": "function", "function": {"name": name, "arguments": args}},
        ],
        "raw_message": {"role": "assistant", "content": None, "tool_calls": []},
    }


def _base_context(**overrides) -> dict:
    ctx = {
        "prompt": "${config_root}/prompt/experts/health",
        "llm_provider": "grok",
        "available_tools": ["llm_health_get"],
        "llm_tools": {"llm_health_get": {"schema": {}, "execute": AsyncMock()}},
        "client_type": "discord",
    }
    ctx.update(overrides)
    return ctx


# ---------------------------------------------------------------------------
# TestLLMExpertExecute
# ---------------------------------------------------------------------------


class TestLLMExpertExecute:
    async def test_returns_immediate_text_response(
        self, llm_expert, mock_llm_client: MagicMock
    ) -> None:
        """LLM が即 stop を返した場合、その content が data に入る。"""
        mock_llm_client.chat_to_llm_with_tools.return_value = _stop_response("睡眠は良好です")

        result = await llm_expert.execute({"prompt": "睡眠どう？"}, _base_context())

        assert result["success"] is True
        assert result["data"] == "睡眠は良好です"
        assert result["needs_auth"] is False
        assert result["memory_entry"] is None
        assert result["tool_name"] == "llm_expert"

    async def test_tool_call_then_stop(
        self, llm_expert, mock_llm_client: MagicMock, mock_loader: MagicMock
    ) -> None:
        """tool_calls → stop の通常ループ。"""
        mock_llm_client.chat_to_llm_with_tools.side_effect = [
            _tool_call_response(),
            _stop_response("分析完了"),
        ]
        mock_loader.execute_tool_call.return_value = {
            "success": True,
            "tool_name": "llm_health_get",
            "memory_entry": "ok",
            "needs_auth": False,
            "needs_auth_list": [],
            "data": {"weight": 60},
            "error": None,
        }

        result = await llm_expert.execute({"prompt": "体重教えて"}, _base_context())

        assert result["success"] is True
        assert result["data"] == "分析完了"
        assert mock_loader.execute_tool_call.await_count == 1

    async def test_tool_not_in_available_tools_is_not_executed(
        self, llm_expert, mock_llm_client: MagicMock, mock_loader: MagicMock
    ) -> None:
        """`available_tools` に無いツールは、レジストリにあっても実行せずエラー結果を返す。"""
        mock_llm_client.chat_to_llm_with_tools.side_effect = [
            _tool_call_response(name="llm_secret_get"),
            _stop_response("できませんでした"),
        ]
        context = _base_context(
            llm_tools={
                "llm_health_get": {"schema": {}, "execute": AsyncMock()},
                "llm_secret_get": {"schema": {}, "execute": AsyncMock()},
            }
        )

        result = await llm_expert.execute({"prompt": "秘密を見せて"}, context)

        assert result["success"] is True
        assert result["data"] == "できませんでした"
        mock_loader.execute_tool_call.assert_not_called()
        second_messages = mock_llm_client.chat_to_llm_with_tools.await_args_list[1].args[0]
        assert second_messages[-1]["role"] == "tool"
        assert second_messages[-1]["content"] == "ツール 'llm_secret_get' はこの会話で使えません"

    async def test_needs_auth_propagates_and_aborts(
        self, llm_expert, mock_llm_client: MagicMock, mock_loader: MagicMock
    ) -> None:
        """ツールが needs_auth を返したらループ中断して伝播する。"""
        mock_llm_client.chat_to_llm_with_tools.return_value = _tool_call_response()
        mock_loader.execute_tool_call.return_value = {
            "success": False,
            "tool_name": "llm_health_get",
            "memory_entry": None,
            "needs_auth": True,
            "needs_auth_list": [
                {"auth_service": "withings", "auth_url": "https://auth.example/withings"},
            ],
            "data": None,
            "error": "認証が必要です",
        }

        result = await llm_expert.execute({"prompt": "体重"}, _base_context())

        assert result["success"] is False
        assert result["needs_auth"] is True
        assert result["needs_auth_list"] == [
            {"auth_service": "withings", "auth_url": "https://auth.example/withings"}
        ]
        assert result["data"] is None
        # ループは即中断しているので 1 回しか LLM を呼ばない
        assert mock_llm_client.chat_to_llm_with_tools.await_count == 1

    async def test_inner_tool_result_is_truncated(
        self, llm_expert, mock_cfg: MagicMock, mock_llm_client: MagicMock, mock_loader: MagicMock
    ) -> None:
        """専門家の中で呼んだツールの結果にも文字数の上限が効く。"""
        mock_cfg.tools.default_result_max_chars = 5
        mock_llm_client.chat_to_llm_with_tools.side_effect = [
            _tool_call_response(),
            _stop_response(),
        ]
        mock_loader.execute_tool_call.return_value = {"success": True, "data": "x" * 30}

        await llm_expert.execute({"prompt": "q"}, _base_context())

        messages = mock_llm_client.chat_to_llm_with_tools.call_args[0][0]
        [content] = [m["content"] for m in messages if m["role"] == "tool"]
        assert content.startswith("x" * 5 + "\n[Tool result truncated")

    async def test_max_iterations_returns_success_with_abort_text(
        self,
        llm_expert,
        mock_cfg: MagicMock,
        mock_llm_client: MagicMock,
        mock_loader: MagicMock,
    ) -> None:
        """`on_tool_call_limit: message` の上限到達時はエラーではなく success: True + 中断テキストを返す。"""
        mock_cfg.llm.max_tool_call_iterations = 2
        mock_cfg.llm.on_tool_call_limit = "message"
        mock_llm_client.chat_to_llm_with_tools.return_value = _tool_call_response()
        mock_loader.execute_tool_call.return_value = {
            "success": True,
            "tool_name": "llm_health_get",
            "memory_entry": "ok",
            "needs_auth": False,
            "needs_auth_list": [],
            "data": "ok",
            "error": None,
        }

        result = await llm_expert.execute({"prompt": "x"}, _base_context())

        assert result["success"] is True
        assert result["needs_auth"] is False
        assert "中断" in result["data"]
        assert mock_llm_client.chat_to_llm_with_tools.await_count == 2

    async def test_max_iterations_returns_summary_without_tools(
        self,
        llm_expert,
        mock_cfg: MagicMock,
        mock_llm_client: MagicMock,
        mock_loader: MagicMock,
    ) -> None:
        """`on_tool_call_limit: summarize` の上限到達時は、専門家のプロバイダーでツールなしのまとめを返す。"""
        mock_cfg.llm.max_tool_call_iterations = 2
        mock_cfg.llm.on_tool_call_limit = "summarize"
        mock_cfg.llm.providers = {"grok": MagicMock(final_reply_provider="main")}
        mock_llm_client.chat_to_llm_with_tools.side_effect = [
            _tool_call_response(),
            _tool_call_response(),
            {"content": "expert summary", "tool_calls": None, "finish_reason": "stop",
             "raw_message": {"role": "assistant", "content": "expert summary"}},
        ]
        mock_loader.execute_tool_call.return_value = {
            "success": True, "tool_name": "llm_health_get", "memory_entry": "ok",
            "needs_auth": False, "needs_auth_list": [], "data": "ok", "error": None,
        }

        result = await llm_expert.execute({"prompt": "x"}, _base_context())

        assert result["success"] is True
        assert result["data"] == "expert summary"
        summary_call = mock_llm_client.chat_to_llm_with_tools.await_args_list[-1]
        assert summary_call.kwargs["tools"] is None
        # 専門家の応答はユーザーへの最終応答ではないため `final_reply_provider` は見ない
        assert summary_call.kwargs["llm_name"] == "grok"

    async def test_passes_resolved_tools_to_build_tools_param(
        self, llm_expert, mock_llm_client: MagicMock, mock_loader: MagicMock
    ) -> None:
        """available_tools はコアの resolve_available_tools に渡され、その戻り値が allowed_names になる。"""
        mock_llm_client.chat_to_llm_with_tools.return_value = _stop_response()
        mock_loader.resolve_available_tools.side_effect = None
        mock_loader.resolve_available_tools.return_value = ["resolved_a", "resolved_b"]
        ctx = _base_context(available_tools=["llm_health_get", "llm_google_calendar_get"])

        await llm_expert.execute({"prompt": "x"}, ctx)

        mock_loader.resolve_available_tools.assert_called_once_with(
            ["llm_health_get", "llm_google_calendar_get"], ctx["llm_tools"]
        )
        mock_loader.build_tools_param.assert_called_once()
        kwargs = mock_loader.build_tools_param.call_args.kwargs
        assert kwargs["allowed_names"] == ["resolved_a", "resolved_b"]
        assert kwargs["client_type"] == "discord"

    async def test_main_token_passed_to_core_as_is(
        self, llm_expert, mock_llm_client: MagicMock, mock_loader: MagicMock
    ) -> None:
        """`$main` は Expert 側で解釈せず、そのままコアへ渡す。"""
        mock_llm_client.chat_to_llm_with_tools.return_value = _stop_response()

        await llm_expert.execute(
            {"prompt": "x"}, _base_context(available_tools=["$main", "llm_health_get"])
        )

        entries = mock_loader.resolve_available_tools.call_args.args[0]
        assert entries == ["$main", "llm_health_get"]

    async def test_omitted_available_tools_resolves_empty_list(
        self, llm_expert, mock_llm_client: MagicMock, mock_loader: MagicMock
    ) -> None:
        """available_tools 省略時は空リストとしてコアへ渡し、ツールなしになる。"""
        mock_llm_client.chat_to_llm_with_tools.return_value = _stop_response()
        ctx = _base_context()
        ctx.pop("available_tools")

        await llm_expert.execute({"prompt": "x"}, ctx)

        assert mock_loader.resolve_available_tools.call_args.args[0] == []
        kwargs = mock_loader.build_tools_param.call_args.kwargs
        assert kwargs["allowed_names"] == []

    async def test_resolve_error_is_not_swallowed(
        self, llm_expert, mock_llm_client: MagicMock, mock_loader: MagicMock
    ) -> None:
        """存在しない stem などでコアが投げた ValueError はそのまま伝播し、LLM は呼ばない。"""
        mock_loader.resolve_available_tools.side_effect = ValueError(
            "Tool allow-list contains unknown tools: ['llm_missing']"
        )

        with pytest.raises(ValueError, match="llm_missing"):
            await llm_expert.execute(
                {"prompt": "x"}, _base_context(available_tools=["llm_missing"])
            )

        mock_loader.build_tools_param.assert_not_called()
        mock_llm_client.chat_to_llm_with_tools.assert_not_called()

    async def test_llm_provider_passed_as_llm_name(
        self, llm_expert, mock_llm_client: MagicMock
    ) -> None:
        """llm_provider が chat_to_llm_with_tools の llm_name に渡る。"""
        mock_llm_client.chat_to_llm_with_tools.return_value = _stop_response()

        await llm_expert.execute({"prompt": "x"}, _base_context(llm_provider="ollama-gemma3"))

        kwargs = mock_llm_client.chat_to_llm_with_tools.call_args.kwargs
        assert kwargs["llm_name"] == "ollama-gemma3"

    async def test_llm_provider_omitted_passes_none(
        self, llm_expert, mock_llm_client: MagicMock
    ) -> None:
        """llm_provider 未指定時は llm_name=None で呼ばれる（デフォルトプロバイダー使用）。"""
        mock_llm_client.chat_to_llm_with_tools.return_value = _stop_response()
        ctx = _base_context()
        ctx.pop("llm_provider")

        await llm_expert.execute({"prompt": "x"}, ctx)

        kwargs = mock_llm_client.chat_to_llm_with_tools.call_args.kwargs
        assert kwargs["llm_name"] is None

    async def test_prompt_source_passed_to_loader(
        self, llm_expert, mock_llm_client: MagicMock, mock_load_prompt: MagicMock
    ) -> None:
        """YAML の prompt source spec がそのまま load_text_resources に渡される。

        `${config_root}` の展開は load_text_resources 内部で行われるため、
        Expert 側は raw な source spec をそのまま渡す。
        """
        mock_llm_client.chat_to_llm_with_tools.return_value = _stop_response()

        await llm_expert.execute(
            {"prompt": "x"},
            _base_context(prompt="dir:${config_root}/prompt/experts/health"),
        )

        called_arg = mock_load_prompt.call_args.args[0]
        assert called_arg == "dir:${config_root}/prompt/experts/health"

    async def test_missing_prompt_returns_error(
        self, llm_expert, mock_llm_client: MagicMock
    ) -> None:
        """prompt 未設定の場合はエラーを返す。"""
        mock_llm_client.chat_to_llm_with_tools.return_value = _stop_response()
        ctx = _base_context()
        ctx.pop("prompt")

        result = await llm_expert.execute({"prompt": "x"}, ctx)

        assert result["success"] is False
        assert result["error"]
        mock_llm_client.chat_to_llm_with_tools.assert_not_called()


@pytest.fixture
def llm_expert_with_real_loader(
    monkeypatch: pytest.MonkeyPatch,
    mock_cfg: MagicMock,
    mock_llm_client: MagicMock,
    mock_load_prompt: MagicMock,
):
    """本物のコアの llm_tool_loader（resolve_available_tools / build_tools_param）で llm_expert をロードする。

    `$main` の展開が Expert からコアまで通しで効くことを確かめるため、ローダーだけは
    差し替えず、ローダーが読む `get_config()` を monkeypatch で差し替える。
    """
    import lilla_core.loaders.llm_tool_loader as real_loader

    monkeypatch.setattr(real_loader, "get_config", lambda: mock_cfg)
    with patch.dict(
        sys.modules,
        {
            "lilla_core.core.config": MagicMock(get_config=lambda: mock_cfg),
            "lilla_core.api.llm_client": mock_llm_client,
            "lilla_core.loaders.llm_tool_loader": real_loader,
        },
    ):
        sys.modules.pop(_MODULE_NAME, None)
        sys.modules.pop(_TOOL_LOOP_MODULE, None)
        module = importlib.import_module(_MODULE_NAME)
        module.load_text_resources = mock_load_prompt
        yield module
        sys.modules.pop(_MODULE_NAME, None)
        sys.modules.pop(_TOOL_LOOP_MODULE, None)


def _llm_tools(*names: str) -> dict:
    return {
        name: {"schema": {"type": "function", "function": {"name": name}}, "execute": AsyncMock()}
        for name in names
    }


class TestLLMExpertToolsetResolution:
    async def test_main_token_uses_main_conversation_tools(
        self, llm_expert_with_real_loader, mock_cfg: MagicMock, mock_llm_client: MagicMock
    ) -> None:
        """`$main` を書いた Expert は tools.sets の main セットのツールを使える。"""
        mock_cfg.tools.sets = {"main": ["llm_google_calendar_get", "llm_health_get"]}
        mock_llm_client.chat_to_llm_with_tools.return_value = _stop_response()
        ctx = _base_context(
            available_tools=["$main"],
            llm_tools=_llm_tools("llm_google_calendar_get", "llm_health_get", "llm_obsidian_write"),
        )

        await llm_expert_with_real_loader.execute({"prompt": "x"}, ctx)

        tools = mock_llm_client.chat_to_llm_with_tools.call_args.kwargs["tools"]
        assert [t["function"]["name"] for t in tools] == ["llm_google_calendar_get", "llm_health_get"]

    async def test_unknown_stem_raises_from_core(
        self, llm_expert_with_real_loader, mock_llm_client: MagicMock
    ) -> None:
        """ロードされていない stem はコアが ValueError で失敗させ、Expert は握りつぶさない。"""
        ctx = _base_context(
            available_tools=["llm_missing"], llm_tools=_llm_tools("llm_health_get")
        )

        with pytest.raises(ValueError, match="llm_missing"):
            await llm_expert_with_real_loader.execute({"prompt": "x"}, ctx)

        mock_llm_client.chat_to_llm_with_tools.assert_not_called()

    async def test_empty_list_means_no_tools(
        self, llm_expert_with_real_loader, mock_llm_client: MagicMock
    ) -> None:
        """空リストはツールなしのまま。"""
        mock_llm_client.chat_to_llm_with_tools.return_value = _stop_response()
        ctx = _base_context(available_tools=[], llm_tools=_llm_tools("llm_health_get"))

        await llm_expert_with_real_loader.execute({"prompt": "x"}, ctx)

        assert mock_llm_client.chat_to_llm_with_tools.call_args.kwargs["tools"] == []


def _responses_result(text: str = "X検索の結果です") -> dict:
    return {
        "content": text,
        "tool_calls": None,
        "finish_reason": "stop",
        "raw_output": [],
    }


class TestLLMExpertApiBranching:
    async def test_pattern1_default_api_uses_chat_completions(
        self, llm_expert, mock_llm_client: MagicMock
    ) -> None:
        """(1) api 未指定（デフォルト）+ available_tools は既存動作のまま。"""
        mock_llm_client.chat_to_llm_with_tools.return_value = _stop_response("既存動作")

        result = await llm_expert.execute({"prompt": "x"}, _base_context())

        assert result["success"] is True
        assert result["data"] == "既存動作"
        mock_llm_client.chat_to_llm_with_tools.assert_awaited()
        mock_llm_client.chat_to_llm_responses.assert_not_called()

    async def test_pattern2_chat_completions_with_grok_tools_raises(
        self, llm_expert, mock_llm_client: MagicMock
    ) -> None:
        """(2) api=chat_completions（省略時含む）+ grok_tools は組み合わせ不可エラー。"""
        ctx = _base_context(grok_tools=[{"type": "x_search"}])

        with pytest.raises(ValueError) as exc:
            await llm_expert.execute({"prompt": "x"}, ctx)

        assert "grok_tools" in str(exc.value)
        assert "responses" in str(exc.value)
        mock_llm_client.chat_to_llm_responses.assert_not_called()

    async def test_pattern3_responses_with_available_tools_raises(
        self, llm_expert, mock_llm_client: MagicMock
    ) -> None:
        """(3) api=responses + available_tools は未対応エラー。"""
        ctx = _base_context(api="responses", grok_tools=[{"type": "x_search"}])

        with pytest.raises(ValueError) as exc:
            await llm_expert.execute({"prompt": "x"}, ctx)

        assert "available_tools" in str(exc.value)
        mock_llm_client.chat_to_llm_responses.assert_not_called()

    async def test_pattern4_responses_with_grok_tools(
        self, llm_expert, mock_llm_client: MagicMock
    ) -> None:
        """(4) api=responses + grok_tools は chat_to_llm_responses を1回呼ぶ。"""
        mock_llm_client.chat_to_llm_responses.return_value = _responses_result("X検索結果")
        ctx = _base_context(api="responses", grok_tools=[{"type": "x_search"}])
        ctx.pop("available_tools")

        result = await llm_expert.execute({"prompt": "最新の反応は？"}, ctx)

        assert result["success"] is True
        assert result["data"] == "X検索結果"
        assert result["memory_entry"] is None
        assert result["needs_auth"] is False
        assert result["needs_auth_list"] == []
        assert result["error"] is None
        assert result["tool_name"] == "llm_expert"
        mock_llm_client.chat_to_llm_responses.assert_awaited_once()
        kwargs = mock_llm_client.chat_to_llm_responses.call_args.kwargs
        assert kwargs["tools"] == [{"type": "x_search"}]

    async def test_pattern4_responses_without_grok_tools(
        self, llm_expert, mock_llm_client: MagicMock
    ) -> None:
        """(4) api=responses + grok_tools なしでも単発呼び出しが許容される。"""
        mock_llm_client.chat_to_llm_responses.return_value = _responses_result()
        ctx = _base_context(api="responses")
        ctx.pop("available_tools")

        result = await llm_expert.execute({"prompt": "x"}, ctx)

        assert result["success"] is True
        mock_llm_client.chat_to_llm_responses.assert_awaited_once()
        kwargs = mock_llm_client.chat_to_llm_responses.call_args.kwargs
        assert kwargs["tools"] is None

    async def test_pattern4_empty_content_returns_empty_string(
        self, llm_expert, mock_llm_client: MagicMock
    ) -> None:
        """(4) content が None でも data は空文字列になる。"""
        mock_llm_client.chat_to_llm_responses.return_value = {
            "content": None,
            "tool_calls": None,
            "finish_reason": "stop",
            "raw_output": [],
        }
        ctx = _base_context(api="responses")
        ctx.pop("available_tools")

        result = await llm_expert.execute({"prompt": "x"}, ctx)

        assert result["success"] is True
        assert result["data"] == ""

    async def test_unknown_api_raises(self, llm_expert) -> None:
        """不明な api 指定はエラー。"""
        ctx = _base_context(api="grpc")
        ctx.pop("available_tools")

        with pytest.raises(ValueError) as exc:
            await llm_expert.execute({"prompt": "x"}, ctx)

        assert "Unknown api" in str(exc.value)


class TestLLMExpertLoading:
    def test_loads_via_file_name(
        self, mock_cfg: MagicMock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """YAML の `type: llm_expert`（ファイル名）で builtin の実装がロードされ、YAML の名前で登録される。"""
        with patch.dict(
            sys.modules,
            {"lilla_core.core.config": MagicMock(get_config=lambda: mock_cfg)},
        ):
            sys.modules.pop("lilla_core.loaders.llm_tool_loader", None)
            import lilla_core.loaders.llm_tool_loader as loader
            from lilla_core.loaders import tool_paths

            monkeypatch.setattr(tool_paths, "get_config", lambda: mock_cfg)
            tools_dir = tmp_path / "config_root" / "tools"
            tools_dir.mkdir(parents=True)
            (tools_dir / "llm_health_expert.yaml").write_text(
                "type: llm_expert\ndescription: 健康の専門家\n", encoding="utf-8"
            )
            mock_cfg.paths.tool_root = tmp_path / "no_such_root"

            result = loader.load_llm_tools(config_root=tmp_path / "config_root")
            sys.modules.pop("lilla_core.loaders.llm_tool_loader", None)

        assert "llm_health_expert" in result
        assert callable(result["llm_health_expert"]["execute"])
        function = result["llm_health_expert"]["schema"]["function"]
        assert function["name"] == "llm_health_expert"
        assert function["description"] == "健康の専門家"


# ---------------------------------------------------------------------------
# TestLLMExpertToolLoop — 会話と共通のツールループを使うこと
# ---------------------------------------------------------------------------


class TestLLMExpertToolLoop:
    async def test_broken_arguments_json_is_returned_to_llm_and_loop_continues(
        self, llm_expert, mock_llm_client: MagicMock, mock_loader: MagicMock
    ) -> None:
        """引数 JSON が壊れていても落ちず、エラー内容を tool メッセージで返して続ける。"""
        mock_llm_client.chat_to_llm_with_tools.side_effect = [
            _tool_call_response(args="{broken"),
            _stop_response("引数を直しました"),
        ]

        result = await llm_expert.execute({"prompt": "x"}, _base_context())

        assert result["success"] is True
        assert result["data"] == "引数を直しました"
        mock_loader.execute_tool_call.assert_not_called()
        second_messages = mock_llm_client.chat_to_llm_with_tools.await_args_list[1].args[0]
        tool_message = second_messages[-1]
        assert tool_message["role"] == "tool"
        assert tool_message["tool_call_id"] == "call_1"
        assert "JSON" in tool_message["content"]

    async def test_tool_calls_dispatched_even_when_finish_reason_is_stop(
        self, llm_expert, mock_llm_client: MagicMock, mock_loader: MagicMock
    ) -> None:
        """ツール呼び出しは finish_reason ではなく tool_calls の有無で判定する。"""
        response = _tool_call_response()
        response["finish_reason"] = "stop"
        mock_llm_client.chat_to_llm_with_tools.side_effect = [response, _stop_response("done")]
        mock_loader.execute_tool_call.return_value = {
            "success": True, "tool_name": "llm_health_get", "memory_entry": "ok",
            "needs_auth": False, "needs_auth_list": [], "data": "ok", "error": None,
        }

        result = await llm_expert.execute({"prompt": "x"}, _base_context())

        assert result["data"] == "done"
        assert mock_loader.execute_tool_call.await_count == 1

    async def test_tool_call_limit_text_comes_from_locale_catalog(
        self,
        llm_expert,
        mock_cfg: MagicMock,
        mock_llm_client: MagicMock,
        mock_loader: MagicMock,
    ) -> None:
        """上限到達時の文言はロケールのカタログ（tool.llm_expert.tool_call_limit）から出る。"""
        from lilla_core.ui.messages import t

        mock_cfg.llm.max_tool_call_iterations = 1
        mock_cfg.llm.on_tool_call_limit = "message"
        mock_llm_client.chat_to_llm_with_tools.return_value = _tool_call_response()
        mock_loader.execute_tool_call.return_value = {
            "success": True, "tool_name": "llm_health_get", "memory_entry": "ok",
            "needs_auth": False, "needs_auth_list": [], "data": "ok", "error": None,
        }

        result = await llm_expert.execute({"prompt": "x"}, _base_context())

        assert result["data"] == t("tool.llm_expert.tool_call_limit")
        assert result["data"] != "tool.llm_expert.tool_call_limit"

    async def test_needs_auth_skips_remaining_tool_calls(
        self, llm_expert, mock_llm_client: MagicMock, mock_loader: MagicMock
    ) -> None:
        """needs_auth を検出したら、同じ応答の残りのツール呼び出しも実行しない。"""
        response = _tool_call_response()
        response["tool_calls"].append(
            {"id": "call_2", "type": "function", "function": {"name": "llm_health_get", "arguments": "{}"}}
        )
        mock_llm_client.chat_to_llm_with_tools.return_value = response
        mock_loader.execute_tool_call.return_value = {
            "success": False, "tool_name": "llm_health_get", "memory_entry": None,
            "needs_auth": True, "needs_auth_list": [], "data": None, "error": "認証が必要です",
        }

        result = await llm_expert.execute({"prompt": "x"}, _base_context())

        assert result == {
            "success": False,
            "tool_name": "llm_expert",
            "memory_entry": None,
            "needs_auth": True,
            "needs_auth_list": [],
            "data": None,
            "error": "認証が必要です",
        }
        assert mock_loader.execute_tool_call.await_count == 1

    async def test_resolver_and_final_reply_provider_are_not_applied(
        self,
        llm_expert,
        mock_cfg: MagicMock,
        mock_llm_client: MagicMock,
        mock_loader: MagicMock,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Expert の中では resolver の再判定も final_reply_provider による書き直しも動かない。"""
        import lilla_core.services.llm_resolver as llm_resolver

        resolve = AsyncMock(side_effect=AssertionError("resolver must not be called"))
        monkeypatch.setattr(llm_resolver, "resolve_llm_name", resolve)
        provider = MagicMock()
        provider.final_reply_provider = "rewriter"
        mock_cfg.llm.providers = {"grok": provider}
        mock_llm_client.chat_to_llm_with_tools.side_effect = [
            _tool_call_response(),
            _stop_response("Expert の回答"),
        ]
        mock_loader.execute_tool_call.return_value = {
            "success": True, "tool_name": "llm_health_get", "memory_entry": "ok",
            "needs_auth": False, "needs_auth_list": [], "data": "ok", "error": None,
        }

        result = await llm_expert.execute({"prompt": "x"}, _base_context())

        assert result["data"] == "Expert の回答"
        assert mock_llm_client.chat_to_llm_with_tools.await_count == 2
        assert [
            c.kwargs["llm_name"] for c in mock_llm_client.chat_to_llm_with_tools.await_args_list
        ] == ["grok", "grok"]
        resolve.assert_not_called()
