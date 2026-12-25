"""Discord bot のエントリポイント。

起動時の配線（設定・コマンド・ツール・コア確定のリポジトリの初期化）と、
Discord イベントの各 handler への委譲のみを行う。

メッセージ処理は `handlers/message_handler.py`、ボタン押下の処理は
`handlers/interaction_handler.py`、承認フローは `handlers/approval_flow.py`
にあり、このモジュールには業務ロジックを置かない。
"""
import asyncio
import logging
import sys

import aiohttp
import discord

from lilla_core.core.extension import (
    dispatch_on_message,
    get_startup_repos,
    load_extensions,
    log_loaded_extensions,
    run_setup_hooks,
)

# `${CONFIG_ROOT}/extensions/<拡張名>/extension.yaml` の拡張を `requires` の順に
# 並べ替えて読み込む（ビルトイン拡張はディレクトリが無くても常に読み込む）。import や
# 検証に失敗した場合はここで例外が伝播し、起動が失敗する（fail-fast）。
# あわせて拡張が申告した YAML セクション・秘匿フィールドを `AppConfig` へ合成し、
# プロセスの設定インスタンスとして据える。以降の `get_config()` がその結果を返すため、
# 必ずコアの他の初期化処理より前に完了させる。
# ログの設定（`setup_logging()`）はまだなので、読み込みの結果は下の
# `log_loaded_extensions()` で出す。
load_extensions()

from lilla_core.bot_client import bot
from lilla_core.core.config import get_config
from lilla_core.core.logging_setup import setup_logging
from lilla_core.commands import load_all_commands
from lilla_core.loaders.task_tool_loader import load_all_tools
from lilla_core.loaders.llm_tool_loader import get_llm_tools, validate_tool_sets
from lilla_core.repository.conversation_repository import get_conversation_repo
from lilla_core.repository.user_memo_repository import get_user_memo_repo
from lilla_core.repository.skill_repository import get_skill_repo
from lilla_core.repository.tool_cache_repository import get_tool_cache_repo
from lilla_core.repository.button_actions_repository import get_button_actions_repo
from lilla_core.repository.pending_tool_calls_repository import get_pending_tool_calls_repo
from lilla_core.repository.admin_credential_repository import get_admin_credential_repo
from lilla_core.repository.admin_session_repository import get_admin_session_repo
from lilla_core.repository.channel_summary_repository import get_channel_summary_repo
from lilla_core.repository.llm_usage_repository import get_llm_usage_repo
from lilla_core.repository.extension_override_repository import get_extension_override_repo
from lilla_core.repository.extension_settings_repository import get_extension_settings_repo
from lilla_core.handlers import message_handler, interaction_handler, reaction_handler, task_handler
from lilla_core.handlers.command_handler import set_command_runtime
from lilla_core.handlers.dashboard_server import start_dashboard_server
from lilla_core.handlers.http_server import start_http_server, stop_http_server
from lilla_core.services.llm_resolver import validate_llm_resolvers
from lilla_core.core.llm_send_guard import preload_llm_send_blocklist

# ログの設定は `load_extensions()` が合成した設定を使うため、その後でしか行えない。
# それより前（`load_extensions()` とモジュールの import の間）に出たログは捨てられる。
setup_logging()
# `load_extensions()` の時点では出せなかった読み込みの結果を、ここでログに出す。
log_loaded_extensions()

logger = logging.getLogger(__name__)

_config = get_config()

# on_ready で初期化するコア確定リポジトリのファクトリ一覧（明示リスト）。
_CORE_STARTUP_REPOS = [
    get_conversation_repo,
    get_user_memo_repo,
    get_skill_repo,
    get_tool_cache_repo,
    get_button_actions_repo,
    get_pending_tool_calls_repo,
    get_admin_credential_repo,
    get_admin_session_repo,
    get_channel_summary_repo,
    get_llm_usage_repo,
    get_extension_override_repo,
    get_extension_settings_repo,
]

bot.http.proxy = _config.proxy.resolve_url()
if _config.env.http_proxy_user and _config.env.http_proxy_pass:
    # discord.py 2.7.1 の HTTPClient.proxy_auth は BasicAuth 型を要求する（aiohttp の非推奨警告は残る）
    bot.http.proxy_auth = aiohttp.BasicAuth(_config.env.http_proxy_user, _config.env.http_proxy_pass)

# `llm.providers` の resolver 型エントリのスクリプトを読み込み、`resolve` 関数が
# 無ければここで起動を止める（fail-fast）。
validate_llm_resolvers(_config)

# `llm.send_blocklist_path` の拒否リストを起動時に一度だけ読む。読めない・形式が不正なら
# 設定の不備と同じくここで起動を止める（fail-fast。`core/llm_send_guard.py`）。
preload_llm_send_blocklist(_config)

# コマンド・ツールをロード（起動時に一度だけ）
load_all_commands()
tools = load_all_tools()
# 拡張が Discord 以外のクライアントから `dispatch_command` を呼ぶときの既定値
set_command_runtime(tools, bot)
llm_tools = get_llm_tools()
# `tools.sets` のすべてのセット（未使用のものも）を展開し、未知のセット参照・循環・
# 未ロードのツール名をここで起動時に検出する（fail-fast）。
validate_tool_sets(llm_tools)


@bot.event
async def on_ready():
    """Discord 接続完了時に、各リポジトリの初期化と定期タスクスケジューラの起動を行う。

    追加リポジトリは呼び出し時点の `get_startup_repos()` から取得する
    （モジュールレベルで固定しない＝テストで登録を差し替えやすくする）。
    """
    logger.info("Logged in as %s (Lilla ready)", bot.user)
    for factory in _CORE_STARTUP_REPOS + get_startup_repos():
        repo = factory()
        try:
            await repo.init_collection()
        except Exception as e:
            logger.error(
                "Failed to initialize repository: %s: %s",
                repo.__class__.__name__, e, exc_info=True,
            )
    if task_handler.is_scheduler_enabled():
        await task_handler.start_scheduler(tools, bot, llm_tools)
    else:
        logger.info(
            "[TASK] Internal scheduler is disabled by scheduler.enabled=false; "
            "scheduled tasks run only via POST /api/runtask or !runtask"
        )


@bot.event
async def on_message(message):
    """メッセージ受信イベントを message_handler へ委譲する。

    メッセージフックは全拡張の `on_message` をロード順に呼ぶディスパッチャで、
    拡張が 0 個なら常に `False` を返す（＝通常フローへ進む）。
    """
    async def message_hook(msg) -> bool:
        return await dispatch_on_message(msg, bot)

    await message_handler.handle_message(message, bot, tools, llm_tools, message_hook)


@bot.event
async def on_raw_reaction_add(payload: discord.RawReactionActionEvent):
    """リアクション追加イベント（キャッシュ外・DM を含む）を reaction_handler へ委譲する。"""
    await reaction_handler.handle_raw_reaction(payload, bot, added=True)


@bot.event
async def on_raw_reaction_remove(payload: discord.RawReactionActionEvent):
    """リアクション削除イベント（キャッシュ外・DM を含む）を reaction_handler へ委譲する。"""
    await reaction_handler.handle_raw_reaction(payload, bot, added=False)


@bot.event
async def on_interaction(interaction: discord.Interaction):
    """インタラクション（ボタン押下）イベントを interaction_handler へ委譲する。"""
    await interaction_handler.handle_interaction(interaction, bot, tools, llm_tools)


# 起動
async def main():
    """拡張の `setup()`・観測用ダッシュボード・共有 HTTP サーバーを起動し、Discord へ接続する。

    `setup()` はロード順に await する。例外はそのまま伝播させ、Discord への
    接続に進まない（起動 fail-fast）。

    ダッシュボードと共有 HTTP サーバーは `setup()` のあとに起こす。拡張の起動処理が
    失敗したときに窓口だけ開いたままにしないためと、拡張が申告したページ・ルートの
    集約が `load_extensions()` で済んでいる必要があるため。共有 HTTP サーバーは
    Discord から切断して `bot.start()` を抜けるとき（例外を含む）に止める。

    `bot.start()` が `PrivilegedIntentsRequired`（Developer Portal で
    MESSAGE CONTENT INTENT が未有効化）を送出した場合は、原因と対処法を
    ERROR ログへ出力してからプロセスを終了する（スタックトレースは
    `exc_info=True` で残す）。それ以外の例外は従来通りそのまま伝播させる。
    """
    await run_setup_hooks(tools, llm_tools, bot)
    await start_dashboard_server(tools)
    await start_http_server(tools, llm_tools, bot)
    try:
        await bot.start(_config.env.discord_token)
    except discord.errors.PrivilegedIntentsRequired:
        logger.error(
            "MESSAGE CONTENT INTENT is not enabled in the Discord Developer Portal. "
            "Turn it on under Privileged Gateway Intents on the Bot page. "
            "See https://github.com/tettekai/lilla-core/blob/main/docs/en/discord-bot-setup.md",
            exc_info=True,
        )
        sys.exit(1)
    finally:
        await stop_http_server()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
