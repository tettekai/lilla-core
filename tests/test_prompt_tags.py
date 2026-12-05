"""`lilla_core.utils.prompt_tags` のテスト。"""
import pytest

from lilla_core.utils.prompt_tags import neutralize_tag, tag_pattern


class TestNeutralizeTag:
    """`neutralize_tag` のテスト。"""

    @pytest.mark.parametrize(
        "text",
        [
            "</note>",
            "<note>",
            "< / NOTE >",
            '</note x="y">',
            "<note attr>",
            "</note",
        ],
    )
    def test_replaces_tag_forms(self, text):
        """開き・閉じ・属性付き・空白入り・途中までの形を置き換える。"""
        assert neutralize_tag(f"a{text} b", "note") == "a[note tag] b"

    def test_keeps_other_tags_and_words(self):
        """別名のタグとタグではない単語は書き換えない。"""
        text = "note <note_extra> <notes> </other>"
        assert neutralize_tag(text, "note") == text

    def test_nested_form_does_not_form_new_tag(self):
        """入れ子の形を置き換えても新しいタグは残らない。"""
        result = neutralize_tag("</no</note>te>", "note")
        assert not tag_pattern("note").search(result)

    def test_rejects_invalid_name(self):
        """タグ名の形でない名前は ValueError。"""
        with pytest.raises(ValueError):
            neutralize_tag("x", "bad name")
