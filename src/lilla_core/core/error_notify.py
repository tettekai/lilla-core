"""エラー出力（ERROR ログ + Discord エラー通知チャンネル）と、お知らせ（INFO / WARNING ログ +
Discord お知らせチャンネル）を一元化するユーティリティ。

コマンド実行系・定期タスク実行系のエラーは、元のチャンネルへ `message.reply()` で
返信せず、この `notify_error` を通して「ERROR ログ」と「`discord.error_channel_id` で
設定したチャンネル」の 2 箇所にのみ出力する。bot 間メッセージのチャンネルでエラーが
発生したときに、相手側の bot が reply に反応してしまうのを防ぐため。

エラーではない知らせは `notify_info`（INFO）/ `notify_warning`（WARNING）を通し、
`discord.info_channel_id` で設定したお知らせチャンネルへ送る。各チャンネルは未設定なら
Discord へは送らずログだけを出し、もう一方のチャンネルへはフォールバックしない。
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

#: Discord の 1 メッセージの文字数の上限。
_DISCORD_MESSAGE_LIMIT = 2000

#: `_send_to_channel` の送信先の種類（エラー通知チャンネル）。
_ERROR_CHANNEL = "error"
#: `_send_to_channel` の送信先の種類（お知らせチャンネル）。
_INFO_CHANNEL = "info"


async def notify_error(bot, context: str, error: Exception | str) -> None:
    """ERROR ログ出力 + error_channel_id への通知を1箇所で行う。

    error_channel_id が未設定/不正/見つからない場合は WARNING ログのみでスキップする
    （お知らせチャンネルへはフォールバックしない）。
    Discord への送信に失敗した場合も例外を投げず WARNING ログに留めるため、
    呼び出し側は例外処理を意識しなくてよい。

    Args:
        bot: Discord クライアント。None の場合は通知をスキップする。
        context: エラーの文脈を表す文言（例: `"!mongodata: DB操作エラー"`）。
        error: 例外オブジェクトまたはエラーメッセージ文字列。
            例外の場合はトレースバックもログに出力する。
    """
    exc_info = error if isinstance(error, BaseException) else False
    logger.error("%s: %s", context, error, exc_info=exc_info)

    try:
        await _send_to_channel(bot, _ERROR_CHANNEL, f"{context}: {error}")
    except Exception as e:  # 通知の失敗で呼び出し元を巻き込まない
        logger.warning("Failed to notify error channel: %s", e)


async def notify_warning(
    bot,
    message: str,
    *,
    attachment_name: str | None = None,
    attachment_text: str | None = None,
) -> None:
    """WARNING ログ出力 + info_channel_id（お知らせチャンネル）への通知を 1 箇所で行う。

    エラーではないが異常のサインになる知らせ（notes の大量削除など）用。送信先は
    `discord.info_channel_id` で、未設定なら Discord へは送らずログだけを出す
    （`error_channel_id` へはフォールバックしない）。`notify_error` と同じく、通知先が無い・
    送信に失敗した場合も例外を投げない。

    Args:
        bot: Discord クライアント。None の場合は通知をスキップする。
        message: 知らせる文言（Discord にそのまま送る。2000 文字を超えた分は切り詰める）。
        attachment_name: 添付ファイルの名前（`attachment_text` と組で指定）。
        attachment_text: 添付ファイルの中身（UTF-8 のテキスト）。
    """
    logger.warning("%s", message)
    await _send_notice(bot, message, attachment_name, attachment_text)


async def notify_info(
    bot,
    message: str,
    *,
    attachment_name: str | None = None,
    attachment_text: str | None = None,
) -> None:
    """INFO ログ出力 + info_channel_id（お知らせチャンネル）への通知を 1 箇所で行う。

    通常の運用で起きる知らせ（notes の申告されたファイルの変更など）用。送信先・未設定時の
    扱い・例外を投げないことは `notify_warning` と同じで、違うのはログのレベルだけ。

    Args:
        bot: Discord クライアント。None の場合は通知をスキップする。
        message: 知らせる文言（Discord にそのまま送る。2000 文字を超えた分は切り詰める）。
        attachment_name: 添付ファイルの名前（`attachment_text` と組で指定）。
        attachment_text: 添付ファイルの中身（UTF-8 のテキスト）。
    """
    logger.info("%s", message)
    await _send_notice(bot, message, attachment_name, attachment_text)


async def _send_notice(
    bot, message: str, attachment_name: str | None, attachment_text: str | None
) -> None:
    """お知らせチャンネルへ本文と任意の添付を送る（失敗は WARNING ログのみで例外を投げない）。

    Args:
        bot: Discord クライアント。
        message: 送る本文（上限を超えた分は切り詰める）。
        attachment_name: 添付ファイルの名前（`attachment_text` と組で指定）。
        attachment_text: 添付ファイルの中身（UTF-8 のテキスト）。
    """
    try:
        file = None
        if attachment_name and attachment_text is not None:
            import io

            import discord

            file = discord.File(
                io.BytesIO(attachment_text.encode("utf-8")), filename=attachment_name
            )
        await _send_to_channel(bot, _INFO_CHANNEL, message[:_DISCORD_MESSAGE_LIMIT], file=file)
    except Exception as e:  # 通知の失敗で呼び出し元を巻き込まない
        logger.warning("Failed to notify info channel: %s", e)


async def _send_to_channel(bot, kind: str, text: str, file=None) -> None:
    """`discord.{kind}_channel_id` で設定したチャンネルへ本文を送る。

    チャンネルが設定されていない、ID が不正、または見つからない場合はログに警告を
    出力してスキップする。別の種類のチャンネルへはフォールバックしない。

    Args:
        bot: Discord クライアント。
        kind: `_ERROR_CHANNEL`（エラー通知チャンネル）か `_INFO_CHANNEL`（お知らせチャンネル）。
        text: 送信するメッセージ本文。
        file: 添付する `discord.File`（任意）。
    """
    from lilla_core.core.config import get_config

    discord_config = get_config().discord
    if kind == _ERROR_CHANNEL:
        channel_id = discord_config.error_channel_id
        label = "Error"
    else:
        channel_id = discord_config.info_channel_id
        label = "Info"
    if not channel_id:
        logger.warning("Cannot notify because %s channel is not configured", kind)
        return
    if bot is None:
        logger.warning("Cannot notify %s channel because Discord client is unavailable", kind)
        return
    try:
        channel = bot.get_channel(int(channel_id))
    except (TypeError, ValueError):
        logger.warning("%s channel ID is invalid: %s", label, channel_id)
        return
    if channel is None:
        logger.warning("%s channel not found: %s", label, channel_id)
        return
    if file is None:
        await channel.send(text)
    else:
        await channel.send(text, file=file)
