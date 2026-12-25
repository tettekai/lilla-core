"""core/error_notify.py のテスト。"""
from __future__ import annotations

import logging
from unittest.mock import AsyncMock, MagicMock

import pytest

from lilla_core.core import error_notify


def _make_bot(channel_id: int | None = 111) -> tuple[MagicMock, MagicMock]:
    """エラーチャンネルを ID で解決できる bot モックと、そのチャンネルモックを返す。"""
    channel = MagicMock()
    channel.send = AsyncMock()
    bot = MagicMock()
    bot.get_channel.side_effect = lambda cid: channel if cid == channel_id else None
    return bot, channel


def _patch_config(
    monkeypatch: pytest.MonkeyPatch,
    error_channel_id: str | None,
    info_channel_id: str | None = None,
) -> None:
    """error_notify が関数内で import する get_config を差し替える。"""
    from lilla_core.core import config as core_config

    config = MagicMock()
    config.discord.error_channel_id = error_channel_id
    config.discord.info_channel_id = info_channel_id
    monkeypatch.setattr(core_config, "get_config", lambda: config)


def _make_two_channel_bot() -> tuple[MagicMock, MagicMock, MagicMock]:
    """エラー通知チャンネル（111）とお知らせチャンネル（222）を解決できる bot モックを返す。"""
    error_channel = MagicMock()
    error_channel.send = AsyncMock()
    info_channel = MagicMock()
    info_channel.send = AsyncMock()
    channels = {111: error_channel, 222: info_channel}
    bot = MagicMock()
    bot.get_channel.side_effect = lambda cid: channels.get(cid)
    return bot, error_channel, info_channel


class TestNotifyError:
    async def test_sends_to_error_channel(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """error_channel_id にコンテキストとエラー内容を連結して送信する。"""
        _patch_config(monkeypatch, "111")
        bot, channel = _make_bot()

        await error_notify.notify_error(bot, "テスト処理エラー", "boom")

        channel.send.assert_called_once_with("テスト処理エラー: boom")

    async def test_logs_error(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        """ERROR ログにコンテキストとエラー内容を出力する。"""
        _patch_config(monkeypatch, "111")
        bot, _ = _make_bot()

        with caplog.at_level(logging.ERROR, logger="lilla_core.core.error_notify"):
            await error_notify.notify_error(bot, "テスト処理エラー", "boom")

        assert any(
            r.levelno == logging.ERROR and "テスト処理エラー: boom" in r.getMessage()
            for r in caplog.records
        )

    async def test_exception_logs_traceback(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        """例外を渡した場合はトレースバックもログに残す。"""
        _patch_config(monkeypatch, "111")
        bot, channel = _make_bot()

        with caplog.at_level(logging.ERROR, logger="lilla_core.core.error_notify"):
            await error_notify.notify_error(bot, "DB操作エラー", ValueError("boom"))

        record = next(r for r in caplog.records if r.levelno == logging.ERROR)
        assert record.exc_info is not None
        channel.send.assert_called_once_with("DB操作エラー: boom")

    async def test_no_error_channel_configured_only_warns(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        """error_channel_id 未設定なら WARNING ログのみでクラッシュしない。"""
        _patch_config(monkeypatch, None)
        bot, channel = _make_bot()

        with caplog.at_level(logging.WARNING, logger="lilla_core.core.error_notify"):
            await error_notify.notify_error(bot, "テスト処理エラー", "boom")

        channel.send.assert_not_called()
        assert any(r.levelno == logging.WARNING for r in caplog.records)

    async def test_channel_not_found_only_warns(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        """設定された ID のチャンネルが見つからない場合も WARNING ログのみ。"""
        _patch_config(monkeypatch, "111")
        bot, channel = _make_bot(channel_id=222)

        with caplog.at_level(logging.WARNING, logger="lilla_core.core.error_notify"):
            await error_notify.notify_error(bot, "テスト処理エラー", "boom")

        channel.send.assert_not_called()
        assert any("Error channel not found" in r.message for r in caplog.records)

    async def test_invalid_channel_id_only_warns(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        """error_channel_id が整数に変換できない場合も WARNING ログのみ。"""
        _patch_config(monkeypatch, "not-a-number")
        bot, channel = _make_bot()

        with caplog.at_level(logging.WARNING, logger="lilla_core.core.error_notify"):
            await error_notify.notify_error(bot, "テスト処理エラー", "boom")

        channel.send.assert_not_called()
        assert any("Error channel ID is invalid" in r.message for r in caplog.records)

    async def test_bot_is_none_only_warns(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        """bot が None でも例外を投げない。"""
        _patch_config(monkeypatch, "111")

        with caplog.at_level(logging.WARNING, logger="lilla_core.core.error_notify"):
            await error_notify.notify_error(None, "テスト処理エラー", "boom")

        assert any(r.levelno == logging.WARNING for r in caplog.records)

    async def test_send_failure_is_swallowed(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Discord 送信に失敗しても例外を投げず WARNING ログに留める。"""
        _patch_config(monkeypatch, "111")
        bot, channel = _make_bot()
        channel.send = AsyncMock(side_effect=Exception("send failed"))

        with caplog.at_level(logging.WARNING, logger="lilla_core.core.error_notify"):
            await error_notify.notify_error(bot, "テスト処理エラー", "boom")

        assert any("Failed to notify error channel" in r.message for r in caplog.records)


#: お知らせ（INFO / WARNING）の関数と、それぞれが出すログのレベル。
_NOTICE_FUNCTIONS = [
    pytest.param("notify_warning", logging.WARNING, id="warning"),
    pytest.param("notify_info", logging.INFO, id="info"),
]


@pytest.mark.parametrize(("func_name", "level"), _NOTICE_FUNCTIONS)
class TestNotifyNotice:
    """`notify_warning` / `notify_info`（お知らせチャンネルへの通知）。"""

    async def test_sends_message_with_attachment_to_info_channel(
        self, monkeypatch: pytest.MonkeyPatch, func_name: str, level: int
    ) -> None:
        """本文と、テキストの添付ファイルをお知らせチャンネルへ送り、エラー通知チャンネルへは送らない。"""
        _patch_config(monkeypatch, "111", "222")
        bot, error_channel, info_channel = _make_two_channel_bot()

        await getattr(error_notify, func_name)(
            bot, "変更", attachment_name="x.patch", attachment_text="-a\n"
        )

        args, kwargs = info_channel.send.call_args
        assert args == ("変更",)
        assert kwargs["file"].filename == "x.patch"
        assert kwargs["file"].fp.read() == b"-a\n"
        error_channel.send.assert_not_called()

    async def test_without_attachment_logs_at_its_level(
        self,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
        func_name: str,
        level: int,
    ) -> None:
        """添付が無ければ本文だけを送り、関数ごとのレベルでログにも出す。"""
        _patch_config(monkeypatch, "111", "222")
        bot, _, info_channel = _make_two_channel_bot()

        with caplog.at_level(logging.INFO, logger="lilla_core.core.error_notify"):
            await getattr(error_notify, func_name)(bot, "注意")

        info_channel.send.assert_called_once_with("注意")
        levels = {r.levelno for r in caplog.records if r.getMessage() == "注意"}
        assert levels == {level}

    async def test_long_message_is_cut(
        self, monkeypatch: pytest.MonkeyPatch, func_name: str, level: int
    ) -> None:
        """Discord の上限を超える本文は切り詰める。"""
        _patch_config(monkeypatch, None, "222")
        bot, _, info_channel = _make_two_channel_bot()

        await getattr(error_notify, func_name)(bot, "x" * 3000)

        assert len(info_channel.send.call_args.args[0]) == 2000

    async def test_info_channel_unset_does_not_fall_back_to_error_channel(
        self,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
        func_name: str,
        level: int,
    ) -> None:
        """info_channel_id が未設定なら、エラー通知チャンネルが設定されていても Discord へ出さない。"""
        _patch_config(monkeypatch, "111", None)
        bot, error_channel, info_channel = _make_two_channel_bot()

        with caplog.at_level(logging.INFO, logger="lilla_core.core.error_notify"):
            await getattr(error_notify, func_name)(
                bot, "注意", attachment_name="a.txt", attachment_text="x"
            )

        error_channel.send.assert_not_called()
        info_channel.send.assert_not_called()
        bot.get_channel.assert_not_called()
        assert any(r.levelno == level and r.getMessage() == "注意" for r in caplog.records)
        assert any("info channel is not configured" in r.getMessage() for r in caplog.records)

    async def test_send_failure_is_swallowed(
        self, monkeypatch: pytest.MonkeyPatch, func_name: str, level: int
    ) -> None:
        """送信に失敗しても例外を投げない。"""
        _patch_config(monkeypatch, None, "222")
        bot, _, info_channel = _make_two_channel_bot()
        info_channel.send = AsyncMock(side_effect=Exception("send failed"))

        await getattr(error_notify, func_name)(
            bot, "注意", attachment_name="a.txt", attachment_text="x"
        )


class TestNotifyErrorRouting:
    """`notify_error` の送信先がお知らせチャンネルと混ざらないこと。"""

    async def test_sends_only_to_error_channel(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """両方設定されていても、ERROR はエラー通知チャンネルだけへ送る。"""
        _patch_config(monkeypatch, "111", "222")
        bot, error_channel, info_channel = _make_two_channel_bot()

        await error_notify.notify_error(bot, "処理エラー", "boom")

        error_channel.send.assert_called_once_with("処理エラー: boom")
        info_channel.send.assert_not_called()

    async def test_error_channel_unset_does_not_fall_back_to_info_channel(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """error_channel_id が未設定なら、お知らせチャンネルが設定されていても Discord へ出さない。"""
        _patch_config(monkeypatch, None, "222")
        bot, error_channel, info_channel = _make_two_channel_bot()

        await error_notify.notify_error(bot, "処理エラー", "boom")

        error_channel.send.assert_not_called()
        info_channel.send.assert_not_called()


class TestDiscordConfigChannels:
    """`discord.info_channel_id` / `error_channel_id` の設定。"""

    def test_both_channels_are_optional(self) -> None:
        """どちらも未設定で検証を通り、既定は None。"""
        from lilla_core.core.config import DiscordConfig

        config = DiscordConfig(my_user_id="1")
        assert config.error_channel_id is None
        assert config.info_channel_id is None

    def test_info_channel_id_can_be_set(self) -> None:
        """info_channel_id を設定できる。"""
        from lilla_core.core.config import DiscordConfig

        config = DiscordConfig(my_user_id="1", info_channel_id="222")
        assert config.info_channel_id == "222"
