"""観測用ダッシュボードの設定画面「拡張機能」の一覧のカードのテスト。

ブラウザは動かさず、静的ファイル（`index.html` / `style.css`）の中身を確かめる。
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

DASHBOARD_DIR = Path(__file__).resolve().parents[1] / "src" / "lilla_core" / "dashboard"

NO_ITEMS_TEXT = "設定する項目はありません"


@pytest.fixture
def index_html() -> str:
    """`index.html` の中身を返す。"""
    return (DASHBOARD_DIR / "index.html").read_text(encoding="utf-8")


@pytest.fixture
def style_css() -> str:
    """`style.css` の中身を返す。"""
    return (DASHBOARD_DIR / "style.css").read_text(encoding="utf-8")


def _list_block(index_html: str) -> str:
    """拡張機能の一覧（`settings-ext-list`）の `x-for` のテンプレート部分を返す。"""
    start = index_html.index('<div class="settings-ext-list">')
    end = index_html.index("<!-- 1 つの拡張の設定 -->", start)
    return index_html[start:end]


def _if_block(block: str, condition: str) -> str:
    """`x-if` が `condition` のテンプレートの中身を返す。"""
    start = block.index(f'<template x-if="{condition}">')
    end = block.index("</template>", start)
    return block[start:end]


class TestExtensionListCards:
    """一覧のカードの表示と操作可否。"""

    def test_no_items_line_is_not_in_list(self, index_html) -> None:
        """一覧のカードに「設定する項目はありません」の行が無い。"""
        assert NO_ITEMS_TEXT not in _list_block(index_html)

    @pytest.mark.parametrize("condition", ["item.editable", "!item.editable"])
    def test_cards_have_two_lines(self, index_html, condition) -> None:
        """どちらのカードも表示名（バッジつき）と拡張の名前の 2 行。"""
        card = _if_block(_list_block(index_html), condition)
        assert '<span x-text="item.display_name"></span>' in card
        assert "item.kind === 'builtin'\">Built-in</span>" in card
        assert "item.kind === 'official'\">Official</span>" in card
        assert '<span class="ext-sub" x-text="item.name"></span>' in card
        assert card.count('class="ext-sub"') == 1

    def test_editable_card_navigates(self, index_html) -> None:
        """設定する項目のある拡張のカードはボタンで、選ぶと設定を開く。"""
        card = _if_block(_list_block(index_html), "item.editable")
        assert (
            '<button class="settings-ext-item" @click="navigateHash(item.settings_hash)">'
            in card
        )

    def test_non_editable_card_has_no_navigation(self, index_html) -> None:
        """設定する項目の無い拡張のカードはボタンでもリンクでもなく、遷移処理が無い。"""
        card = _if_block(_list_block(index_html), "!item.editable")
        assert "<button" not in card
        assert "<a " not in card
        assert "@click" not in card
        assert "x-on:" not in card
        assert "navigateHash" not in card
        assert "href" not in card
        assert '<div class="settings-ext-item settings-ext-item-disabled">' in card

    def test_detail_page_still_shows_no_items(self, index_html) -> None:
        """個別の設定画面では、これまでどおり「設定する項目はありません」を出す。"""
        detail = index_html[index_html.index("<!-- 1 つの拡張の設定 -->"):]
        assert 'x-show="settingsItem() && !settingsItem().editable"' in detail
        assert NO_ITEMS_TEXT in detail


class TestExtensionListStyle:
    """一覧のカードのスタイル。"""

    def test_hover_applies_only_to_button(self, style_css) -> None:
        """ホバー時の枠線の色は button のカードだけに付く。"""
        assert "button.settings-ext-item:hover { border-color: var(--accent); }" in style_css
        assert not re.search(r"(^|[\s,}])\.settings-ext-item:hover", style_css)

    def test_disabled_card_is_dim_without_pointer(self, style_css) -> None:
        """選べないカードはポインタカーソルを付けず、薄く表示する。"""
        match = re.search(r"\.settings-ext-item-disabled\s*\{([^}]*)\}", style_css)
        assert match is not None
        rule = match.group(1)
        assert "cursor: default" in rule
        assert "opacity:" in rule
