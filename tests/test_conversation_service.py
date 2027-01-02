"""conversation_service.py のテスト。"""
from __future__ import annotations

import sys
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

_TOOL_LOOP_MODULE = "lilla_core.services.tool_loop"

# ---------------------------------------------------------------------------
# フィクスチャ
# ---------------------------------------------------------------------------


@pytest.fixture
def mock_cfg() -> MagicMock:
    """conversation_service が参照する AppConfig モック。"""
    cfg = MagicMock()
    cfg.tools.default_result_max_chars = None
    cfg.llm.max_tool_call_iterations = 3
    cfg.llm.default = "default-llm"
    cfg.llm.providers = {}
    cfg.media_reset_minutes = 5
    cfg.media_default = ""
    cfg.media_base_url = ""
    cfg.env.mongodb_uri = "mongodb://localhost:27017"
    cfg.mongodb.db_name = "test_db"
    cfg.memory.session_memory_ttl_hours = 3
    cfg.load_conversation_prompt = AsyncMock(return_value="")
    # datetime_utils.local_timezone() が OS のローカルタイムゾーンへ解決するようにする
    cfg.ui.timezone = None
    return cfg


@pytest.fixture
def mock_llm_module() -> MagicMock:
    """lilla_core.api.llm_client モック。"""
    mock = MagicMock()
    mock.chat_to_llm = AsyncMock(return_value="default reply")
    mock.chat_to_llm_with_tools = AsyncMock(return_value={
        "content": "tool loop reply",
        "tool_calls": None,
        "finish_reason": "stop",
        "raw_message": {"role": "assistant", "content": "tool loop reply"},
    })
    return mock


@pytest.fixture
def mock_memory_manager_instance() -> MagicMock:
    """MemoryManager インスタンスのモック。"""
    instance = MagicMock()
    instance.build_system_prompt = AsyncMock(return_value="test system prompt")
    instance.load_conversation_history_with_timestamps = AsyncMock(return_value=[])
    instance.add_conversation = AsyncMock()
    return instance


@pytest.fixture
def mock_memory_manager_module(mock_memory_manager_instance: MagicMock) -> MagicMock:
    """services.memory_manager モック。"""
    module = MagicMock()
    module.get_memory_manager = MagicMock(return_value=mock_memory_manager_instance)
    return module


@pytest.fixture
def mock_llm_tool_loader() -> MagicMock:
    """lilla_core.loaders.llm_tool_loader モック。"""
    mock = MagicMock()
    # ツールループは tools の関数名にあるツールだけを実行するため、キー（YAML stem）を関数名にした
    # スキーマを返す。
    mock.build_tools_param = lambda x, client_type="discord", allowed_names=None: [
        {"type": "function", "function": {"name": name}} for name in x
    ]
    mock.MAIN_TOOLSET_TOKEN = "$main"
    # 既定では main セットにロード済みの全ツールが並んでいるものとして展開する。
    mock.resolve_available_tools = MagicMock(side_effect=lambda entries, tools: list(tools))
    mock.execute_tool_call = AsyncMock(return_value={
        "success": True, "tool_name": "test_tool", "memory_entry": "tool result", "data": None, "error": None
    })
    return mock


@pytest.fixture
def with_mocked_modules(
    mock_cfg: MagicMock,
    mock_llm_module: MagicMock,
    mock_memory_manager_module: MagicMock,
    mock_llm_tool_loader: MagicMock,
):
    """依存モジュールを patch.dict で差し替える。"""
    with patch.dict(
        sys.modules,
        {
            "lilla_core.core.config": MagicMock(get_config=lambda: mock_cfg),
            "lilla_core.api.llm_client": mock_llm_module,
            "lilla_core.services.memory_manager": mock_memory_manager_module,
            "lilla_core.loaders.llm_tool_loader": mock_llm_tool_loader,
        },
    ):
        yield


@pytest.fixture
def conversation_service(with_mocked_modules, mock_cfg: MagicMock):
    """patch.dict 有効後に conversation_service をロードする。"""
    import importlib
    sys.modules.pop("lilla_core.services.conversation_service", None)
    sys.modules.pop(_TOOL_LOOP_MODULE, None)
    cs = importlib.import_module("lilla_core.services.conversation_service")
    cs._config = mock_cfg
    yield cs
    sys.modules.pop("lilla_core.services.conversation_service", None)
    sys.modules.pop(_TOOL_LOOP_MODULE, None)


def _tool_loop():
    """conversation_service と同じ patch.dict の下で読み込んだ tool_loop モジュールを返す。

    LLM 呼び出しとツール実行はツールループの共通部品（`services/tool_loop.py`）が行うため、
    それらの差し替えはこのモジュールに対して行う。
    """
    return sys.modules[_TOOL_LOOP_MODULE]


# ---------------------------------------------------------------------------
# TestLlmResolverExpansion
# ---------------------------------------------------------------------------


class TestLlmResolverExpansion:
    """`run_conversation` が resolver 型のキーを具体プロバイダーへ展開して LLM を呼ぶこと。"""

    async def test_resolved_name_is_passed_to_llm(
        self, conversation_service, mock_memory_manager_instance, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """`resolve_llm_name` の戻り値で chat_to_llm が呼ばれる。"""
        mock_chat = AsyncMock(return_value="ok")
        monkeypatch.setattr(conversation_service, "chat_to_llm", mock_chat)
        mock_resolve = AsyncMock(return_value="concrete")
        monkeypatch.setattr(conversation_service, "resolve_llm_name", mock_resolve)
        mock_memory_manager_instance.load_conversation_history_with_timestamps.return_value = [
            {"role": "user", "content": "[May 04 09:10] hello"},
        ]

        await conversation_service.run_conversation(
            {}, client_type="discord", discord_channel_id=42, llm_name="router"
        )

        assert mock_chat.call_args.kwargs["llm_name"] == "concrete"
        args, kwargs = mock_resolve.call_args
        assert args == ("router",)
        assert kwargs["client_type"] == "discord"
        assert kwargs["discord_channel_id"] == 42
        assert kwargs["has_image"] is False
        assert kwargs["user_content"].endswith("hello")

    async def test_resolved_name_is_used_in_tool_loop(
        self, conversation_service, mock_llm_module, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """tools ありの経路でも展開後の名前で chat_to_llm_with_tools が呼ばれる。"""
        monkeypatch.setattr(conversation_service, "resolve_llm_name", AsyncMock(return_value="concrete"))
        mock_with_tools = AsyncMock(return_value={
            "content": "done", "tool_calls": None, "finish_reason": "stop",
            "raw_message": {"role": "assistant", "content": "done"},
        })
        monkeypatch.setattr(_tool_loop(), "chat_to_llm_with_tools", mock_with_tools)

        await conversation_service.run_conversation({"t": {"name": "t"}}, llm_name="router")

        assert mock_with_tools.call_args.kwargs["llm_name"] == "concrete"

    async def test_has_image_true_for_image_override(
        self, conversation_service, mock_memory_manager_instance, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """今回の差し替え content に画像パートがあれば `has_image=True`。"""
        monkeypatch.setattr(conversation_service, "chat_to_llm", AsyncMock(return_value="ok"))
        mock_resolve = AsyncMock(return_value="concrete")
        monkeypatch.setattr(conversation_service, "resolve_llm_name", mock_resolve)
        mock_memory_manager_instance.load_conversation_history_with_timestamps.return_value = [
            {"role": "user", "content": "[May 04 09:10] 見て [画像 1 枚添付]"},
        ]
        rich = [
            {"type": "text", "text": "見て"},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}},
        ]

        await conversation_service.run_conversation({}, override_last_user_content=rich)

        assert mock_resolve.call_args.kwargs["has_image"] is True

    async def test_image_only_in_past_history_is_not_has_image(
        self, conversation_service, mock_memory_manager_instance, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """過去ターンの履歴に画像があっただけでは `has_image=False`。"""
        monkeypatch.setattr(conversation_service, "chat_to_llm", AsyncMock(return_value="ok"))
        mock_resolve = AsyncMock(return_value="concrete")
        monkeypatch.setattr(conversation_service, "resolve_llm_name", mock_resolve)
        mock_memory_manager_instance.load_conversation_history_with_timestamps.return_value = [
            {"role": "user", "content": [
                {"type": "text", "text": "old"},
                {"type": "image_url", "image_url": {"url": "x"}},
            ]},
            {"role": "assistant", "content": "seen"},
            {"role": "user", "content": "now text only"},
        ]

        await conversation_service.run_conversation({})

        assert mock_resolve.call_args.kwargs["has_image"] is False


class TestLlmResolverPerToolCall:
    """ツールループ内の各 LLM 呼び出しの前に resolver を再判定すること。"""

    @staticmethod
    def _tool_response(*names: str) -> dict:
        """指定したツールを呼ぶ LLM 応答を作る。"""
        calls = [
            {"id": f"c{i}", "function": {"name": n, "arguments": {"secret_arg": "ARG-VALUE"}}}
            for i, n in enumerate(names)
        ]
        return {
            "content": None, "tool_calls": calls, "finish_reason": "tool_calls",
            "raw_message": {"role": "assistant", "content": None, "tool_calls": calls},
        }

    @staticmethod
    def _final_response() -> dict:
        """ツールを呼ばない最終応答を作る。"""
        return {
            "content": "done", "tool_calls": None, "finish_reason": "stop",
            "raw_message": {"role": "assistant", "content": "done"},
        }

    def _setup(self, conversation_service, monkeypatch, responses, choose):
        """LLM 応答の列と、resolver キーのときだけ `choose(kwargs)` を呼ぶ偽の展開を仕込む。"""
        mock_with_tools = AsyncMock(side_effect=responses)
        monkeypatch.setattr(_tool_loop(), "chat_to_llm_with_tools", mock_with_tools)
        script = MagicMock(side_effect=choose)

        async def fake_resolve(name, **kwargs):
            """`router` だけを resolver とみなし、それ以外はそのまま返す。"""
            if name != "router":
                return name
            return script(kwargs)

        monkeypatch.setattr(conversation_service, "resolve_llm_name", fake_resolve)
        monkeypatch.setattr(
            _tool_loop(),
            "execute_tool_call",
            AsyncMock(return_value={
                "success": True, "tool_name": "x", "memory_entry": "RESULT-BODY", "data": None, "error": None,
            }),
        )
        return mock_with_tools, script

    async def test_resolve_called_before_each_llm_call(
        self, conversation_service, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """ツール 1 回ごとに再判定し、呼んだツール名と前回の選択が渡る。"""
        mock_with_tools, script = self._setup(
            conversation_service,
            monkeypatch,
            [self._tool_response("read_a"), self._tool_response("write_b", "read_a"), self._final_response()],
            lambda kw: "thinking" if "write_b" in kw["called_tool_names"] else "plain",
        )

        reply = await conversation_service.run_conversation(
            {"read_a": {}, "write_b": {}}, llm_name="router"
        )

        assert reply == "done"
        assert script.call_count == 3
        calls = [c.args[0] for c in script.call_args_list]
        assert calls[0]["called_tool_names"] == ()
        assert calls[0]["previous_provider"] is None
        assert calls[1]["called_tool_names"] == ("read_a",)
        assert calls[1]["previous_provider"] == "plain"
        assert calls[2]["called_tool_names"] == ("read_a", "write_b", "read_a")
        assert calls[2]["previous_provider"] == "plain"
        used = [c.kwargs["llm_name"] for c in mock_with_tools.call_args_list]
        assert used == ["plain", "plain", "thinking"]
        # プロバイダーごとの追記は llm_client が呼び出しごとに足すため、ここで渡すのは
        # 毎回同じ共通のシステムプロンプト（前の呼び出しの追記が持ち越されない）
        prompts = [c.kwargs["system_prompt"] for c in mock_with_tools.call_args_list]
        assert prompts == ["test system prompt"] * 3

    async def test_returning_previous_keeps_provider(
        self, conversation_service, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """スクリプトが前回の名前を返せば同じプロバイダーが使われ続ける。"""
        mock_with_tools, _ = self._setup(
            conversation_service,
            monkeypatch,
            [self._tool_response("t"), self._tool_response("t"), self._final_response()],
            lambda kw: kw["previous_provider"] or "first",
        )

        await conversation_service.run_conversation({"t": {}}, llm_name="router")

        used = [c.kwargs["llm_name"] for c in mock_with_tools.call_args_list]
        assert used == ["first", "first", "first"]

    async def test_concrete_provider_never_calls_script(
        self, conversation_service, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """具体プロバイダーを直接指定した回は、ツールループ中もスクリプトが呼ばれない。"""
        mock_with_tools, script = self._setup(
            conversation_service,
            monkeypatch,
            [self._tool_response("t"), self._tool_response("t"), self._final_response()],
            lambda kw: "other",
        )

        await conversation_service.run_conversation({"t": {}}, llm_name="low")

        script.assert_not_called()
        used = [c.kwargs["llm_name"] for c in mock_with_tools.call_args_list]
        assert used == ["low", "low", "low"]

    async def test_tool_arguments_and_results_not_in_context(
        self, conversation_service, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """ツールの引数や結果本文は resolver の文脈に載らない。"""
        _, script = self._setup(
            conversation_service,
            monkeypatch,
            [self._tool_response("t"), self._final_response()],
            lambda kw: "plain",
        )

        await conversation_service.run_conversation({"t": {}}, llm_name="router")

        dumped = repr([c.args[0] for c in script.call_args_list])
        assert "ARG-VALUE" not in dumped
        assert "secret_arg" not in dumped
        assert "RESULT-BODY" not in dumped


# ---------------------------------------------------------------------------
# TestRunConversation
# ---------------------------------------------------------------------------


class TestRunConversation:
    async def test_sets_conversation_as_llm_call_origin(
        self, conversation_service, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """LLM 呼び出し中はクライアント種別とチャンネルが入口として積まれ、外側のタスク名は残る。"""
        from lilla_core.core.llm_call_origin import get_llm_call_origin, llm_call_origin

        seen = []

        async def chat(*args, **kwargs):
            seen.append(get_llm_call_origin())
            return "ok"

        monkeypatch.setattr(conversation_service, "chat_to_llm", chat)

        with llm_call_origin(task_name="task_daily"):
            await conversation_service.run_conversation(
                {}, client_type="discord", discord_channel_id=99
            )

        assert seen[0].client_type == "discord"
        assert seen[0].discord_channel_id == 99
        assert seen[0].task_name == "task_daily"
        assert get_llm_call_origin().client_type is None

    async def test_fallback_to_chat_to_llm_when_no_tools(
        self, conversation_service, mock_memory_manager_instance, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """llm_tools が空のとき chat_to_llm にフォールバックする。"""
        mock_chat = AsyncMock(return_value="fallback reply")
        monkeypatch.setattr(conversation_service, "chat_to_llm", mock_chat)

        result = await conversation_service.run_conversation({})

        assert result == "fallback reply"
        mock_chat.assert_called_once()

    async def test_empty_allowed_tool_names_uses_chat_to_llm(
        self, conversation_service, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """allowed_tool_names=[] ならツールを渡さず chat_to_llm を使う。"""
        mock_chat = AsyncMock(return_value="no tools reply")
        mock_with_tools = AsyncMock()
        monkeypatch.setattr(conversation_service, "chat_to_llm", mock_chat)
        monkeypatch.setattr(_tool_loop(), "chat_to_llm_with_tools", mock_with_tools)

        result = await conversation_service.run_conversation(
            {"tool_a": {"schema": {}}}, client_type="task", allowed_tool_names=[]
        )

        assert result == "no tools reply"
        mock_with_tools.assert_not_called()

    @pytest.mark.parametrize(
        ("allowed_tool_names", "expected"),
        [(None, ["main_tool"]), (["task_tool"], ["task_tool"])],
    )
    async def test_allowed_tool_names_overrides_main_tool_set(
        self, conversation_service, monkeypatch: pytest.MonkeyPatch,
        allowed_tool_names, expected,
    ) -> None:
        """allowed_tool_names を渡せばそれを、None なら展開した main セットを使う。"""
        resolve = MagicMock(return_value=["main_tool"])
        monkeypatch.setattr(conversation_service, "resolve_available_tools", resolve)
        build = MagicMock(return_value=[{"name": "x"}])
        monkeypatch.setattr(conversation_service, "build_tools_param", build)

        await conversation_service.run_conversation(
            {"main_tool": {}, "task_tool": {}},
            client_type="task",
            allowed_tool_names=allowed_tool_names,
        )

        assert build.call_args.kwargs["allowed_names"] == expected
        assert build.call_args.kwargs["client_type"] == "task"
        if allowed_tool_names is None:
            assert resolve.call_args.args[0] == ["$main"]
        else:
            resolve.assert_not_called()

    async def test_empty_main_tool_set_means_no_tools(
        self, conversation_service, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """main セットの展開結果が空（未設定を含む）なら、ツールを渡さずに LLM を呼ぶ。"""
        monkeypatch.setattr(
            conversation_service, "resolve_available_tools", MagicMock(return_value=[])
        )
        mock_chat = AsyncMock(return_value="no tools reply")
        mock_with_tools = AsyncMock()
        monkeypatch.setattr(conversation_service, "chat_to_llm", mock_chat)
        monkeypatch.setattr(_tool_loop(), "chat_to_llm_with_tools", mock_with_tools)

        result = await conversation_service.run_conversation({"main_tool": {}})

        assert result == "no tools reply"
        mock_with_tools.assert_not_called()

    async def test_does_not_save_or_duplicate_user_message(
        self, conversation_service, mock_memory_manager_instance, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """run_conversation は add_conversation を呼ばず、履歴を二重に追加しない。"""
        mock_chat = AsyncMock(return_value="ok")
        monkeypatch.setattr(conversation_service, "chat_to_llm", mock_chat)
        mock_memory_manager_instance.load_conversation_history_with_timestamps.return_value = [
            {"role": "user", "content": "[May 04 09:10] こんにちは"},
        ]

        await conversation_service.run_conversation({})

        mock_memory_manager_instance.add_conversation.assert_not_called()
        sent_history = mock_chat.call_args[0][0]
        assert sent_history == [{"role": "user", "content": "[May 04 09:10] こんにちは"}]

    async def test_inject_user_content_appends_with_timestamp(
        self, conversation_service, mock_memory_manager_instance, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """inject_user_content は履歴末尾にタイムスタンプ付きで追加される（task 用）。"""
        mock_chat = AsyncMock(return_value="ok")
        monkeypatch.setattr(conversation_service, "chat_to_llm", mock_chat)
        mock_memory_manager_instance.load_conversation_history_with_timestamps.return_value = []

        await conversation_service.run_conversation({}, inject_user_content="heartbeat prompt")

        sent_history = mock_chat.call_args[0][0]
        assert len(sent_history) == 1
        assert sent_history[0]["role"] == "user"
        assert sent_history[0]["content"].endswith("heartbeat prompt")
        assert sent_history[0]["content"].startswith("[")

    async def test_override_last_user_content_replaces_last_user_message(
        self, conversation_service, mock_memory_manager_instance, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """override_last_user_content は履歴末尾の user メッセージを差し替える（画像添付用）。"""
        mock_chat = AsyncMock(return_value="ok")
        monkeypatch.setattr(conversation_service, "chat_to_llm", mock_chat)
        mock_memory_manager_instance.load_conversation_history_with_timestamps.return_value = [
            {"role": "user", "content": "[May 04 09:10] 見て [画像 1 枚添付]"},
        ]
        rich = [
            {"type": "text", "text": "見て"},
            {"type": "image_url", "image_url": {"url": "x"}},
        ]

        await conversation_service.run_conversation({}, override_last_user_content=rich)

        sent_history = mock_chat.call_args[0][0]
        assert len(sent_history) == 1
        assert isinstance(sent_history[0]["content"], list)
        assert sent_history[0]["content"][0]["type"] == "text"
        assert sent_history[0]["content"][0]["text"].endswith("見て")
        assert sent_history[0]["content"][0]["text"].startswith("[")
        assert sent_history[0]["content"][1]["type"] == "image_url"

    async def test_override_last_user_content_noop_when_no_user_message(
        self, conversation_service, mock_memory_manager_instance, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """履歴末尾が user でないとき override_last_user_content は何もしない。"""
        mock_chat = AsyncMock(return_value="ok")
        monkeypatch.setattr(conversation_service, "chat_to_llm", mock_chat)
        mock_memory_manager_instance.load_conversation_history_with_timestamps.return_value = [
            {"role": "assistant", "content": "[May 04 09:10] hi"},
        ]

        await conversation_service.run_conversation({}, override_last_user_content="rich")

        sent_history = mock_chat.call_args[0][0]
        assert sent_history == [{"role": "assistant", "content": "[May 04 09:10] hi"}]

    async def test_tool_call_then_text_reply(
        self, conversation_service, mock_memory_manager_instance, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """tool_calls → stop の 2 ステップで最終テキストが返る。"""
        tool_response = {
            "content": None,
            "finish_reason": "tool_calls",
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "test_tool", "arguments": '{"key": "val"}'},
                }
            ],
            "raw_message": {"role": "assistant", "content": None, "tool_calls": []},
        }
        text_response = {
            "content": "完了しました",
            "finish_reason": "stop",
            "tool_calls": None,
            "raw_message": {"role": "assistant", "content": "完了しました"},
        }
        mock_chat = AsyncMock(side_effect=[tool_response, text_response])
        monkeypatch.setattr(_tool_loop(), "chat_to_llm_with_tools", mock_chat)
        monkeypatch.setattr(_tool_loop(), "execute_tool_call", AsyncMock(return_value={
            "success": True, "tool_name": "test_tool", "memory_entry": "ok", "data": None, "error": None
        }))

        fake_tools = {"test_tool": {"schema": {}, "execute": AsyncMock()}}
        result = await conversation_service.run_conversation(fake_tools)

        assert result == "完了しました"

    async def test_tool_calls_dispatched_even_when_finish_reason_is_stop(
        self, conversation_service, mock_memory_manager_instance, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """finish_reason が "stop" でも tool_calls があればツールを実行する（互換プロバイダ対策）。"""
        tool_response = {
            "content": None,
            "finish_reason": "stop",
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "test_tool", "arguments": "{}"},
                }
            ],
            "raw_message": {"role": "assistant", "content": None, "tool_calls": []},
        }
        text_response = {
            "content": "完了しました",
            "finish_reason": "stop",
            "tool_calls": None,
            "raw_message": {"role": "assistant", "content": "完了しました"},
        }
        mock_chat = AsyncMock(side_effect=[tool_response, text_response])
        monkeypatch.setattr(_tool_loop(), "chat_to_llm_with_tools", mock_chat)
        mock_execute_tool_call = AsyncMock(return_value={
            "success": True, "tool_name": "test_tool", "memory_entry": "ok", "data": None, "error": None
        })
        monkeypatch.setattr(_tool_loop(), "execute_tool_call", mock_execute_tool_call)

        fake_tools = {"test_tool": {"schema": {}, "execute": AsyncMock()}}
        result = await conversation_service.run_conversation(fake_tools)

        mock_execute_tool_call.assert_awaited_once()
        assert result == "完了しました"

    async def test_malformed_tool_arguments_json_returns_tool_error_without_crashing(
        self, conversation_service, mock_memory_manager_instance, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """引数の JSON が壊れていてもツールエラーとして LLM に返し、会話を落とさない。"""
        tool_response = {
            "content": None,
            "finish_reason": "tool_calls",
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "test_tool", "arguments": "{invalid json"},
                }
            ],
            "raw_message": {"role": "assistant", "content": None, "tool_calls": []},
        }
        text_response = {
            "content": "エラーを確認しました",
            "finish_reason": "stop",
            "tool_calls": None,
            "raw_message": {"role": "assistant", "content": "エラーを確認しました"},
        }
        mock_chat = AsyncMock(side_effect=[tool_response, text_response])
        monkeypatch.setattr(_tool_loop(), "chat_to_llm_with_tools", mock_chat)
        mock_execute_tool_call = AsyncMock()
        monkeypatch.setattr(_tool_loop(), "execute_tool_call", mock_execute_tool_call)

        fake_tools = {"test_tool": {"schema": {}, "execute": AsyncMock()}}
        result = await conversation_service.run_conversation(fake_tools)

        assert result == "エラーを確認しました"
        mock_execute_tool_call.assert_not_awaited()
        second_call_messages = mock_chat.call_args_list[1][0][0]
        tool_msg = next(m for m in second_call_messages if m.get("role") == "tool")
        assert "JSON" in tool_msg["content"]

    async def test_tool_call_notifier_injected_into_context(
        self, conversation_service, mock_memory_manager_instance, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """tool_call_notifier を渡すと execute_tool_call の context に注入される。"""
        tool_response = {
            "content": None,
            "finish_reason": "tool_calls",
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "test_tool", "arguments": "{}"},
                }
            ],
            "raw_message": {"role": "assistant", "content": None, "tool_calls": []},
        }
        text_response = {
            "content": "完了しました",
            "finish_reason": "stop",
            "tool_calls": None,
            "raw_message": {"role": "assistant", "content": "完了しました"},
        }
        mock_chat = AsyncMock(side_effect=[tool_response, text_response])
        monkeypatch.setattr(_tool_loop(), "chat_to_llm_with_tools", mock_chat)
        mock_execute_tool_call = AsyncMock(return_value={
            "success": True, "tool_name": "test_tool", "memory_entry": "ok", "data": None, "error": None
        })
        monkeypatch.setattr(_tool_loop(), "execute_tool_call", mock_execute_tool_call)

        async def notifier(line: str) -> None:
            pass

        fake_tools = {"test_tool": {"schema": {}, "execute": AsyncMock()}}
        await conversation_service.run_conversation(
            fake_tools, client_type="discord", tool_call_notifier=notifier
        )

        called_context = mock_execute_tool_call.call_args[0][3]
        assert called_context["_tool_call_notifier"] is notifier

    async def test_no_notifier_key_when_not_provided(
        self, conversation_service, mock_memory_manager_instance, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """tool_call_notifier を渡さなければ context にキーが存在しない。"""
        tool_response = {
            "content": None,
            "finish_reason": "tool_calls",
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "test_tool", "arguments": "{}"},
                }
            ],
            "raw_message": {"role": "assistant", "content": None, "tool_calls": []},
        }
        text_response = {
            "content": "完了しました",
            "finish_reason": "stop",
            "tool_calls": None,
            "raw_message": {"role": "assistant", "content": "完了しました"},
        }
        mock_chat = AsyncMock(side_effect=[tool_response, text_response])
        monkeypatch.setattr(_tool_loop(), "chat_to_llm_with_tools", mock_chat)
        mock_execute_tool_call = AsyncMock(return_value={
            "success": True, "tool_name": "test_tool", "memory_entry": "ok", "data": None, "error": None
        })
        monkeypatch.setattr(_tool_loop(), "execute_tool_call", mock_execute_tool_call)

        fake_tools = {"test_tool": {"schema": {}, "execute": AsyncMock()}}
        await conversation_service.run_conversation(fake_tools, client_type="lilla-client")

        called_context = mock_execute_tool_call.call_args[0][3]
        assert "_tool_call_notifier" not in called_context

    async def test_max_iterations_returns_abort_message(
        self, conversation_service, mock_memory_manager_instance, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """`on_tool_call_limit: message` で tool_calls が max_iterations 回続いたとき上限メッセージを返す。"""
        conversation_service._config.llm.on_tool_call_limit = "message"
        tool_response = {
            "content": None,
            "finish_reason": "tool_calls",
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "test_tool", "arguments": "{}"},
                }
            ],
            "raw_message": {"role": "assistant", "content": None, "tool_calls": []},
        }
        mock_chat = AsyncMock(return_value=tool_response)
        monkeypatch.setattr(_tool_loop(), "chat_to_llm_with_tools", mock_chat)
        monkeypatch.setattr(_tool_loop(), "execute_tool_call", AsyncMock(return_value={
            "success": True, "tool_name": "test_tool", "memory_entry": "ok", "data": None, "error": None
        }))

        fake_tools = {"test_tool": {"schema": {}, "execute": AsyncMock()}}
        result = await conversation_service.run_conversation(fake_tools)

        assert result == "ツール呼び出しの上限に達しました。処理を中断しました。"
        assert mock_chat.call_count == 3

    @pytest.mark.parametrize("limit", [1, 5])
    async def test_max_tool_call_iterations_argument_overrides_global(
        self, conversation_service, mock_memory_manager_instance, monkeypatch: pytest.MonkeyPatch,
        limit: int,
    ) -> None:
        """`max_tool_call_iterations` を渡したときはグローバル（3）ではなくその回数で止まる。"""
        conversation_service._config.llm.on_tool_call_limit = "message"
        tool_response = {
            "content": None,
            "finish_reason": "tool_calls",
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "test_tool", "arguments": "{}"},
                }
            ],
            "raw_message": {"role": "assistant", "content": None, "tool_calls": []},
        }
        mock_chat = AsyncMock(return_value=tool_response)
        monkeypatch.setattr(_tool_loop(), "chat_to_llm_with_tools", mock_chat)
        monkeypatch.setattr(_tool_loop(), "execute_tool_call", AsyncMock(return_value={
            "success": True, "tool_name": "test_tool", "memory_entry": "ok", "data": None, "error": None
        }))

        fake_tools = {"test_tool": {"schema": {}, "execute": AsyncMock()}}
        result = await conversation_service.run_conversation(
            fake_tools, client_type="task", max_tool_call_iterations=limit
        )

        assert result == "ツール呼び出しの上限に達しました。処理を中断しました。"
        assert mock_chat.call_count == limit


class TestToolCallLimitSummary:
    """ツール呼び出しの上限に達したときの、ツールなしのまとめのテスト。"""

    @staticmethod
    def _tool_response() -> dict:
        """ツールを 1 回呼ぶ応答を返す。"""
        return {
            "content": None,
            "finish_reason": "tool_calls",
            "tool_calls": [
                {"id": "call_1", "type": "function", "function": {"name": "test_tool", "arguments": "{}"}}
            ],
            "raw_message": {"role": "assistant", "content": None, "tool_calls": [{"id": "call_1"}]},
        }

    @staticmethod
    def _text_response(content: str | None) -> dict:
        """tool_calls なしの応答を返す。"""
        return {
            "content": content,
            "finish_reason": "stop",
            "tool_calls": None,
            "raw_message": {"role": "assistant", "content": content},
        }

    @staticmethod
    def _provider(final_reply_provider: str | None = None) -> MagicMock:
        """`final_reply_provider` だけを持つ具体プロバイダー設定のモックを返す。"""
        provider = MagicMock()
        provider.final_reply_provider = final_reply_provider
        return provider

    @pytest.fixture
    def setup_loop(self, conversation_service, mock_cfg: MagicMock, monkeypatch: pytest.MonkeyPatch):
        """LLM の応答列・ツール結果・プロバイダー台帳を用意する（上限は 3）。"""

        def _setup(responses: list, tool_result: dict | None = None, **providers: MagicMock) -> AsyncMock:
            mock_cfg.llm.on_tool_call_limit = "summarize"
            mock_cfg.llm.providers = providers
            mock_chat = AsyncMock(side_effect=responses)
            monkeypatch.setattr(_tool_loop(), "chat_to_llm_with_tools", mock_chat)
            monkeypatch.setattr(_tool_loop(), "execute_tool_call", AsyncMock(return_value=tool_result or {
                "success": True, "tool_name": "test_tool", "memory_entry": "ok", "data": None, "error": None
            }))
            monkeypatch.setattr(conversation_service, "resolve_llm_name", AsyncMock(return_value="local"))
            return mock_chat

        return _setup

    async def test_summary_without_tools_is_returned_without_fixed_text(
        self, conversation_service, setup_loop
    ) -> None:
        """上限に達したらツールなしで 1 回だけ呼び、その本文だけを返す（固定文言は付けない）。"""
        mock_chat = setup_loop([self._tool_response()] * 3 + [self._text_response("partial summary")])

        fake_tools = {"test_tool": {"schema": {}, "execute": AsyncMock()}}
        result = await conversation_service.run_conversation(fake_tools)

        assert result == "partial summary"
        assert conversation_service.t("conversation.tool_call_limit") not in result
        assert mock_chat.await_count == 4
        summary_call = mock_chat.await_args_list[-1]
        assert summary_call.kwargs["tools"] is None
        assert summary_call.kwargs["llm_name"] == "local"
        last = summary_call.args[0][-1]
        assert last == {"role": "user", "content": _tool_loop().LIMIT_SUMMARY_INSTRUCTION}
        assert summary_call.args[0][-2]["role"] == "tool"

    async def test_summary_applies_meta_actions_and_reauth_notices(
        self, conversation_service, setup_loop, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """まとめにも META アクションの適用と再認証案内の付け足しを通常どおり行う。"""
        fake_session = MagicMock()
        monkeypatch.setattr(conversation_service, "get_session_memory_manager", lambda: fake_session)
        reply = 'summary\n---META---\n{"actions": [{"type": "set_session_memory", "value": "memo"}]}\n---END_META---'
        setup_loop(
            [self._tool_response()] * 3 + [self._text_response(reply)],
            tool_result={
                "success": False, "tool_name": "test_tool", "memory_entry": None, "data": None,
                "error": "auth", "needs_auth": True,
                "needs_auth_list": [{"auth_service": "svc", "auth_url": "https://auth"}],
            },
        )

        fake_tools = {"test_tool": {"schema": {}, "execute": AsyncMock()}}
        result = await conversation_service.run_conversation(fake_tools)

        assert result.startswith("summary")
        assert "---META---" not in result
        assert "https://auth" in result
        fake_session.set.assert_called_once_with("memo")

    async def test_summary_is_written_by_final_reply_provider(
        self, conversation_service, setup_loop
    ) -> None:
        """最後のプロバイダーに `final_reply_provider` があれば、まとめは指定先が書く（連鎖しない）。"""
        mock_chat = setup_loop(
            [self._tool_response()] * 3 + [self._text_response("summary by main")],
            local=self._provider("main"),
            main=self._provider("other"),
        )

        fake_tools = {"test_tool": {"schema": {}, "execute": AsyncMock()}}
        result = await conversation_service.run_conversation(fake_tools)

        assert result == "summary by main"
        assert [c.kwargs["llm_name"] for c in mock_chat.await_args_list] == [
            "local", "local", "local", "main"
        ]

    async def test_summary_after_rewrite_is_written_by_rewrite_target(
        self, conversation_service, setup_loop
    ) -> None:
        """書き直し先で上限に達したら、まとめは書き直し先が書き、その `final_reply_provider` は見ない。"""
        mock_chat = setup_loop(
            [
                self._tool_response(),
                self._text_response("local draft"),
                self._tool_response(),
                self._tool_response(),
                self._text_response("summary by main"),
            ],
            local=self._provider("main"),
            main=self._provider("other"),
        )

        fake_tools = {"test_tool": {"schema": {}, "execute": AsyncMock()}}
        result = await conversation_service.run_conversation(fake_tools)

        assert result == "summary by main"
        assert [c.kwargs["llm_name"] for c in mock_chat.await_args_list] == [
            "local", "local", "main", "main", "main"
        ]
        assert mock_chat.await_args_list[-1].kwargs["tools"] is None

    @pytest.mark.parametrize("summary", ["", "   ", None, RuntimeError("boom")])
    async def test_failed_or_empty_summary_falls_back_to_fixed_text(
        self, conversation_service, setup_loop, summary
    ) -> None:
        """まとめの呼び出しが失敗した・応答が空なら、例外にせず固定文言を返す。"""
        last = summary if isinstance(summary, Exception) else self._text_response(summary)
        setup_loop([self._tool_response()] * 3 + [last])

        fake_tools = {"test_tool": {"schema": {}, "execute": AsyncMock()}}
        result = await conversation_service.run_conversation(fake_tools)

        assert result == conversation_service.t("conversation.tool_call_limit")

    async def test_message_mode_does_not_summarize(
        self, conversation_service, setup_loop, mock_cfg: MagicMock
    ) -> None:
        """`on_tool_call_limit: message` なら、まとめを書かせず固定文言を返す。"""
        mock_chat = setup_loop([self._tool_response()] * 3 + [self._text_response("never")])
        mock_cfg.llm.on_tool_call_limit = "message"

        fake_tools = {"test_tool": {"schema": {}, "execute": AsyncMock()}}
        result = await conversation_service.run_conversation(fake_tools)

        assert result == conversation_service.t("conversation.tool_call_limit")
        assert mock_chat.await_count == 3

    async def test_tool_data_with_datetime_is_serialized(
        self, conversation_service, mock_memory_manager_instance, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """tool の data に datetime が含まれていても JSON シリアライズに成功する。"""
        from datetime import datetime, timezone
        import json

        dt = datetime(2025, 1, 15, 12, 0, 0, tzinfo=timezone.utc)

        tool_response = {
            "content": None,
            "finish_reason": "tool_calls",
            "tool_calls": [
                {
                    "id": "call_dt",
                    "type": "function",
                    "function": {"name": "test_tool", "arguments": "{}"},
                }
            ],
            "raw_message": {"role": "assistant", "content": None, "tool_calls": []},
        }
        text_response = {
            "content": "完了",
            "finish_reason": "stop",
            "tool_calls": None,
            "raw_message": {"role": "assistant", "content": "完了"},
        }
        mock_chat = AsyncMock(side_effect=[tool_response, text_response])
        monkeypatch.setattr(_tool_loop(), "chat_to_llm_with_tools", mock_chat)
        monkeypatch.setattr(_tool_loop(), "execute_tool_call", AsyncMock(return_value={
            "success": True, "tool_name": "test_tool", "memory_entry": None,
            "data": {"timestamp": dt, "value": 42}, "error": None,
        }))

        fake_tools = {"test_tool": {"schema": {}, "execute": AsyncMock()}}
        result = await conversation_service.run_conversation(fake_tools)

        assert result == "完了"
        # tool メッセージの content が正常に JSON 文字列になっていること
        second_call_messages = mock_chat.call_args_list[1][0][0]
        tool_msg = next(m for m in second_call_messages if m.get("role") == "tool")
        parsed = json.loads(tool_msg["content"])
        # ISO 8601 文字列として復元でき、UTC で同じ時刻を指すことを確認
        parsed_dt = datetime.fromisoformat(parsed["timestamp"])
        assert parsed_dt.astimezone(timezone.utc) == dt
        assert parsed["value"] == 42

    async def test_tool_result_not_saved_to_conversation(
        self, conversation_service, mock_memory_manager_instance, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """tool_call 中間メッセージは会話履歴に保存されず、最終テキストのみ保存される。"""
        tool_response = {
            "content": None,
            "finish_reason": "tool_calls",
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "test_tool", "arguments": "{}"},
                }
            ],
            "raw_message": {"role": "assistant", "content": None, "tool_calls": []},
        }
        text_response = {
            "content": "完了！",
            "finish_reason": "stop",
            "tool_calls": None,
            "raw_message": {"role": "assistant", "content": "完了！"},
        }
        mock_chat = AsyncMock(side_effect=[tool_response, text_response])
        monkeypatch.setattr(_tool_loop(), "chat_to_llm_with_tools", mock_chat)
        monkeypatch.setattr(_tool_loop(), "execute_tool_call", AsyncMock(return_value={
            "success": True, "tool_name": "test_tool", "memory_entry": "ok", "data": None, "error": None
        }))

        fake_tools = {"test_tool": {"schema": {}, "execute": AsyncMock()}}
        await conversation_service.run_conversation(fake_tools)

        mock_memory_manager_instance.add_conversation.assert_not_called()


# ---------------------------------------------------------------------------
# TestMetaActionsIntegration
# ---------------------------------------------------------------------------


class TestFinalReplyProvider:
    """`final_reply_provider` による最終応答の書き直しのテスト。"""

    @staticmethod
    def _tool_response() -> dict:
        """ツールを 1 回呼ぶ応答を返す。"""
        return {
            "content": None,
            "finish_reason": "tool_calls",
            "tool_calls": [
                {"id": "call_1", "type": "function", "function": {"name": "test_tool", "arguments": "{}"}}
            ],
            "raw_message": {"role": "assistant", "content": None, "tool_calls": [{"id": "call_1"}]},
        }

    @staticmethod
    def _text_response(content: str) -> dict:
        """tool_calls なしの応答を返す。"""
        return {
            "content": content,
            "finish_reason": "stop",
            "tool_calls": None,
            "raw_message": {"role": "assistant", "content": content},
        }

    @staticmethod
    def _provider(final_reply_provider: str | None = None) -> MagicMock:
        """`final_reply_provider` だけを持つ具体プロバイダー設定のモックを返す。"""
        provider = MagicMock()
        provider.final_reply_provider = final_reply_provider
        return provider

    @pytest.fixture
    def setup_loop(self, conversation_service, mock_cfg: MagicMock, monkeypatch: pytest.MonkeyPatch):
        """ツール 1 回 → 最終応答の順に返す LLM と、プロバイダー台帳を用意する。"""

        def _setup(responses: list[dict], **providers: MagicMock) -> AsyncMock:
            mock_cfg.llm.providers = providers
            mock_chat = AsyncMock(side_effect=responses)
            monkeypatch.setattr(_tool_loop(), "chat_to_llm_with_tools", mock_chat)
            monkeypatch.setattr(conversation_service, "resolve_llm_name", AsyncMock(return_value="local"))
            return mock_chat

        return _setup

    async def test_final_reply_is_rewritten_by_configured_provider(
        self, conversation_service, setup_loop
    ) -> None:
        """最終応答の本文は捨て、指定先に同じツールとシステムプロンプトで問い合わせた結果を返す。"""
        mock_chat = setup_loop(
            [self._tool_response(), self._text_response("local draft"), self._text_response("rewritten")],
            local=self._provider("main"),
            main=self._provider(),
        )

        fake_tools = {"test_tool": {"schema": {}, "execute": AsyncMock()}}
        result = await conversation_service.run_conversation(fake_tools)

        assert result == "rewritten"
        assert mock_chat.await_count == 3
        rewrite_call = mock_chat.await_args_list[2]
        assert rewrite_call.kwargs["llm_name"] == "main"
        assert rewrite_call.kwargs["tools"] == mock_chat.await_args_list[0].kwargs["tools"]
        assert rewrite_call.kwargs["tools"]
        assert rewrite_call.kwargs["system_prompt"] == "test system prompt"

    async def test_rewrite_input_excludes_discarded_reply(
        self, conversation_service, setup_loop
    ) -> None:
        """書き直しの入力は捨てた最終応答を含まず、指示も足さずにツール結果で終わる。"""
        mock_chat = setup_loop(
            [self._tool_response(), self._text_response("local draft"), self._text_response("rewritten")],
            local=self._provider("main"),
            main=self._provider(),
        )

        fake_tools = {"test_tool": {"schema": {}, "execute": AsyncMock()}}
        await conversation_service.run_conversation(fake_tools)

        rewrite_messages = mock_chat.await_args_list[2].args[0]
        assert all("local draft" not in str(m.get("content")) for m in rewrite_messages)
        assert rewrite_messages[-1]["role"] == "tool"
        assert not hasattr(conversation_service, "_FINAL_REPLY_REWRITE_INSTRUCTION")

    async def test_rewrite_does_not_chain(self, conversation_service, setup_loop) -> None:
        """書き直し先の `final_reply_provider` は見ず、書き直しは連鎖しない。"""
        mock_chat = setup_loop(
            [self._tool_response(), self._text_response("local draft"), self._text_response("rewritten")],
            local=self._provider("main"),
            main=self._provider("other"),
            other=self._provider(),
        )

        fake_tools = {"test_tool": {"schema": {}, "execute": AsyncMock()}}
        result = await conversation_service.run_conversation(fake_tools)

        assert result == "rewritten"
        assert mock_chat.await_count == 3

    async def test_rewrite_target_tool_calls_are_executed(
        self, conversation_service, setup_loop, mock_llm_tool_loader: MagicMock
    ) -> None:
        """書き直し先が tool_calls を返すとツールを実行し、結果を加えて書き直し先へ問い合わせ続ける。"""
        mock_chat = setup_loop(
            [
                self._tool_response(),
                self._text_response("local draft"),
                self._tool_response(),
                self._text_response("rewritten"),
            ],
            local=self._provider("main"),
            main=self._provider(),
        )

        fake_tools = {"test_tool": {"schema": {}, "execute": AsyncMock()}}
        result = await conversation_service.run_conversation(fake_tools)

        assert result == "rewritten"
        assert mock_chat.await_count == 4
        assert mock_llm_tool_loader.execute_tool_call.await_count == 2
        last_call = mock_chat.await_args_list[3]
        assert last_call.kwargs["llm_name"] == "main"
        last_messages = last_call.args[0]
        assert last_messages[-1]["role"] == "tool"
        assert last_messages[-2]["role"] == "assistant"
        assert all("local draft" not in str(m.get("content")) for m in last_messages)

    async def test_resolver_is_not_consulted_after_rewrite_starts(
        self, conversation_service, setup_loop
    ) -> None:
        """書き直しに入ったあとは resolver で再判定せず、最後まで書き直し先が担当する。"""
        mock_chat = setup_loop(
            [
                self._tool_response(),
                self._text_response("local draft"),
                self._tool_response(),
                self._tool_response(),
                self._text_response("rewritten"),
            ],
            local=self._provider("main"),
            main=self._provider(),
        )
        conversation_service._config.llm.max_tool_call_iterations = 5

        fake_tools = {"test_tool": {"schema": {}, "execute": AsyncMock()}}
        result = await conversation_service.run_conversation(fake_tools)

        assert result == "rewritten"
        assert conversation_service.resolve_llm_name.await_count == 2
        assert [c.kwargs["llm_name"] for c in mock_chat.await_args_list] == [
            "local", "local", "main", "main", "main"
        ]

    async def test_rewrite_target_does_not_chain_after_tool_calls(
        self, conversation_service, setup_loop
    ) -> None:
        """書き直し先でツールを呼んだあとも、書き直し先の `final_reply_provider` は見ない。"""
        mock_chat = setup_loop(
            [
                self._tool_response(),
                self._text_response("local draft"),
                self._tool_response(),
                self._text_response("rewritten"),
            ],
            local=self._provider("main"),
            main=self._provider("other"),
            other=self._provider(),
        )

        fake_tools = {"test_tool": {"schema": {}, "execute": AsyncMock()}}
        result = await conversation_service.run_conversation(fake_tools)

        assert result == "rewritten"
        assert "other" not in [c.kwargs["llm_name"] for c in mock_chat.await_args_list]

    async def test_iteration_limit_counts_across_rewrite(
        self, conversation_service, setup_loop
    ) -> None:
        """往復回数は元のツールループと通算で上限までで、達したら中断の文言を返す。"""
        # 上限 3: 元のループで 1 回・書き直し先で 2 回ツールを呼んだところで打ち切る
        conversation_service._config.llm.on_tool_call_limit = "message"
        mock_chat = setup_loop(
            [
                self._tool_response(),
                self._text_response("local draft"),
                self._tool_response(),
                self._tool_response(),
                self._text_response("never reached"),
            ],
            local=self._provider("main"),
            main=self._provider(),
        )

        fake_tools = {"test_tool": {"schema": {}, "execute": AsyncMock()}}
        result = await conversation_service.run_conversation(fake_tools)

        assert result == conversation_service.t("conversation.tool_call_limit")
        assert mock_chat.await_count == 4

    async def test_rewrite_target_tool_handling_matches_main_loop(
        self, conversation_service, setup_loop, mock_llm_tool_loader: MagicMock
    ) -> None:
        """書き直し先でも、壊れた引数 JSON・再認証の案内・通知は既存のループと同じに扱う。"""
        broken = self._tool_response()
        broken["tool_calls"] = [
            {"id": "bad", "type": "function", "function": {"name": "test_tool", "arguments": "{oops"}},
            {"id": "good", "type": "function", "function": {"name": "test_tool", "arguments": "{}"}},
        ]
        mock_chat = setup_loop(
            [self._tool_response(), self._text_response("local draft"), broken, self._text_response("rewritten")],
            local=self._provider("main"),
            main=self._provider(),
        )
        mock_llm_tool_loader.execute_tool_call.side_effect = [
            {"success": True, "tool_name": "test_tool", "memory_entry": "ok", "data": None, "error": None},
            {
                "success": False,
                "tool_name": "test_tool",
                "memory_entry": "auth",
                "data": None,
                "error": "auth",
                "needs_auth": True,
                "needs_auth_list": [{"auth_service": "svc", "auth_url": "https://auth.example.invalid"}],
            },
        ]
        notifier = AsyncMock()

        fake_tools = {"test_tool": {"schema": {}, "execute": AsyncMock()}}
        result = await conversation_service.run_conversation(fake_tools, tool_call_notifier=notifier)

        assert result.startswith("rewritten\n\n")
        assert "https://auth.example.invalid" in result
        last_messages = mock_chat.await_args_list[3].args[0]
        bad_result = next(m for m in last_messages if m.get("tool_call_id") == "bad")
        assert "JSON" in bad_result["content"]
        rewrite_context = mock_llm_tool_loader.execute_tool_call.await_args_list[1].args[3]
        assert rewrite_context["_tool_call_notifier"] is notifier

    async def test_meta_actions_apply_to_rewritten_reply(
        self, conversation_service, setup_loop
    ) -> None:
        """META ブロックの処理は書き直し後の本文に対して行う。"""
        rewritten = 'rewritten\n---META---\n{"actions": []}\n---END_META---'
        setup_loop(
            [self._tool_response(), self._text_response("local draft"), self._text_response(rewritten)],
            local=self._provider("main"),
            main=self._provider(),
        )

        fake_tools = {"test_tool": {"schema": {}, "execute": AsyncMock()}}
        result = await conversation_service.run_conversation(fake_tools)

        assert result.strip() == "rewritten"

    async def test_unset_keeps_original_reply(self, conversation_service, setup_loop) -> None:
        """未設定なら最終応答をそのまま返し、追加の問い合わせはしない。"""
        mock_chat = setup_loop(
            [self._tool_response(), self._text_response("local reply")],
            local=self._provider(),
        )

        fake_tools = {"test_tool": {"schema": {}, "execute": AsyncMock()}}
        result = await conversation_service.run_conversation(fake_tools)

        assert result == "local reply"
        assert mock_chat.await_count == 2

    async def test_no_tools_conversation_is_not_rewritten(
        self, conversation_service, mock_cfg: MagicMock, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """ツールなしの会話（chat_to_llm 経路）では書き直さない。"""
        mock_cfg.llm.providers = {"local": self._provider("main"), "main": self._provider()}
        monkeypatch.setattr(conversation_service, "resolve_llm_name", AsyncMock(return_value="local"))
        mock_with_tools = AsyncMock()
        monkeypatch.setattr(_tool_loop(), "chat_to_llm_with_tools", mock_with_tools)
        monkeypatch.setattr(conversation_service, "chat_to_llm", AsyncMock(return_value="plain reply"))

        result = await conversation_service.run_conversation({})

        assert result == "plain reply"
        mock_with_tools.assert_not_awaited()


class TestMetaActionsIntegration:
    def _patch_session_memory(self, monkeypatch: pytest.MonkeyPatch, conversation_service) -> MagicMock:
        """get_session_memory_manager をモックに差し替え、そのインスタンスを返す。"""
        fake = MagicMock()
        fake.set = MagicMock()
        fake.clear = MagicMock()
        monkeypatch.setattr(conversation_service, "get_session_memory_manager", lambda: fake)
        return fake

    @staticmethod
    def _meta_block(body: str) -> str:
        """META ブロック文字列を組み立てる。"""
        return f"---META---\n{body}\n---END_META---"

    async def test_tool_loop_path_strips_block_and_saves(
        self, conversation_service, mock_memory_manager_instance, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """tool_calls ループ終了時、set_session_memory が反映され本文から除去される。"""
        fake_session_memory = self._patch_session_memory(monkeypatch, conversation_service)
        tool_response = {
            "content": None,
            "finish_reason": "tool_calls",
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "test_tool", "arguments": "{}"},
                }
            ],
            "raw_message": {"role": "assistant", "content": None, "tool_calls": []},
        }
        meta = self._meta_block(
            '{"actions": [{"type": "set_session_memory", "value": "作業中: XXX"}]}'
        )
        text_response = {
            "content": f"完了しました。\n\n{meta}",
            "finish_reason": "stop",
            "tool_calls": None,
            "raw_message": {"role": "assistant", "content": "完了しました。"},
        }
        mock_chat = AsyncMock(side_effect=[tool_response, text_response])
        monkeypatch.setattr(_tool_loop(), "chat_to_llm_with_tools", mock_chat)
        monkeypatch.setattr(_tool_loop(), "execute_tool_call", AsyncMock(return_value={
            "success": True, "tool_name": "test_tool", "memory_entry": "ok", "data": None, "error": None
        }))

        fake_tools = {"test_tool": {"schema": {}, "execute": AsyncMock()}}
        result = await conversation_service.run_conversation(fake_tools)

        assert "META" not in result
        assert result == "完了しました。"
        fake_session_memory.set.assert_called_once_with("作業中: XXX")
        fake_session_memory.clear.assert_not_called()

    async def test_no_tools_path_strips_block_and_saves(
        self, conversation_service, mock_memory_manager_instance, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """ツール未使用フォールバック経路でも set_session_memory が反映される。"""
        fake_session_memory = self._patch_session_memory(monkeypatch, conversation_service)
        meta = self._meta_block(
            '{"actions": [{"type": "set_session_memory", "value": "作業中: YYY"}]}'
        )
        mock_chat = AsyncMock(return_value=f"了解です。\n\n{meta}")
        monkeypatch.setattr(conversation_service, "chat_to_llm", mock_chat)

        result = await conversation_service.run_conversation({})

        assert "META" not in result
        assert result == "了解です。"
        fake_session_memory.set.assert_called_once_with("作業中: YYY")

    async def test_empty_value_clears_session_memory(
        self, conversation_service, mock_memory_manager_instance, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """value が空文字の場合 clear が呼ばれ、set は呼ばれない。"""
        fake_session_memory = self._patch_session_memory(monkeypatch, conversation_service)
        meta = self._meta_block('{"actions": [{"type": "set_session_memory", "value": "  "}]}')
        mock_chat = AsyncMock(return_value=f"完了。\n\n{meta}")
        monkeypatch.setattr(conversation_service, "chat_to_llm", mock_chat)

        result = await conversation_service.run_conversation({})

        assert result == "完了。"
        fake_session_memory.clear.assert_called_once()
        fake_session_memory.set.assert_not_called()

    async def test_missing_value_clears_session_memory(
        self, conversation_service, mock_memory_manager_instance, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """value キーが無い場合も clear 扱いになる。"""
        fake_session_memory = self._patch_session_memory(monkeypatch, conversation_service)
        meta = self._meta_block('{"actions": [{"type": "set_session_memory"}]}')
        mock_chat = AsyncMock(return_value=f"完了。\n\n{meta}")
        monkeypatch.setattr(conversation_service, "chat_to_llm", mock_chat)

        await conversation_service.run_conversation({})

        fake_session_memory.clear.assert_called_once()
        fake_session_memory.set.assert_not_called()

    async def test_no_meta_block_leaves_session_memory_untouched(
        self, conversation_service, mock_memory_manager_instance, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """META ブロックがない場合 set / clear のどちらも呼ばれず、返信も変化しない。"""
        fake_session_memory = self._patch_session_memory(monkeypatch, conversation_service)
        mock_chat = AsyncMock(return_value="ただの返信です。")
        monkeypatch.setattr(conversation_service, "chat_to_llm", mock_chat)

        result = await conversation_service.run_conversation({})

        assert result == "ただの返信です。"
        fake_session_memory.set.assert_not_called()
        fake_session_memory.clear.assert_not_called()

    async def test_meta_without_set_session_memory_action_leaves_memory_untouched(
        self, conversation_service, mock_memory_manager_instance, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """set_session_memory 以外のアクションのみの場合、セッションメモリは維持される。"""
        fake_session_memory = self._patch_session_memory(monkeypatch, conversation_service)
        meta = self._meta_block('{"actions": [{"type": "some_future_action", "value": "X"}]}')
        mock_chat = AsyncMock(return_value=f"返信です。\n\n{meta}")
        monkeypatch.setattr(conversation_service, "chat_to_llm", mock_chat)

        result = await conversation_service.run_conversation({})

        assert result == "返信です。"
        fake_session_memory.set.assert_not_called()
        fake_session_memory.clear.assert_not_called()

    async def test_other_action_coexists_with_set_session_memory(
        self, conversation_service, mock_memory_manager_instance, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """未知のアクションが混在していても set_session_memory は適用される。"""
        fake_session_memory = self._patch_session_memory(monkeypatch, conversation_service)
        meta = self._meta_block(
            '{"actions": ['
            '{"type": "some_future_action", "foo": 1}, '
            '{"type": "set_session_memory", "value": "健康ノート整理中"}'
            "]}"
        )
        mock_chat = AsyncMock(return_value=f"返信です。\n\n{meta}")
        monkeypatch.setattr(conversation_service, "chat_to_llm", mock_chat)

        result = await conversation_service.run_conversation({})

        assert result == "返信です。"
        fake_session_memory.set.assert_called_once_with("健康ノート整理中")

    async def test_legacy_session_memory_block_is_not_parsed(
        self, conversation_service, mock_memory_manager_instance, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """旧 ---SESSION_MEMORY--- ブロックはもう解釈されず、本文もそのまま残る。"""
        fake_session_memory = self._patch_session_memory(monkeypatch, conversation_service)
        raw = "返信です。\n\n---SESSION_MEMORY---\n作業中: XXX\n---END_SESSION_MEMORY---"
        mock_chat = AsyncMock(return_value=raw)
        monkeypatch.setattr(conversation_service, "chat_to_llm", mock_chat)

        result = await conversation_service.run_conversation({})

        assert result == raw
        fake_session_memory.set.assert_not_called()
        fake_session_memory.clear.assert_not_called()

    async def test_malformed_meta_block_leaves_session_memory_untouched(
        self, conversation_service, mock_memory_manager_instance, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """マーカーが壊れている場合、パース失敗として現状維持し、マーカーも保持される。"""
        fake_session_memory = self._patch_session_memory(monkeypatch, conversation_service)
        raw = '返信です。\n\n---META---\n{"actions": []}'
        mock_chat = AsyncMock(return_value=raw)
        monkeypatch.setattr(conversation_service, "chat_to_llm", mock_chat)

        result = await conversation_service.run_conversation({})

        assert result == raw
        fake_session_memory.set.assert_not_called()
        fake_session_memory.clear.assert_not_called()

    async def test_invalid_json_block_is_stripped_and_memory_untouched(
        self, conversation_service, mock_memory_manager_instance, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """JSON が壊れている場合はブロックを除去しつつセッションメモリは維持する。"""
        fake_session_memory = self._patch_session_memory(monkeypatch, conversation_service)
        meta = self._meta_block("これはJSONではない")
        mock_chat = AsyncMock(return_value=f"返信です。\n\n{meta}")
        monkeypatch.setattr(conversation_service, "chat_to_llm", mock_chat)

        result = await conversation_service.run_conversation({})

        assert result == "返信です。"
        fake_session_memory.set.assert_not_called()
        fake_session_memory.clear.assert_not_called()

    async def test_block_stripped_before_reauth_notice_concat(
        self, conversation_service, mock_memory_manager_instance, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """再認証通知がある場合も、META ブロックは通知連結前に除去される。"""
        fake_session_memory = self._patch_session_memory(monkeypatch, conversation_service)
        tool_response = {
            "content": None,
            "finish_reason": "tool_calls",
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "test_tool", "arguments": "{}"},
                }
            ],
            "raw_message": {"role": "assistant", "content": None, "tool_calls": []},
        }
        meta = self._meta_block(
            '{"actions": [{"type": "set_session_memory", "value": "作業中: ZZZ"}]}'
        )
        text_response = {
            "content": f"完了。\n\n{meta}",
            "finish_reason": "stop",
            "tool_calls": None,
            "raw_message": {"role": "assistant", "content": "完了。"},
        }
        mock_chat = AsyncMock(side_effect=[tool_response, text_response])
        monkeypatch.setattr(_tool_loop(), "chat_to_llm_with_tools", mock_chat)
        monkeypatch.setattr(_tool_loop(), "execute_tool_call", AsyncMock(return_value={
            "success": True,
            "tool_name": "test_tool",
            "memory_entry": None,
            "data": None,
            "error": None,
            "needs_auth": True,
            "needs_auth_list": [
                {"auth_service": "Google", "auth_url": "https://example.com/auth"},
            ],
        }))

        fake_tools = {"test_tool": {"schema": {}, "execute": AsyncMock()}}
        result = await conversation_service.run_conversation(fake_tools)

        assert "META" not in result
        assert result.startswith("完了。")
        assert "再認証が必要です" in result
        fake_session_memory.set.assert_called_once_with("作業中: ZZZ")

    async def test_max_iterations_path_does_not_touch_session_memory(
        self, conversation_service, mock_memory_manager_instance, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """最大イテレーション到達時の固定メッセージは META 処理の対象外。"""
        fake_session_memory = self._patch_session_memory(monkeypatch, conversation_service)
        tool_response = {
            "content": None,
            "finish_reason": "tool_calls",
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "test_tool", "arguments": "{}"},
                }
            ],
            "raw_message": {"role": "assistant", "content": None, "tool_calls": []},
        }
        mock_chat = AsyncMock(return_value=tool_response)
        monkeypatch.setattr(_tool_loop(), "chat_to_llm_with_tools", mock_chat)
        monkeypatch.setattr(_tool_loop(), "execute_tool_call", AsyncMock(return_value={
            "success": True, "tool_name": "test_tool", "memory_entry": "ok", "data": None, "error": None
        }))

        fake_tools = {"test_tool": {"schema": {}, "execute": AsyncMock()}}
        result = await conversation_service.run_conversation(fake_tools)

        assert result == "ツール呼び出しの上限に達しました。処理を中断しました。"
        fake_session_memory.set.assert_not_called()
        fake_session_memory.clear.assert_not_called()


# ---------------------------------------------------------------------------
# TestBuildToolContext
# ---------------------------------------------------------------------------


class TestBuildToolContext:
    """`build_tool_context()` が登録済みプロバイダを展開することのテスト。"""

    @pytest.fixture(autouse=True)
    def providers(self, conversation_service, make_extension, use_extensions):
        """ツール実行 context プロバイダを拡張として差し込むヘルパーを返す。"""
        def _register(**providers):
            use_extensions(make_extension("context-pack", tool_context_providers=providers))

        use_extensions()
        return _register

    def test_registered_providers_are_expanded_into_context(
        self, conversation_service, providers, mock_cfg: MagicMock
    ) -> None:
        """登録されたプロバイダの戻り値がそのキー名で context に入る。"""
        obsidian = MagicMock()
        bitbucket = MagicMock()
        providers(obsidian_client=lambda: obsidian, bitbucket_client=lambda: bitbucket)

        context = conversation_service.build_tool_context()

        assert context == {
            "obsidian_client": obsidian,
            "bitbucket_client": bitbucket,
        }

    def test_failing_provider_only_drops_its_own_key(
        self, conversation_service, providers, mock_cfg: MagicMock
    ) -> None:
        """プロバイダが例外を送出しても、そのキーが欠けるだけで他は残る。"""

        def _raise():
            raise Exception("not configured")

        healthy = MagicMock()
        providers(obsidian_client=_raise)
        providers(bitbucket_client=lambda: healthy)

        context = conversation_service.build_tool_context()

        assert "obsidian_client" not in context
        assert context["bitbucket_client"] is healthy

    def test_no_providers_returns_empty_context(
        self, conversation_service, providers, mock_cfg: MagicMock
    ) -> None:
        """プロバイダ未登録（コア単体起動相当）でも例外を出さず context は空になる。"""
        mock_cfg.media_base_url = "http://lilla.example"

        context = conversation_service.build_tool_context()

        assert context == {}
        assert "media_base_url" not in context

    def test_media_base_url_is_injected_via_provider(
        self, conversation_service, providers, mock_cfg: MagicMock
    ) -> None:
        """media_base_url は拡張が登録したプロバイダ経由で context に入る。"""
        repo = MagicMock()
        providers(
            current_media_repo=lambda: repo,
            media_base_url=lambda: mock_cfg.media_base_url,
        )
        mock_cfg.media_base_url = "http://lilla.example"

        context = conversation_service.build_tool_context()

        assert context["current_media_repo"] is repo
        assert context["media_base_url"] == "http://lilla.example"

    def test_media_base_url_key_exists_even_when_empty(
        self, conversation_service, providers, mock_cfg: MagicMock
    ) -> None:
        """設定値が空文字でもプロバイダが登録されていればキー自体は存在する。"""
        providers(media_base_url=lambda: mock_cfg.media_base_url)
        mock_cfg.media_base_url = ""

        context = conversation_service.build_tool_context()

        assert context == {"media_base_url": ""}

    def test_providers_are_reevaluated_on_each_call(
        self, conversation_service, providers, mock_cfg: MagicMock
    ) -> None:
        """プロバイダは呼び出しのたびに評価される（レジストリは値をキャッシュしない）。"""
        provider = MagicMock(side_effect=["1回目", "2回目"])
        providers(obsidian_client=provider)

        assert conversation_service.build_tool_context()["obsidian_client"] == "1回目"
        assert conversation_service.build_tool_context()["obsidian_client"] == "2回目"


class TestClientTypeDispatch:
    """`client_type` による「対話クライアント / task」の振り分けのテスト。

    コアが列挙する非対話の種別は "task" だけで、それ以外はすべて対話
    クライアントとして扱う（ツール一時無効化と `conversation_prompt` の付与）。
    """

    @pytest.fixture
    def fake_tools(self) -> dict:
        """`run_conversation` に渡すツールレジストリのダミー。"""
        return {"test_tool": {"schema": {}, "execute": AsyncMock()}}

    @pytest.fixture
    def calls(
        self, conversation_service, monkeypatch: pytest.MonkeyPatch
    ) -> dict[str, AsyncMock]:
        """LLM 呼び出し 2 経路をモックに差し替えて返す。

        `llm_tools` が空になった場合は `chat_to_llm`（非ストリーム）へ
        フォールバックするため、どちらが呼ばれたかでツール無効化を判定できる。
        """
        without_tools = AsyncMock(return_value="fallback reply")
        with_tools = AsyncMock(return_value={
            "content": "tool loop reply",
            "finish_reason": "stop",
            "tool_calls": None,
            "raw_message": {"role": "assistant", "content": "tool loop reply"},
        })
        monkeypatch.setattr(conversation_service, "chat_to_llm", without_tools)
        monkeypatch.setattr(_tool_loop(), "chat_to_llm_with_tools", with_tools)
        return {"without_tools": without_tools, "with_tools": with_tools}

    def _set_tools_disabled(
        self, conversation_service, monkeypatch: pytest.MonkeyPatch, disabled: bool
    ) -> None:
        """`is_tools_disabled` の戻り値を差し替える。"""
        monkeypatch.setattr(
            conversation_service, "is_tools_disabled", lambda: disabled
        )

    def _extra_prompt(self, mock_memory_manager_instance: MagicMock) -> str:
        """`build_system_prompt` に渡された `extra_prompt` を取り出す。"""
        return mock_memory_manager_instance.build_system_prompt.call_args.kwargs[
            "extra_prompt"
        ]

    # --- ツール一時無効化（!disable_tools）の効き先 ---

    @pytest.mark.parametrize("client_type", ["discord", "lilla-client", "future-client"])
    async def test_tools_disabled_clears_tools_for_conversational_clients(
        self,
        conversation_service,
        calls: dict[str, AsyncMock],
        fake_tools: dict,
        monkeypatch: pytest.MonkeyPatch,
        client_type: str,
    ) -> None:
        """対話クライアントでは llm_tools が空になる（"task" 以外はすべて対象）。"""
        self._set_tools_disabled(conversation_service, monkeypatch, True)

        await conversation_service.run_conversation(fake_tools, client_type=client_type)

        calls["without_tools"].assert_awaited_once()
        calls["with_tools"].assert_not_awaited()

    async def test_tools_disabled_does_not_clear_tools_for_task(
        self,
        conversation_service,
        calls: dict[str, AsyncMock],
        fake_tools: dict,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """task 実行では is_tools_disabled() が True でも llm_tools は空にならない。"""
        self._set_tools_disabled(conversation_service, monkeypatch, True)

        await conversation_service.run_conversation(fake_tools, client_type="task")

        calls["with_tools"].assert_awaited_once()
        calls["without_tools"].assert_not_awaited()

    @pytest.mark.parametrize(
        "client_type", ["discord", "lilla-client", "future-client", "task"]
    )
    async def test_tools_kept_when_not_disabled(
        self,
        conversation_service,
        calls: dict[str, AsyncMock],
        fake_tools: dict,
        monkeypatch: pytest.MonkeyPatch,
        client_type: str,
    ) -> None:
        """ツール無効化が OFF なら client_type によらず llm_tools は保たれる。"""
        self._set_tools_disabled(conversation_service, monkeypatch, False)

        await conversation_service.run_conversation(fake_tools, client_type=client_type)

        calls["with_tools"].assert_awaited_once()
        calls["without_tools"].assert_not_awaited()

    # --- conversation_prompt の付与先 ---

    @pytest.mark.parametrize("client_type", ["discord", "lilla-client", "future-client"])
    async def test_conversation_prompt_added_for_conversational_clients(
        self,
        conversation_service,
        calls: dict[str, AsyncMock],
        fake_tools: dict,
        mock_cfg: MagicMock,
        mock_memory_manager_instance: MagicMock,
        client_type: str,
    ) -> None:
        """対話クライアントには conversation_prompt が付与される。"""
        mock_cfg.load_conversation_prompt = AsyncMock(return_value="会話プロンプト")

        await conversation_service.run_conversation(fake_tools, client_type=client_type)

        assert self._extra_prompt(mock_memory_manager_instance) == "会話プロンプト"

    async def test_conversation_prompt_omitted_for_task(
        self,
        conversation_service,
        calls: dict[str, AsyncMock],
        fake_tools: dict,
        mock_cfg: MagicMock,
        mock_memory_manager_instance: MagicMock,
    ) -> None:
        """task 実行には conversation_prompt を付与しない（空文字列）。"""
        mock_cfg.load_conversation_prompt = AsyncMock(return_value="会話プロンプト")

        await conversation_service.run_conversation(fake_tools, client_type="task")

        assert self._extra_prompt(mock_memory_manager_instance) == ""


class TestConversationStartHook:
    """`run_conversation` 冒頭の会話開始フック呼び出しのテスト。"""

    @pytest.fixture(autouse=True)
    def _isolate_hooks(self, conversation_service, make_extension, use_extensions):
        """会話開始フックを拡張として差し込むヘルパーを返す。"""
        def _register(**hooks):
            use_extensions(make_extension("hook-pack", conversation_start_hooks=hooks))

        use_extensions()
        return _register

    @pytest.fixture
    def mock_chat(self, conversation_service, monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
        """ツールなし経路（chat_to_llm）をモックに差し替える。"""
        mock = AsyncMock(return_value="返答")
        monkeypatch.setattr(conversation_service, "chat_to_llm", mock)
        return mock

    async def test_registered_hook_receives_conversation_context(
        self, conversation_service, _isolate_hooks, mock_chat: AsyncMock
    ) -> None:
        """登録済みフックは `ConversationContext` 1 つを渡して await される。"""
        from lilla_core.core.extension import ConversationContext

        hook = AsyncMock()
        _isolate_hooks(**{"lilla-client": [hook]})
        client_state = {MagicMock()}

        await conversation_service.run_conversation(
            {}, client_type="lilla-client", client_state=client_state, llm_name="grok"
        )

        hook.assert_awaited_once()
        (ctx,), _ = hook.await_args
        assert isinstance(ctx, ConversationContext)
        assert ctx.client_type == "lilla-client"
        assert ctx.client_state is client_state
        assert ctx.llm_name == "grok"
        assert ctx.discord_channel_id is None

    async def test_context_client_state_is_none_when_omitted(
        self, conversation_service, _isolate_hooks, mock_chat: AsyncMock
    ) -> None:
        """client_state が渡されなければ context の client_state は None。"""
        hook = AsyncMock()
        _isolate_hooks(**{"lilla-client": [hook]})

        await conversation_service.run_conversation({}, client_type="lilla-client")

        (ctx,), _ = hook.await_args
        assert ctx.client_state is None

    async def test_multiple_hooks_run_in_registered_order(
        self, conversation_service, _isolate_hooks, mock_chat: AsyncMock
    ) -> None:
        """同じ client_type の複数フックは登録順に await される。"""
        order = []
        first = AsyncMock(side_effect=lambda ctx: order.append("first"))
        second = AsyncMock(side_effect=lambda ctx: order.append("second"))
        _isolate_hooks(**{"lilla-client": [first, second]})

        await conversation_service.run_conversation({}, client_type="lilla-client")

        assert order == ["first", "second"]

    async def test_failing_hook_does_not_stop_later_hooks(
        self, conversation_service, _isolate_hooks, mock_chat: AsyncMock
    ) -> None:
        """先のフックが例外を出しても後続のフックは実行される。"""
        failing = AsyncMock(side_effect=RuntimeError("boom"))
        later = AsyncMock()
        _isolate_hooks(**{"lilla-client": [failing, later]})

        result = await conversation_service.run_conversation({}, client_type="lilla-client")

        later.assert_awaited_once()
        assert result == "返答"

    @pytest.mark.parametrize("client_type", ["discord", "task"])
    async def test_hook_not_called_for_other_client_types(
        self, conversation_service, _isolate_hooks, mock_chat: AsyncMock, client_type: str
    ) -> None:
        """別の client_type に登録されたフックは呼ばれない。"""
        hook = AsyncMock()
        _isolate_hooks(**{"lilla-client": [hook]})

        await conversation_service.run_conversation({}, client_type=client_type)

        hook.assert_not_awaited()

    @pytest.mark.parametrize("client_type", ["lilla-client", "discord", "task"])
    async def test_no_hook_registered_does_not_raise(
        self, conversation_service, _isolate_hooks, mock_chat: AsyncMock, client_type: str
    ) -> None:
        """フック未登録（コア単体起動相当）でも例外を出さず通常どおり応答する。"""
        result = await conversation_service.run_conversation({}, client_type=client_type)

        assert result == "返答"

    async def test_hook_exception_does_not_break_conversation(
        self, conversation_service, _isolate_hooks, mock_chat: AsyncMock
    ) -> None:
        """フックが例外を送出しても run_conversation は通常どおり返答を返す。"""
        hook = AsyncMock(side_effect=RuntimeError("フック失敗"))
        _isolate_hooks(**{"lilla-client": [hook]})

        result = await conversation_service.run_conversation({}, client_type="lilla-client")

        hook.assert_awaited_once()
        assert result == "返答"


class TestSystemPromptChannelContext:
    """`discord_channel_id` がシステムプロンプト組み立てへ渡ることを検証する。"""

    async def test_channel_id_forwarded_to_build_system_prompt(
        self, conversation_service, mock_memory_manager_instance,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(conversation_service, "chat_to_llm", AsyncMock(return_value="ok"))

        await conversation_service.run_conversation({}, discord_channel_id=100)

        kwargs = mock_memory_manager_instance.build_system_prompt.await_args.kwargs
        assert kwargs["discord_channel_id"] == 100

    async def test_channel_id_is_none_when_not_supplied(
        self, conversation_service, mock_memory_manager_instance,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """task 実行など Discord 以外の呼び出しでは None のまま渡る。"""
        monkeypatch.setattr(conversation_service, "chat_to_llm", AsyncMock(return_value="ok"))

        await conversation_service.run_conversation({}, client_type="task")

        kwargs = mock_memory_manager_instance.build_system_prompt.await_args.kwargs
        assert kwargs["discord_channel_id"] is None


class TestSkillListInjection:
    """`llm_load_skill` を LLM に渡す会話でだけスキル一覧の節を足すことを検証する。"""

    @pytest.fixture
    def tools(self) -> dict:
        """スキル読み込みツール（stem は利用者が決める名前）と別のツール。"""
        return {
            "my_skill_loader": {
                "schema": {"type": "function", "function": {"name": "my_skill_loader"}},
                "execute": AsyncMock(),
                "tool_config": {"type": "llm_load_skill", "max_skills": 7},
            },
            "other_tool": {
                "schema": {"type": "function", "function": {"name": "other_tool"}},
                "execute": AsyncMock(),
                "tool_config": {"type": "other_tool"},
            },
        }

    @pytest.fixture
    def section_builder(
        self, conversation_service, monkeypatch: pytest.MonkeyPatch
    ) -> AsyncMock:
        """一覧の組み立てと LLM 呼び出し・ツールの絞り込みを差し替える。"""
        from lilla_core.builtin_tools import llm_load_skill

        builder = AsyncMock(return_value="SKILL-SECTION")
        monkeypatch.setattr(llm_load_skill, "build_skill_list_section", builder)
        monkeypatch.setattr(
            conversation_service,
            "build_tools_param",
            lambda tools, client_type="discord", allowed_names=None: [
                entry["schema"]
                for name, entry in tools.items()
                if allowed_names is None or name in allowed_names
            ],
        )
        monkeypatch.setattr(conversation_service, "chat_to_llm", AsyncMock(return_value="ok"))
        monkeypatch.setattr(
            _tool_loop(),
            "chat_to_llm_with_tools",
            AsyncMock(return_value={
                "content": "ok", "tool_calls": None, "finish_reason": "stop",
                "raw_message": {"role": "assistant", "content": "ok"},
            }),
        )
        monkeypatch.setattr(conversation_service, "is_tools_disabled", lambda: False)
        return builder

    def _extra_sections(self, mock_memory_manager_instance: MagicMock) -> list[str]:
        return mock_memory_manager_instance.build_system_prompt.await_args.kwargs[
            "extra_sections"
        ]

    async def test_injected_when_tool_is_passed(
        self, conversation_service, mock_memory_manager_instance, section_builder, tools
    ) -> None:
        """渡すツールに含まれれば、その stem と YAML の設定で一覧を組み立てて足す。"""
        await conversation_service.run_conversation(tools)

        section_builder.assert_awaited_once_with(
            "my_skill_loader", tools["my_skill_loader"]["tool_config"]
        )
        assert self._extra_sections(mock_memory_manager_instance) == ["SKILL-SECTION"]

    async def test_not_injected_when_outside_set(
        self, conversation_service, mock_memory_manager_instance, section_builder, tools
    ) -> None:
        """セットに含まれないなら足さない。"""
        await conversation_service.run_conversation(tools, allowed_tool_names=["other_tool"])

        section_builder.assert_not_awaited()
        assert self._extra_sections(mock_memory_manager_instance) == [""]

    async def test_not_injected_without_tools(
        self, conversation_service, mock_memory_manager_instance, section_builder, tools
    ) -> None:
        """ツールなし（空の許可リスト・空のレジストリ）で LLM を呼ぶなら足さない。"""
        await conversation_service.run_conversation(tools, allowed_tool_names=[])
        await conversation_service.run_conversation({})

        section_builder.assert_not_awaited()
        assert self._extra_sections(mock_memory_manager_instance) == [""]

    async def test_not_injected_when_tools_disabled(
        self, conversation_service, mock_memory_manager_instance, section_builder, tools,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """`!disable_tools` 中は足さない。"""
        monkeypatch.setattr(conversation_service, "is_tools_disabled", lambda: True)

        await conversation_service.run_conversation(tools)

        section_builder.assert_not_awaited()
        assert self._extra_sections(mock_memory_manager_instance) == [""]

    async def test_main_set_is_resolved_before_prompt(
        self, conversation_service, mock_memory_manager_instance, section_builder, tools,
        mock_llm_tool_loader: MagicMock,
    ) -> None:
        """許可リスト省略時は `main` セットの展開結果で判定する。"""
        mock_llm_tool_loader.resolve_available_tools.side_effect = lambda e, t: ["other_tool"]

        await conversation_service.run_conversation(tools)

        section_builder.assert_not_awaited()


# ---------------------------------------------------------------------------
# TestPreToolCalls
# ---------------------------------------------------------------------------


class TestPreToolCalls:
    """`run_conversation` の `pre_tool_calls`（LLM を呼ぶ前のツールの事前実行）のテスト。"""

    @pytest.fixture
    def tools(self, conversation_service, monkeypatch: pytest.MonkeyPatch) -> dict:
        """関数名を持つ 2 つのツールと、許可リストで schema を絞る `build_tools_param`。"""
        monkeypatch.setattr(
            conversation_service,
            "build_tools_param",
            lambda x, client_type="discord", allowed_names=None: [
                entry["schema"]
                for name, entry in x.items()
                if allowed_names is None or name in allowed_names
            ],
        )
        return {
            name: {
                "schema": {"type": "function", "function": {"name": name, "parameters": {}}},
                "execute": AsyncMock(),
            }
            for name in ("climate", "light")
        }

    @pytest.fixture
    def sent_messages(self, conversation_service, monkeypatch: pytest.MonkeyPatch) -> list:
        """LLM へ送った messages を呼び出しごとに写して記録する（最終応答を返す）。"""
        sent: list = []

        async def _chat(messages, **kwargs):
            sent.append([dict(m) for m in messages])
            self.system_prompts.append(kwargs.get("system_prompt"))
            return {
                "content": "reply", "tool_calls": None, "finish_reason": "stop",
                "raw_message": {"role": "assistant", "content": "reply"},
            }

        self.system_prompts: list = []
        monkeypatch.setattr(_tool_loop(), "chat_to_llm_with_tools", _chat)
        return sent

    @pytest.fixture
    def history(self, mock_memory_manager_instance: MagicMock) -> None:
        mock_memory_manager_instance.load_conversation_history_with_timestamps.return_value = [
            {"role": "user", "content": "[May 04 09:10] focus"},
        ]

    async def test_results_go_to_end_of_system_prompt(
        self, conversation_service, tools, sent_messages, history,
        mock_llm_tool_loader: MagicMock, mock_memory_manager_instance: MagicMock,
    ) -> None:
        """書かれた順に実行し、結果の節をシステムプロンプトの末尾に足す。messages には積まない。"""
        results = [
            {"success": True, "tool_name": "climate", "data": "24C"},
            {"success": True, "tool_name": "light", "data": "on"},
        ]
        mock_llm_tool_loader.execute_tool_call.side_effect = results

        result = await conversation_service.run_conversation(
            tools,
            pre_tool_calls=[{"tool": "climate"}, {"tool": "light", "args": {"level": 3}}],
        )

        assert result == "reply"
        calls = mock_llm_tool_loader.execute_tool_call.await_args_list
        assert [(c.args[0], c.args[1]) for c in calls] == [("climate", {}), ("light", {"level": 3})]
        assert sent_messages[0] == [{"role": "user", "content": "[May 04 09:10] focus"}]
        tool_loop = _tool_loop()
        section = tool_loop.format_pre_tool_results([
            tool_loop.PreToolCallEntry("climate", {}, results[0]),
            tool_loop.PreToolCallEntry("light", {"level": 3}, results[1]),
        ], {})
        assert self.system_prompts[0] == f"test system prompt\n\n{section}"
        # 会話履歴へは保存しない
        mock_memory_manager_instance.add_conversation.assert_not_awaited()

    async def test_tool_outside_allowed_list_becomes_error_result(
        self, conversation_service, tools, sent_messages, history,
        mock_llm_tool_loader: MagicMock,
    ) -> None:
        """この回 LLM に渡さないツールは実行せず、エラーの結果として節に入れる。"""
        result = await conversation_service.run_conversation(
            tools,
            allowed_tool_names=["climate"],
            pre_tool_calls=[{"tool": "light"}, {"tool": "climate"}],
        )

        assert result == "reply"
        calls = mock_llm_tool_loader.execute_tool_call.await_args_list
        assert [c.args[0] for c in calls] == ["climate"]
        prompt = self.system_prompts[0]
        assert '<tool_result name="light"' in prompt
        assert "この会話で使えません" in prompt
        assert '<tool_result name="climate"' in prompt

    async def test_notifier_is_in_context(
        self, conversation_service, tools, sent_messages, history,
        mock_llm_tool_loader: MagicMock,
    ) -> None:
        """事前実行の context にも `tool_call_notifier` が載る（通知は execute_tool_call が行う）。"""
        notifier = AsyncMock()

        await conversation_service.run_conversation(
            tools, pre_tool_calls=[{"tool": "climate"}], tool_call_notifier=notifier
        )

        context = mock_llm_tool_loader.execute_tool_call.await_args.args[3]
        assert context["_tool_call_notifier"] is notifier

    async def test_not_counted_in_iteration_limit(
        self, conversation_service, tools, history,
        mock_llm_tool_loader: MagicMock, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """事前実行の件数は往復回数の上限（3）に数えない。"""
        conversation_service._config.llm.on_tool_call_limit = "message"
        tool_response = {
            "content": None, "finish_reason": "tool_calls",
            "tool_calls": [{
                "id": "call_1", "type": "function",
                "function": {"name": "climate", "arguments": "{}"},
            }],
            "raw_message": {"role": "assistant", "content": None, "tool_calls": []},
        }
        mock_chat = AsyncMock(return_value=tool_response)
        monkeypatch.setattr(_tool_loop(), "chat_to_llm_with_tools", mock_chat)

        await conversation_service.run_conversation(
            tools, pre_tool_calls=[{"tool": "climate"}] * 5
        )

        assert mock_chat.call_count == 3
        assert mock_llm_tool_loader.execute_tool_call.await_count == 5 + 3

    async def test_ignored_with_warning_without_tools(
        self, conversation_service, tools, history,
        mock_llm_tool_loader: MagicMock, caplog: pytest.LogCaptureFixture,
    ) -> None:
        """ツールなしの会話では実行せず WARNING ログを出す。"""
        with caplog.at_level("WARNING"):
            await conversation_service.run_conversation(
                tools, allowed_tool_names=[], pre_tool_calls=[{"tool": "climate"}]
            )

        mock_llm_tool_loader.execute_tool_call.assert_not_awaited()
        assert any("pre tool call" in r.getMessage() for r in caplog.records)

    @pytest.mark.parametrize("pre_tool_calls", [None, []])
    async def test_absent_keeps_previous_behavior(
        self, conversation_service, tools, sent_messages, history,
        mock_llm_tool_loader: MagicMock, pre_tool_calls,
    ) -> None:
        """渡さない・空リストなら何も実行せず、履歴だけで LLM を呼ぶ。"""
        await conversation_service.run_conversation(tools, pre_tool_calls=pre_tool_calls)

        mock_llm_tool_loader.execute_tool_call.assert_not_awaited()
        assert sent_messages[0] == [{"role": "user", "content": "[May 04 09:10] focus"}]
        assert self.system_prompts[0] == "test system prompt"

    async def test_pre_called_tools_are_passed_to_resolver(
        self, conversation_service, tools, sent_messages, history,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """実行した事前実行のツール名は、最初の LLM 呼び出しから resolver に渡る（エラー分は除く）。"""
        mock_resolve = AsyncMock(return_value="concrete")
        monkeypatch.setattr(conversation_service, "resolve_llm_name", mock_resolve)

        await conversation_service.run_conversation(
            tools, pre_tool_calls=[{"tool": "climate"}, {"tool": "missing"}]
        )

        assert mock_resolve.await_args_list[0].kwargs["called_tool_names"] == ("climate",)


    async def test_section_is_used_for_summary_and_rewrite(
        self, conversation_service, tools, history, mock_cfg: MagicMock,
        mock_llm_tool_loader: MagicMock, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """書き直しと打ち切り時のまとめの LLM 呼び出しにも同じ節が付く。"""
        mock_cfg.llm.providers = {
            "first": MagicMock(final_reply_provider="main"),
            "main": MagicMock(final_reply_provider=None),
        }
        conversation_service._config.llm.on_tool_call_limit = "summarize"
        monkeypatch.setattr(
            _tool_loop(), "get_config", lambda: conversation_service._config
        )
        monkeypatch.setattr(
            conversation_service, "resolve_llm_name", AsyncMock(return_value="first")
        )
        final = {
            "content": "draft", "tool_calls": None, "finish_reason": "stop",
            "raw_message": {"role": "assistant", "content": "draft"},
        }
        call = [{"id": "c1", "type": "function", "function": {"name": "climate", "arguments": "{}"}}]
        tool_response = {
            "content": None, "tool_calls": call, "finish_reason": "tool_calls",
            "raw_message": {"role": "assistant", "content": None, "tool_calls": call},
        }
        summary = dict(final, content="summary")
        responses = iter([final])

        async def _chat(messages, **kwargs):
            if kwargs.get("tools") is None:
                return summary
            return next(responses, tool_response)

        mock_chat = AsyncMock(side_effect=_chat)
        monkeypatch.setattr(_tool_loop(), "chat_to_llm_with_tools", mock_chat)

        reply = await conversation_service.run_conversation(
            tools, pre_tool_calls=[{"tool": "climate"}], max_tool_call_iterations=2
        )

        assert reply == "summary"
        used = [(c.kwargs["llm_name"], c.kwargs.get("tools") is None) for c in mock_chat.call_args_list]
        assert used[0] == ("first", False)
        assert used[1] == ("main", False)
        assert used[-1] == ("main", True)
        prompts = [c.kwargs["system_prompt"] for c in mock_chat.call_args_list]
        assert all(p.startswith("test system prompt\n\n<pre_tool_results ") for p in prompts)
        assert all(p.endswith("</pre_tool_results>") for p in prompts)


# ---------------------------------------------------------------------------
# TestReselectAfterFailure
# ---------------------------------------------------------------------------


class TestReselectAfterFailure:
    """LLM 呼び出しの失敗後に resolver で別プロバイダーへ選び直すこと（#393）。"""

    @staticmethod
    def _error(provider: str, status: int = 429):
        """送信の失敗を表す `LLMError` を作る。"""
        from lilla_core.core.exceptions import LLMError

        return LLMError("boom", provider_name=provider, error_kind="http", status=status)

    @staticmethod
    def _final(content: str = "done") -> dict:
        """ツールを呼ばない最終応答。"""
        return {
            "content": content, "tool_calls": None, "finish_reason": "stop",
            "raw_message": {"role": "assistant", "content": content},
        }

    @staticmethod
    def _tool_response() -> dict:
        """ツール `t` を 1 回呼ぶ応答。"""
        calls = [{"id": "c1", "function": {"name": "t", "arguments": "{}"}}]
        return {
            "content": None, "tool_calls": calls, "finish_reason": "tool_calls",
            "raw_message": {"role": "assistant", "content": None, "tool_calls": calls},
        }

    def _patch_resolver(self, conversation_service, monkeypatch, choose):
        """通常の展開は `first` を返し、失敗後の呼び直しは `choose(kwargs)` に任せる。"""
        monkeypatch.setattr(
            conversation_service, "resolve_llm_name", AsyncMock(return_value="first")
        )
        reselect = AsyncMock(side_effect=lambda name, error, **kw: choose(kw))
        monkeypatch.setattr(conversation_service, "reselect_llm_name", reselect)
        return reselect

    async def test_no_tools_call_is_resent_to_reselected_provider(
        self, conversation_service, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """ツールなしの 1 回呼び出しでも、失敗したら選び直した先へ同じ履歴を送る。"""
        mock_chat = AsyncMock(side_effect=[self._error("first"), "from second"])
        monkeypatch.setattr(conversation_service, "chat_to_llm", mock_chat)
        reselect = self._patch_resolver(conversation_service, monkeypatch, lambda kw: "second")

        reply = await conversation_service.run_conversation({}, llm_name="router")

        assert reply == "from second"
        assert [c.kwargs["llm_name"] for c in mock_chat.call_args_list] == ["first", "second"]
        assert mock_chat.call_args_list[0].args == mock_chat.call_args_list[1].args
        kwargs = reselect.call_args.kwargs
        assert reselect.call_args.args[0] == "router"
        assert kwargs["failed_provider"] == "first"
        assert kwargs["reselection"] == 1

    async def test_tool_loop_reselects_mid_loop(
        self, conversation_service, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """ツールループ途中の呼び出しが失敗しても、同じメッセージ列を選び直した先へ送る。"""
        mock_with_tools = AsyncMock(
            side_effect=[self._tool_response(), self._error("first", 503), self._final("ok")]
        )
        monkeypatch.setattr(_tool_loop(), "chat_to_llm_with_tools", mock_with_tools)
        monkeypatch.setattr(
            _tool_loop(), "execute_tool_call",
            AsyncMock(return_value={"success": True, "tool_name": "t", "memory_entry": "r"}),
        )
        reselect = self._patch_resolver(conversation_service, monkeypatch, lambda kw: "second")

        reply = await conversation_service.run_conversation({"t": {}}, llm_name="router")

        assert reply == "ok"
        used = [c.kwargs["llm_name"] for c in mock_with_tools.call_args_list]
        assert used == ["first", "first", "second"]
        assert reselect.call_args.kwargs["called_tool_names"] == ("t",)
        assert reselect.call_args.kwargs["failed_provider"] == "first"

    async def test_reselected_provider_becomes_previous_provider(
        self, conversation_service, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """送り直して応答したプロバイダーが、次の展開の `previous_provider` になる。"""
        mock_with_tools = AsyncMock(
            side_effect=[self._error("first"), self._tool_response(), self._final()]
        )
        monkeypatch.setattr(_tool_loop(), "chat_to_llm_with_tools", mock_with_tools)
        monkeypatch.setattr(
            _tool_loop(), "execute_tool_call",
            AsyncMock(return_value={"success": True, "tool_name": "t", "memory_entry": "r"}),
        )
        resolve = AsyncMock(side_effect=lambda name, **kw: kw.get("previous_provider") or "first")
        monkeypatch.setattr(conversation_service, "resolve_llm_name", resolve)
        monkeypatch.setattr(
            conversation_service, "reselect_llm_name", AsyncMock(return_value="second")
        )

        await conversation_service.run_conversation({"t": {}}, llm_name="router")

        assert resolve.call_args_list[1].kwargs["previous_provider"] == "second"
        used = [c.kwargs["llm_name"] for c in mock_with_tools.call_args_list]
        assert used == ["first", "second", "second"]

    async def test_none_from_reselect_raises_original_error(
        self, conversation_service, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """呼び直しが `None` なら送り直さず、元のエラーで終わる。"""
        error = self._error("first")
        mock_chat = AsyncMock(side_effect=error)
        monkeypatch.setattr(conversation_service, "chat_to_llm", mock_chat)
        self._patch_resolver(conversation_service, monkeypatch, lambda kw: None)

        with pytest.raises(type(error)) as exc_info:
            await conversation_service.run_conversation({}, llm_name="router")

        assert exc_info.value is error
        assert mock_chat.await_count == 1

    async def test_reselection_count_is_passed_per_call(
        self, conversation_service, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """続けて失敗すると選び直しの回数が増え、`None` が返った時点の失敗で終わる。"""
        errors = [self._error("first"), self._error("second"), self._error("third")]
        mock_chat = AsyncMock(side_effect=errors)
        monkeypatch.setattr(conversation_service, "chat_to_llm", mock_chat)
        choices = iter(["second", "third", None])
        reselect = self._patch_resolver(conversation_service, monkeypatch, lambda kw: next(choices))

        with pytest.raises(type(errors[0])) as exc_info:
            await conversation_service.run_conversation({}, llm_name="router")

        assert exc_info.value is errors[2]
        assert [c.kwargs["reselection"] for c in reselect.call_args_list] == [1, 2, 3]
        assert [c.kwargs["failed_provider"] for c in reselect.call_args_list] == [
            "first", "second", "third",
        ]

    async def test_final_reply_provider_rewrite_is_not_reselected(
        self, conversation_service, mock_cfg: MagicMock, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """`final_reply_provider` の書き直しの失敗は選び直さず、そのままエラーになる。"""
        local = MagicMock(final_reply_provider="main")
        main = MagicMock(final_reply_provider=None)
        mock_cfg.llm.providers = {"first": local, "main": main}
        error = self._error("main")
        mock_with_tools = AsyncMock(side_effect=[self._final("draft"), error])
        monkeypatch.setattr(_tool_loop(), "chat_to_llm_with_tools", mock_with_tools)
        reselect = self._patch_resolver(conversation_service, monkeypatch, lambda kw: "second")

        with pytest.raises(type(error)):
            await conversation_service.run_conversation({"t": {}}, llm_name="router")

        reselect.assert_not_awaited()
