"""LLM のツール呼び出しループの共通部品。

LLM を呼ぶ → `tool_calls` を実行して結果を `tool` メッセージで返す → 最終応答まで
繰り返す、という処理だけを受け持つ。会話（`services/conversation_service.py`）と
専門家ツール（`builtin_tools/llm_expert.py`）の両方がこれを使い、拡張が自前の
エージェント的なツールを作るときにも使える。

呼び出し元ごとに違う部分（各 LLM 呼び出しの前に使うプロバイダーの選び方、
`needs_auth` を検出したときに打ち切るか）は引数で渡す。resolver の再判定・
`final_reply_provider` による書き直し・META アクションの適用・再認証案内の付け足しは
呼び出し元の責任で、ここには入れない。

往復回数が上限に達したときの「打ち切り時のまとめ」（`llm.on_tool_call_limit: summarize`）
だけはここで行う。会話と専門家ツールのどちらで上限に達しても同じ挙動にするため。

呼び出し元が決めたツールをループの前に実行する事前実行（`run_pre_tool_calls`）と、
その結果をシステムプロンプトへ入れる節の組み立て（`format_pre_tool_results`）もここに置く。
事前実行の結果は `tool_calls` の形を真似て `messages` へ積まず、システムプロンプトの末尾に
タグ形式で入れる（プロバイダーごとの推論フィールド `reasoning_content` などの送り返しの
要求に左右されないようにするため）。
"""
from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, TypeVar

from lilla_core.api.llm_client import chat_to_llm_with_tools
from lilla_core.core.config import get_config
from lilla_core.core.exceptions import LLMError, LlmSendBlockedError, LlmSendGuardUnavailableError
from lilla_core.loaders.llm_tool_loader import RESULT_MAX_CHARS_KEY, execute_tool_call
from lilla_core.ui.messages import t
from lilla_core.utils.datetime_utils import ensure_utc
from lilla_core.utils.prompt_tags import neutralize_tag

logger = logging.getLogger(__name__)

# 事前実行の要素からツール名を読み取れなかったときに、結果の節へ書くツール名。
INVALID_PRE_TOOL_NAME = "invalid_pre_tool_call"
# 事前実行の結果の節を囲むタグと、1 件ごとの結果のタグ。
PRE_TOOL_RESULTS_TAG = "pre_tool_results"
PRE_TOOL_RESULT_TAG = "tool_result"

# 各 LLM 呼び出しの前に呼ばれ、その回に使うプロバイダー名を返すコールバック。
# 引数はこのループで既に実行したツール名（出現順・重複あり）と、前回選んだプロバイダー名
# （最初は None）。
ProviderSelector = Callable[[tuple[str, ...], str | None], Awaitable[str | None]]

# LLM 呼び出しが失敗したあとに呼ばれ、同じリクエストを送り直すプロバイダー名を返す
# コールバック。引数は失敗の例外・失敗したプロバイダー名・このループで既に実行したツール名・
# この LLM 呼び出しで何回目の選び直しか（1 始まり）。None を返せば元の例外で終わる。
ProviderReselector = Callable[
    [BaseException, str | None, tuple[str, ...], int], Awaitable[str | None]
]

_T = TypeVar("_T")


async def call_llm_with_reselection(
    call: Callable[[str | None], Awaitable[_T]],
    provider: str | None,
    reselect_provider: ProviderReselector | None,
    called_tool_names: Sequence[str] = (),
) -> tuple[_T, str | None]:
    """LLM を 1 回呼び、`LLMError` で失敗したら選び直したプロバイダーへ同じ呼び出しを送り直す。

    `call` はプロバイダー名を受け取って LLM を呼ぶ関数（リクエストの中身は毎回同じ）。
    失敗のたびに `reselect_provider` を呼び、名前が返ればそちらで `call` をやり直す。
    `reselect_provider` が無い、または `None` を返したら元の例外をそのまま送出する
    （回数の上限や対象の失敗の判断はコールバックが持つ）。

    Returns:
        `(call の戻り値, 実際に応答したプロバイダー名)`。
    """
    reselection = 0
    while True:
        try:
            return await call(provider), provider
        except LLMError as error:
            if reselect_provider is None:
                raise
            reselection += 1
            next_provider = await reselect_provider(
                error, provider, tuple(called_tool_names), reselection
            )
            if next_provider is None:
                raise
            provider = next_provider


# ツール呼び出しの上限に達したとき、ツールなしで 1 回だけ LLM を呼ぶ際に末尾へ足す指示。
# 打ち切りの伝達は固定文言を後ろに付けず、LLM 自身に普段の口調で書かせる。
LIMIT_SUMMARY_INSTRUCTION = (
    "The tool call limit for this request has been reached, so processing was stopped partway "
    "through. You cannot use any more tools. Write your reply to the user now, in your usual voice "
    "and tone as defined in the system prompt, in the same language as the conversation. "
    "At the very beginning of the reply, you must tell the user that processing stopped partway "
    "because the tool call limit was reached. Then briefly summarize, keeping them clearly "
    "separate: what you found out, what you have done, and what is not done yet. "
    "Never describe unfinished work as completed. Do not change any numbers, dates, names, URLs, "
    "file paths, or other facts from the tool results. End by mentioning that you can continue "
    "the remaining work if the user asks you to."
)


# 上限を超えたツール結果を切り詰めたとき、残した部分の後ろに付ける注記。
TRUNCATION_NOTE = (
    "\n[Tool result truncated: the full result was {original} characters, and about {omitted} "
    "characters were omitted from the end. If you need the omitted part, call the tool again "
    "with a narrower request. Do not guess what was omitted.]"
)


def build_tool_message_content(result: dict) -> str:
    """tool 実行結果から、LLM へ返す tool メッセージの content 文字列を構築する。

    `data` を優先し、未設定なら `memory_entry` にフォールバックする。文字列以外は
    JSON シリアライズする。datetime は naive を UTC とみなしローカルタイムゾーンの
    ISO8601 文字列に変換する。

    失敗時（`success` が False）で `error` があるときは、LLM が自分で入力を直せるよう
    `error` も含める。`memory_entry` と `error` が両方あって異なれば
    `"{memory_entry}: {error}"`、同じか `memory_entry` が無ければ `error` だけにする。
    失敗時にも `data` があれば捨てず、このエラー文の次の行に続ける。成功時は従来どおり。

    文字数の上限はここでは見ない（LLM に見せる経路は `build_limited_tool_message_content`）。
    """
    return _build_content_parts(result)[0]


def _build_content_parts(result: dict) -> tuple[str, int]:
    """content の全文と、そのうち先頭のエラー文の文字数（エラー文が無ければ 0）を返す。"""
    data = result.get("data")
    if result.get("success") is False and result.get("error"):
        error_text = _build_error_text(result.get("memory_entry"), result.get("error"))
        if not data:
            return error_text, len(error_text)
        return f"{error_text}\n{_serialize_tool_content(data)}", len(error_text)
    return _serialize_tool_content(data or result.get("memory_entry") or ""), 0


def _resolve_result_max_chars(tool_name: str, llm_tools: dict) -> int | None:
    """ツール結果の文字数の上限を返す（None なら上限なし）。

    ツール YAML の `result_max_chars` を優先し、無ければ `tools.default_result_max_chars`。
    実行 context には外側のツールの YAML の値が混ざるため、context ではなくレジストリから引く。
    """
    tool_config = llm_tools.get(tool_name, {}).get("tool_config") or {}
    max_chars = tool_config.get(RESULT_MAX_CHARS_KEY)
    if max_chars is not None:
        return max_chars
    return get_config().tools.default_result_max_chars


def build_limited_tool_message_content(tool_name: str, result: dict, llm_tools: dict) -> str:
    """`build_tool_message_content` の文字列を、そのツールの上限で切り詰めて返す。

    上限を超えたら先頭から上限までを残し、元の文字数と省いた文字数の注記（`TRUNCATION_NOTE`。
    上限には数えない）を末尾に付けて、WARNING ログを出す。失敗結果のエラー文は、上限より
    長くても省かない。`result` は変えない。
    """
    content, error_length = _build_content_parts(result)
    max_chars = _resolve_result_max_chars(tool_name, llm_tools)
    if max_chars is None:
        return content
    kept = max(max_chars, error_length)
    if len(content) <= kept:
        return content
    logger.warning(
        "Tool result truncated (%s): original %d characters, limit %d",
        tool_name,
        len(content),
        max_chars,
    )
    note = TRUNCATION_NOTE.format(original=len(content), omitted=len(content) - kept)
    return content[:kept] + note


def _build_error_text(memory_entry: Any, error: Any) -> str:
    """失敗時に tool メッセージへ載せるエラー文を組み立てる。

    `memory_entry` が空、または `error` と同じ文字列なら `error` だけを返し、
    同じ文を重ねない。
    """
    error_text = str(error)
    if not memory_entry or str(memory_entry) == error_text:
        return error_text
    return f"{memory_entry}: {error_text}"


def _serialize_tool_content(tool_content: Any) -> str:
    """tool メッセージの content を文字列にする。

    文字列はそのまま返し、それ以外は JSON シリアライズする（datetime は naive を UTC と
    みなしローカルタイムゾーンの ISO8601 文字列にする）。
    """
    if isinstance(tool_content, str):
        return tool_content

    def _default(obj):
        if isinstance(obj, datetime):
            return ensure_utc(obj).astimezone().isoformat()
        raise TypeError(
            f"Object of type {type(obj).__name__} is not JSON serializable"
        )
    return json.dumps(tool_content, ensure_ascii=False, default=_default)


@dataclass
class ToolLoopResult:
    """`run_tool_loop` の結果。

    Attributes
    ----------
    content : str | None
        最終応答（tool_calls なし）の本文。上限に達したときは打ち切り時のまとめの本文で、
        まとめを書かせなかった・得られなかった場合と `needs_auth` での打ち切り時は None。
    provider : str | None
        最後に LLM を呼んだプロバイダー名（最終応答、または打ち切り時のまとめを返した
        プロバイダー）。
    limit_reached : bool
        最終応答の前に往復回数の上限に達したか（まとめを返したときも True）。
    stopped_on_needs_auth : bool
        `stop_on_needs_auth=True` で `needs_auth` を検出して打ち切ったか。
    needs_auth_list : list[dict]
        ツール結果の `needs_auth_list` を出現順に連結したもの。
    called_tool_names : list[str]
        実行したツール名（出現順・重複あり。引数 JSON が壊れていた・この会話で使えないため
        実行しなかったものは含まない）。
        `initial_called_tool_names` を渡した場合はその分が先頭に入る。
    iterations : int
        ツールを実行した往復の回数。
    """

    content: str | None = None
    provider: str | None = None
    limit_reached: bool = False
    stopped_on_needs_auth: bool = False
    needs_auth_list: list[dict] = field(default_factory=list)
    called_tool_names: list[str] = field(default_factory=list)
    iterations: int = 0


@dataclass(frozen=True)
class PreToolCallEntry:
    """事前実行の 1 要素の結果。

    Attributes
    ----------
    name : str
        ツール名（読み取れない要素では `INVALID_PRE_TOOL_NAME`）。
    arguments : dict
        引数（読み取れない要素では空の dict）。
    result : dict
        ツールの結果。実行しなかった要素ではエラー内容の dict。
    """

    name: str
    arguments: dict
    result: dict


@dataclass
class PreToolCallsResult:
    """`run_pre_tool_calls` の結果。

    Attributes
    ----------
    called_tool_names : list[str]
        実行したツール名（出現順・重複あり。エラーで実行しなかったものは含まない）。
        `run_tool_loop` の `initial_called_tool_names` へそのまま渡せる。
    needs_auth_list : list[dict]
        ツール結果の `needs_auth_list` を出現順に連結したもの。
    entries : list[PreToolCallEntry]
        要素ごとの結果（実行しなかったものも含め、渡された順）。
        `format_pre_tool_results` でシステムプロンプトに入れる節にできる。
    """

    called_tool_names: list[str] = field(default_factory=list)
    needs_auth_list: list[dict] = field(default_factory=list)
    entries: list[PreToolCallEntry] = field(default_factory=list)


def _parse_arguments(tc: dict) -> tuple[Any, dict | None]:
    """tool_call の引数を解釈する。

    Returns
    -------
    tuple
        `(引数, None)`。引数 JSON が壊れていれば `(None, エラー結果の dict)`。
    """
    arguments = tc["function"]["arguments"]
    if not isinstance(arguments, str):
        return arguments, None
    try:
        return json.loads(arguments), None
    except json.JSONDecodeError as e:
        logger.warning(
            "Failed to parse tool call arguments as JSON (%s): %s",
            tc["function"]["name"],
            e,
        )
        error_message = f"引数の JSON が壊れています: {e}"
        return None, {
            "success": False,
            "tool_name": tc["function"]["name"],
            "memory_entry": error_message,
            "data": None,
            "error": error_message,
        }


def _tool_call_error(tool_name: str, message: str) -> dict:
    """実行しなかった（できなかった）ツール呼び出しのエラー結果を作る。

    事前実行の検査と、LLM が返した呼び出しの検査（この会話で使えないツール）で共有する。
    """
    return {
        "success": False,
        "tool_name": tool_name,
        "memory_entry": message,
        "data": None,
        "error": message,
    }


def _schemas_by_function_name(tools: list | None) -> dict[str, dict]:
    """tools パラメータから「関数名 → スキーマ」の dict を作る。

    `tools` が空・None なら空の dict を返す。関数名を読み取れない要素は無視する。
    この dict に名前が無い呼び出しは、その会話で LLM に渡していないツールとして実行しない。
    """
    return {
        schema["function"]["name"]: schema
        for schema in tools or []
        if isinstance(schema, dict)
        and isinstance(schema.get("function"), dict)
        and schema["function"].get("name")
    }


def _unavailable_tool_message(tool_name: str) -> str:
    """この会話で使えないツールを呼んだときのエラー文を返す。"""
    return f"ツール '{tool_name}' はこの会話で使えません"


def _check_pre_tool_call(item: Any, schemas: dict[str, dict]) -> tuple[str, dict, dict | None]:
    """事前実行の 1 要素を検査する。

    Returns
    -------
    tuple
        `(ツール名, 引数, None)`。実行できなければ `(ツール名, 引数, エラー結果の dict)`。
        ツール名・引数が読み取れない要素では、それぞれ `INVALID_PRE_TOOL_NAME`・空の dict を返す。
    """
    if not isinstance(item, dict):
        return INVALID_PRE_TOOL_NAME, {}, _tool_call_error(
            INVALID_PRE_TOOL_NAME, "事前実行の要素が dict ではありません"
        )
    tool_name = item.get("tool")
    if not isinstance(tool_name, str) or not tool_name:
        return INVALID_PRE_TOOL_NAME, {}, _tool_call_error(
            INVALID_PRE_TOOL_NAME, "事前実行の要素の 'tool' が文字列ではありません"
        )
    args = item.get("args", {})
    if args is None:
        args = {}
    if not isinstance(args, dict):
        return tool_name, {}, _tool_call_error(
            tool_name, f"ツール '{tool_name}' の引数が dict ではありません"
        )
    schema = schemas.get(tool_name)
    if schema is None:
        return tool_name, args, _tool_call_error(tool_name, _unavailable_tool_message(tool_name))
    required = schema.get("function", {}).get("parameters", {}).get("required") or []
    missing = [name for name in required if name not in args]
    if missing:
        return tool_name, args, _tool_call_error(
            tool_name,
            f"ツール '{tool_name}' の必須の引数がありません: {', '.join(missing)}",
        )
    return tool_name, args, None


async def run_pre_tool_calls(
    pre_tool_calls: list,
    *,
    tools: list,
    llm_tools: dict,
    context: dict,
) -> PreToolCallsResult:
    """呼び出し元が決めたツールを順に実行し、要素ごとの結果を返す。

    `messages` には何も積まない。結果は `format_pre_tool_results` でシステムプロンプトに
    入れる節にして LLM へ渡す（`run_conversation` がそうする）。
    実行してよいのは `tools`（LLM に渡す tools パラメータ）に関数名があるものだけ。
    要素の形が不正・使えないツール・引数が dict でない・必須の引数が無い・実行中の例外は
    例外にせず、その要素の結果としてエラー内容を返して後続も続ける。実行は
    `execute_tool_call` を通すため、通知（depth 0）・キャッシュも通常の呼び出しと同じ。
    往復回数の上限には数えない（呼び出し元はこのあと `run_tool_loop` を回す）。
    実行したツール名は、続く `run_tool_loop` の `initial_called_tool_names` に渡すと
    `select_provider` へ渡る実行済みツール名に含まれる。

    Parameters
    ----------
    pre_tool_calls : list
        `{"tool": str, "args": dict}` の並び（`args` は省略可）。
    tools : list
        LLM に渡す tools パラメータ（`build_tools_param` の戻り値）。
    llm_tools : dict
        ツールレジストリ（`load_llm_tools()` の戻り値）。
    context : dict
        `execute_tool_call` に渡すツール実行 context。

    Returns
    -------
    PreToolCallsResult
        実行したツール名・ツール結果の `needs_auth_list` を出現順に連結したもの・
        要素ごとの結果。
    """
    schemas = _schemas_by_function_name(tools)
    result = PreToolCallsResult()
    for item in pre_tool_calls:
        tool_name, args, tool_result = _check_pre_tool_call(item, schemas)
        if tool_result is None:
            result.called_tool_names.append(tool_name)
            tool_result = await execute_tool_call(tool_name, args, llm_tools, context)
            if tool_result.get("needs_auth"):
                result.needs_auth_list.extend(tool_result.get("needs_auth_list", []))
        if tool_result.get("success") is False:
            logger.warning(
                "Pre tool call returned a failure result (%s): %s",
                tool_name,
                tool_result.get("error"),
            )
        result.entries.append(PreToolCallEntry(tool_name, args, tool_result))
    return result


def _neutralize_pre_tool_tags(text: str) -> str:
    """本文の中の事前実行の節のタグを無害化する（節から抜け出せないようにする）。"""
    return neutralize_tag(neutralize_tag(text, PRE_TOOL_RESULTS_TAG), PRE_TOOL_RESULT_TAG)


def _attribute(value: str, quote: str) -> str:
    """`quote` で囲む属性値として埋め込めるように `value` を整える。

    節のタグを無害化し、`&` と囲みの引用符を文字参照に、改行を空白にする。
    """
    reference = "&quot;" if quote == '"' else "&#39;"
    value = _neutralize_pre_tool_tags(value).replace("&", "&amp;").replace(quote, reference)
    return value.replace("\r", " ").replace("\n", " ")


def format_pre_tool_results(entries: Sequence[PreToolCallEntry], llm_tools: dict) -> str:
    """事前実行の結果を、システムプロンプトの末尾に入れる節にする。

    `<pre_tool_results note="…">` の中に、要素ごとに `<tool_result name="…" arguments='…'>`
    を並べる。`note` は UI 文言カタログの `conversation.pre_tool_results_note`。
    中身は tool メッセージと同じ `build_limited_tool_message_content()` の出力で（文字数の
    上限も同じ。`llm_tools` はツールごとの上限を引くレジストリ）、本文・引数・ツール名に
    含まれる節のタグは無害化する（ツール結果は外部のデータのため）。

    Returns
    -------
    str
        節の文字列。`entries` が空なら空文字。
    """
    if not entries:
        return ""
    note = _attribute(t("conversation.pre_tool_results_note"), '"')
    lines = [f'<{PRE_TOOL_RESULTS_TAG} note="{note}">']
    for entry in entries:
        name = _attribute(entry.name, '"')
        arguments = _attribute(json.dumps(entry.arguments, ensure_ascii=False, default=str), "'")
        content = _neutralize_pre_tool_tags(
            build_limited_tool_message_content(entry.name, entry.result, llm_tools)
        )
        lines.append(f"<{PRE_TOOL_RESULT_TAG} name=\"{name}\" arguments='{arguments}'>")
        lines.append(content)
        lines.append(f"</{PRE_TOOL_RESULT_TAG}>")
    lines.append(f"</{PRE_TOOL_RESULTS_TAG}>")
    return "\n".join(lines)


def _summary_provider_for(provider: str | None, use_final_reply_provider: bool) -> str | None:
    """打ち切り時のまとめを書かせるプロバイダー名を返す。

    最後のループで使った具体プロバイダー（`None` なら `llm.default`）に
    `final_reply_provider` があれば、まとめは最終応答にあたるため指定先を返す。
    `use_final_reply_provider` が False（すでに書き直し先で回しているとき）なら見ない。
    """
    if not use_final_reply_provider:
        return provider
    llm_config = get_config().llm
    entry = llm_config.providers.get(provider or llm_config.default)
    rewrite_provider = entry.final_reply_provider if entry is not None else None
    return rewrite_provider or provider


async def summarize_on_limit(
    messages: list[dict], *, system_prompt: str, llm_name: str | None
) -> str | None:
    """ツール呼び出しの上限に達したとき、ツールなしで 1 回だけ LLM にまとめを書かせる。

    `messages` の末尾に `LIMIT_SUMMARY_INSTRUCTION` を user メッセージとして足して送る
    （呼び出し元の `messages` は変えない）。tool_calls を含む履歴をそのまま送れるよう、
    `chat_to_llm_with_tools` を tools なしで呼ぶ。ここで書いた本文の書き直しはしない。

    Returns
    -------
    str | None
        まとめの本文。呼び出しが失敗した・応答が空なら WARNING ログを出して None
        （呼び出し元は固定文言へ戻す）。送信前検査で止めた例外だけは、通常の LLM 呼び出しと
        同じく呼び出し元へ伝える。
    """
    summary_messages = [*messages, {"role": "user", "content": LIMIT_SUMMARY_INSTRUCTION}]
    try:
        response = await chat_to_llm_with_tools(
            summary_messages, system_prompt=system_prompt, tools=None, llm_name=llm_name
        )
    except (LlmSendBlockedError, LlmSendGuardUnavailableError):
        raise
    except Exception as e:
        logger.warning(
            "Failed to summarize after reaching the tool call limit (provider: %s): %s",
            llm_name,
            e,
        )
        return None
    content = response.get("content")
    if not isinstance(content, str) or not content.strip():
        logger.warning(
            "Summary after reaching the tool call limit was empty (provider: %s)", llm_name
        )
        return None
    return content


async def run_tool_loop(
    messages: list[dict],
    *,
    system_prompt: str,
    tools: list,
    llm_tools: dict,
    context: dict,
    max_iterations: int,
    llm_name: str | None = None,
    select_provider: ProviderSelector | None = None,
    stop_on_needs_auth: bool = False,
    summarize_with_final_reply_provider: bool = True,
    initial_called_tool_names: Sequence[str] = (),
    reselect_provider: ProviderReselector | None = None,
) -> ToolLoopResult:
    """LLM のツール呼び出しループを最終応答か上限まで回す。

    ツール呼び出しかどうかは `finish_reason` ではなく `tool_calls` の有無で判定する。
    引数 JSON が壊れた呼び出しは実行せず、エラー内容を `tool` メッセージで返して続ける。
    ツールが失敗結果（`success: False`）を返したときは、ツール名と `error` を WARNING ログに
    出し、`error` を含めた `tool` メッセージで返して続ける（`build_tool_message_content`）。
    `tool` メッセージの content は、ツールごとの上限（無ければ全体の既定値）を超えたら
    切り詰める（`build_limited_tool_message_content`）。
    実行するのは関数名が `tools`（この会話で LLM に渡したツール）にある呼び出しだけで、
    無いもの（ツール名の取り違えやプロンプトインジェクションで指定させられた名前、`tools` が
    空のときの呼び出しすべて）は引数の解釈より先に弾き、`execute_tool_call` を呼ばずに
    エラー内容を `tool` メッセージで返して続ける（WARNING ログを出し、`called_tool_names` には
    含めない）。`llm_tools` は実行するツールの検索にだけ使う。
    `messages` は呼び出し元のリストをそのまま伸ばす（assistant の tool_calls と tool の結果を
    足す。最終応答は足さない）ため、呼び出し元は同じリストで続きを回せる。

    Parameters
    ----------
    messages : list[dict]
        LLM へ送るメッセージ列。その場で追記される。
    system_prompt : str
        システムプロンプト。
    tools : list
        LLM に渡す tools パラメータ（`build_tools_param` の戻り値）。
    llm_tools : dict
        ツールレジストリ（`load_llm_tools()` の戻り値）。
    context : dict
        `execute_tool_call` に渡すツール実行 context。
    max_iterations : int
        ツールを実行する往復の上限。
    llm_name : str | None
        `select_provider` を渡さないときに毎回使うプロバイダー名。
    select_provider : ProviderSelector | None
        各 LLM 呼び出しの前（最初を含む）に呼んでプロバイダー名を決めるコールバック。
    stop_on_needs_auth : bool
        True なら `needs_auth` の結果が出た時点で、残りの呼び出しを実行せずに打ち切る。
        False なら続けて、`needs_auth_list` を集めるだけにする。
    summarize_with_final_reply_provider : bool
        上限に達してまとめを書かせるとき、最後のプロバイダーの `final_reply_provider` を
        見るか。すでに書き直し先で回しているループでは False を渡し、書き直しを重ねない。
    initial_called_tool_names : Sequence[str]
        このループより前に実行済みのツール名（`run_pre_tool_calls` の事前実行分など）。
        結果の `called_tool_names` の先頭に入り、最初の呼び出しから `select_provider` に渡る。
    reselect_provider : ProviderReselector | None
        各 LLM 呼び出しが `LLMError` で失敗したときに呼んで、同じリクエストを送り直す
        プロバイダー名を決めるコールバック（`call_llm_with_reselection`）。None なら
        選び直さずに例外をそのまま伝える。送り直して応答したプロバイダーは、次の
        `select_provider` の「前回のプロバイダー」になる。打ち切り時のまとめには使わない。

    上限に達したときは、`llm.on_tool_call_limit` が `summarize`（既定）なら
    `summarize_on_limit` でツールなしのまとめを 1 回だけ書かせて `content` に入れる。
    `message` なら、またはまとめを得られなければ `content` は None のまま返す。

    Returns
    -------
    ToolLoopResult
        ループの結果。
    """
    result = ToolLoopResult(called_tool_names=list(initial_called_tool_names))
    provider: str | None = None
    allowed_names = _schemas_by_function_name(tools).keys()

    async def _call(name: str | None) -> dict:
        """今のメッセージ列をそのまま `name` へ送る。"""
        return await chat_to_llm_with_tools(
            messages, system_prompt=system_prompt, tools=tools, llm_name=name
        )

    while result.iterations < max_iterations:
        if select_provider is not None:
            provider = await select_provider(tuple(result.called_tool_names), provider)
        else:
            provider = llm_name
        result.provider = provider
        response, provider = await call_llm_with_reselection(
            _call, provider, reselect_provider, result.called_tool_names
        )
        result.provider = provider

        if not response["tool_calls"]:
            result.content = response["content"] or ""
            return result

        messages.append(response["raw_message"])
        for tc in response["tool_calls"]:
            tool_name = tc["function"]["name"]
            if tool_name in allowed_names:
                arguments, tool_result = _parse_arguments(tc)
            else:
                # 渡していないツールは引数の内容にかかわらず実行しない
                logger.warning(
                    "Rejected a tool call not available in this conversation: %s", tool_name
                )
                arguments, tool_result = None, _tool_call_error(
                    tool_name, _unavailable_tool_message(tool_name)
                )
            if tool_result is None:
                result.called_tool_names.append(tc["function"]["name"])
                tool_result = await execute_tool_call(
                    tc["function"]["name"],
                    arguments,
                    llm_tools,
                    context,
                )
                if tool_result.get("success") is False:
                    # 例外を出さず失敗結果を返すだけのツールはここでしかログに残らない
                    logger.warning(
                        "Tool returned a failure result (%s): %s",
                        tc["function"]["name"],
                        tool_result.get("error"),
                    )
                if tool_result.get("needs_auth"):
                    result.needs_auth_list.extend(tool_result.get("needs_auth_list", []))
                    if stop_on_needs_auth:
                        result.stopped_on_needs_auth = True
                        return result
            messages.append({
                "role": "tool",
                "tool_call_id": tc["id"],
                "content": build_limited_tool_message_content(
                    tool_name, tool_result, llm_tools
                ),
            })
        result.iterations += 1

    result.limit_reached = True
    if get_config().llm.on_tool_call_limit != "message":
        summary_provider = _summary_provider_for(provider, summarize_with_final_reply_provider)
        logger.info("Tool call limit reached; summarizing with provider '%s'", summary_provider)
        result.content = await summarize_on_limit(
            messages, system_prompt=system_prompt, llm_name=summary_provider
        )
        if result.content is not None:
            result.provider = summary_provider
    return result
