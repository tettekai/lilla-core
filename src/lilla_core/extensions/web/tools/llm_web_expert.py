"""検索と取得を専門家サブエージェントに任せる LLM ツール（`llm_expert` の薄いラッパー）。

YAML で省略された（または空の）項目を既定値で埋めて、組み込みの `llm_expert` へ処理を渡す。

- `prompt` … 既定は同梱の `prompts/` から `ui.locale` → `ja` → `en` の順に選ぶ
- `available_tools` … 既定は `DEFAULT_AVAILABLE_TOOLS`。拡張のツールセット `$web` は利用者の
  `extension.yaml` にしか無いため、既定値には使わない
- `llm_provider` … 既定は `llm_expert` と同じ（既定の LLM）

専門家の回答は外部のページに書かれた指示に影響されうるため、`<external_content>` で囲んで返す。
"""
from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

from lilla_core.builtin_tools import llm_expert as _base
from lilla_core.tool_support.tool_result import tool_error

_PROMPT_DIR = Path(__file__).resolve().parent.parent / "prompts"
_PROMPT_STEM = "llm_web_expert"

#: 既定プロンプトの言語の選び方（`ui.locale` に一致する言語の次に試す順）。
_PROMPT_FALLBACK_LOCALES = ("ja", "en")

#: 専門家が使うツールの既定値。非公開データを返すツールは入れない。
DEFAULT_AVAILABLE_TOOLS = ("llm_web_search", "llm_web_fetch")


def _build_schema() -> dict:
    """`llm_expert` の SCHEMA をもとに、依頼文の説明だけを Web 専門家向けに替えて返す。

    `llm_expert` の説明は背景情報（直近のやりとりの要約など）を書くよう促すが、依頼文は
    検索クエリや取得する URL として外部へ送られうるため、個人情報を書かないよう促す。
    """
    schema = copy.deepcopy(_base.SCHEMA)
    function = schema["function"]
    function["name"] = "llm_web_expert"
    function["description"] = "ウェブの検索とページの閲覧を専門家エージェントに任せます。"
    function["parameters"]["properties"]["prompt"]["description"] = (
        "専門家への依頼内容。調べたいこと・読んでほしい URL・ほしい答えの形を具体的に書く。"
        "専門家には会話が見えないので、調べるのに必要な前提も書く。"
        "依頼内容は検索クエリや URL として外部へ送られることがあるため、"
        "個人情報や、ノート・メモリなどの非公開の内容は書かない。"
    )
    return schema


SCHEMA = _build_schema()


def select_default_prompt_path(locale: str | None) -> Path:
    """`ui.locale` から同梱の既定プロンプトのファイルを選ぶ（`locale` → `ja` → `en`）。

    Raises:
        ValueError: どの言語のファイルも見つからない場合。
    """
    for lang in (locale, *_PROMPT_FALLBACK_LOCALES):
        path = _PROMPT_DIR / f"{_PROMPT_STEM}.{lang}.md"
        if lang and path.is_file():
            return path
    raise ValueError("llm_web_expert has no bundled default prompt")


async def execute(input: dict, context: dict) -> dict[str, Any]:
    """省略された設定を既定値で埋めて `llm_expert` を実行し、回答を囲んで返す。

    Args:
        input: `{"prompt": "依頼内容"}`。
        context: ツール実行 context（ツール YAML の設定を含む）。

    Returns:
        `llm_expert` の結果辞書。成功時は `data`（回答）を `<external_content>` で囲む。
    """
    from lilla_core.core.config import get_config
    from lilla_core.extensions.web.web_tools import wrap_external_content

    tool_name = SCHEMA["function"]["name"]
    request = input.get("prompt")
    if not isinstance(request, str) or not request.strip():
        return tool_error(tool_name, None, "prompt を指定してください。")

    expert_context = dict(context)
    if not expert_context.get("prompt"):
        expert_context["prompt"] = f"file:{select_default_prompt_path(get_config().ui.locale)}"
    if expert_context.get("available_tools") is None:
        expert_context["available_tools"] = list(DEFAULT_AVAILABLE_TOOLS)

    result = {**await _base.execute(input, expert_context), "tool_name": tool_name}
    if result.get("success") and result.get("data"):
        result["data"] = wrap_external_content(str(result["data"]), "web_expert")
    return result
