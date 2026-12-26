"""ダッシュボードのスキル追加ボタンのスタイルのテスト（lilla-core#443）。

ブラウザは動かさず、`style.css` の中身を確かめる。
"""

import re
from pathlib import Path

import pytest

DASHBOARD_DIR = Path(__file__).resolve().parents[1] / "src" / "lilla_core" / "dashboard"


@pytest.fixture
def style_css() -> str:
    """`style.css` の中身を返す。"""
    return (DASHBOARD_DIR / "style.css").read_text(encoding="utf-8")


def _rule_body(css: str, selector: str) -> str:
    """セレクタがそれだけで書かれた規則の本文を返す。"""
    match = re.search(r"(^|\n)" + re.escape(selector) + r"\s*\{([^}]*)\}", css)
    assert match, selector
    return match.group(2)


class TestSkillAddButton:
    """スキル追加フォームの「追加」ボタンの見た目。"""

    def test_has_padding_and_memo_button_style(self, style_css) -> None:
        """余白は 6px 14px で、枠・角丸・文字は一覧の操作ボタンと同じ。"""
        body = _rule_body(style_css, ".skill-add-form > button")
        assert "padding: 6px 14px;" in body
        for decl in (
            "background: var(--bg-tertiary);",
            "border: 1px solid var(--border);",
            "border-radius: 6px;",
            "font-size: 12px;",
            "font-family: var(--font-mono);",
        ):
            assert decl in body

    def test_disabled_looks_unclickable(self, style_css) -> None:
        """無効時は押せない見た目になる。"""
        body = _rule_body(style_css, ".skill-add-form > button:disabled")
        assert "cursor: not-allowed;" in body
        assert "opacity: 0.5;" in body

    def test_hover_highlights_border(self, style_css) -> None:
        """ホバーで枠色をアクセントにする。"""
        assert ".skill-add-form > button:hover:not(:disabled) { border-color: var(--accent); }" in style_css

    def test_memo_actions_padding_unchanged(self, style_css) -> None:
        """一覧側のボタンの余白は変えない。"""
        body = _rule_body(style_css, ".memo-actions button")
        assert "padding: 3px 10px;" in body
