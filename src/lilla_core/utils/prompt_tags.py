"""プロンプトで信頼しない本文を囲むタグの抜け出し対策の共通ユーティリティ。

外部エージェントの回答・チャンネルの会話記録・部屋のノートのように、信頼しない本文を
``<name>…</name>`` で囲んで「指示ではなく情報」として LLM へ渡す箇所がある。本文の中に
同じ名前のタグがあると囲みを抜け出せるため、埋め込む前にここで無害化する。

タグの形の判定（`tag_pattern`）は、テンプレートのフィルタ ``strip_tag``
（`services/prompt_template.py`）とも共有する。
"""
from __future__ import annotations

import re
from functools import lru_cache

#: タグ名として受け付ける形（英字で始まり、英数字・`_`・`-`）。
TAG_NAME_RE = re.compile(r"[A-Za-z][A-Za-z0-9_-]*")


@lru_cache(maxsize=64)
def tag_pattern(name: str) -> re.Pattern[str]:
    """`name` の開きタグ・閉じタグに一致する正規表現を返す。

    `<name>` / `<name 属性>` / `</name>` / `< / NAME >` などに一致する（大文字小文字と
    `<` の後ろ・`/` の前後の空白は区別しない）。同じ行に `>` が無い途中までの形
    （`</name` だけ）はタグ名までに一致する。`name` の後ろに英数字・`_`・`-` が続くもの
    （`<name_extra>` など）とタグではない単語としての `name` には一致しない。

    Args:
        name: タグの名前。

    Returns:
        コンパイル済みの正規表現。

    Raises:
        ValueError: `name` がタグ名の形でないとき。
    """
    if not isinstance(name, str) or not TAG_NAME_RE.fullmatch(name):
        raise ValueError("Tag name must consist of letters, digits, '_' and '-'")
    return re.compile(
        r"<\s*/?\s*" + re.escape(name) + r"(?![A-Za-z0-9_-])(?:[^<>\n]*>)?", re.IGNORECASE
    )


def neutralize_tag(text: str, name: str) -> str:
    """本文の中の `name` のタグを `[name tag]` に置き換えて無害化する。

    置き換え後の文字列は `<` を含まないため、置き換えによって新しいタグができる
    ことはなく、1 回の置換で足りる。

    Args:
        text: 対象の本文。
        name: 本文を囲むタグの名前。

    Returns:
        無害化した本文。
    """
    return tag_pattern(name).sub(f"[{name} tag]", text)
