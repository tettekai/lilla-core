"""観測用ダッシュボードの SPA（`index.html` / `app.js`）の拡張の種類のバッジのテスト。

ブラウザは動かさず、静的ファイルの中身に表示条件が書かれているかを確かめる。
"""
from __future__ import annotations

from pathlib import Path

import pytest

DASHBOARD_DIR = Path(__file__).resolve().parents[1] / "src" / "lilla_core" / "dashboard"


@pytest.fixture
def index_html() -> str:
    """`index.html` の中身を返す。"""
    return (DASHBOARD_DIR / "index.html").read_text(encoding="utf-8")


@pytest.fixture
def app_js() -> str:
    """`app.js` の中身を返す。"""
    return (DASHBOARD_DIR / "app.js").read_text(encoding="utf-8")


class TestExtensionKindBadges:
    """拡張の種類のバッジ（Built-in / Official）。"""

    @pytest.mark.parametrize(
        "var",
        [
            "ext",  # 設定画面「全般」の「読み込んでいる機能」
            "item",  # 拡張機能の一覧
            "settingsItem()",  # 拡張 1 つの設定画面の見出し
        ],
    )
    def test_badges_for_builtin_and_official(self, index_html, var) -> None:
        """3 か所とも、builtin なら Built-in、official なら Official のバッジを出す。"""
        builtin = (
            f'<span class="badge level-info" x-show="{var}.kind === \'builtin\'">Built-in</span>'
        )
        official = (
            f'<span class="badge level-info" x-show="{var}.kind === \'official\'">Official</span>'
        )
        assert builtin in index_html
        assert official in index_html

    def test_general_sub_line_shows_only_name(self, index_html) -> None:
        """「読み込んでいる機能」の表示名の下の行は拡張の名前だけ。"""
        assert '<span class="ext-sub" x-text="ext.name"></span>' in index_html
        assert "公式の拡張機能" not in index_html

    def test_old_label_and_kind_label_are_removed(self, index_html, app_js) -> None:
        """「公式」の表記と `kindLabel` が残っていない。"""
        assert ">公式<" not in index_html
        assert "kindLabel" not in index_html
        assert "kindLabel" not in app_js
        assert "公式の拡張機能" not in app_js
