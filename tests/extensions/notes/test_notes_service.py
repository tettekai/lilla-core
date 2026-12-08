"""`lilla_core.extensions.notes.service` と `NotesStorage` のテスト。"""
from __future__ import annotations

import logging
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from lilla_core.core.file_storage import (
    FileStorageExistsError,
    FileStorageNotFoundError,
    FileStorageNotTextError,
    FileStoragePathError,
)
from lilla_core.extensions.notes import service
from lilla_core.extensions.notes.errors import NotesError, NotesTooLargeError
from lilla_core.extensions.notes.storage import NotesStorage

#: 拡張が `journal/` を宣言した状態で動かす（notes 自身の `user/` と 2 つのトップレベルを使うため）。
pytestmark = pytest.mark.usefixtures("journal_dir")


class TestWriteAndRead:
    """書き込みと読み取り。"""

    async def test_create_overwrite_append(self, notes_repo) -> None:
        """create → overwrite → append の順に書け、作ったかどうかと文字数を返す。"""
        result = await service.write_note("journal/a.md", "abc", "create")
        assert (result.path, result.created, result.size) == ("journal/a.md", True, 3)
        result = await service.write_note("journal/a.md", "xy", "overwrite")
        assert (result.created, result.size) == (False, 2)
        result = await service.write_note("journal/a.md", "z", "append")
        assert (result.created, result.size) == (False, 3)
        assert (await service.read_note("journal/a.md")).content == "xyz"

    async def test_create_existing(self, notes_repo) -> None:
        """create で既にあれば `FileStorageExistsError`。"""
        await service.write_note("user/a.md", "x", "create")
        with pytest.raises(FileStorageExistsError):
            await service.write_note("user/a.md", "y", "create")

    async def test_overwrite_keeps_previous_version(self, notes_repo) -> None:
        """上書きの前の内容は直前の版に残る。"""
        await service.write_note("user/a.md", "old", "create")
        await service.write_note("user/a.md", "new", "overwrite")
        version = await service.get_previous_version("user/a.md")
        assert (version.content, version.reason) == ("old", "overwrite")

    async def test_nfc_paths_are_the_same_file(self, notes_repo) -> None:
        """NFD で書いても NFC の同じファイルになる。"""
        import unicodedata

        await service.write_note("user/がく.md", "a", "create")
        with pytest.raises(FileStorageExistsError):
            await service.write_note(unicodedata.normalize("NFD", "user/がく.md"), "b", "create")

    async def test_size_limit(self, notes_repo) -> None:
        """書いた後の本文が上限を超えれば断る（append は合計で見る）。"""
        with pytest.raises(NotesTooLargeError):
            await service.write_note("user/a.md", "x" * 101, "overwrite")
        await service.write_note("user/a.md", "x" * 100, "overwrite")
        with pytest.raises(NotesTooLargeError):
            await service.write_note("user/a.md", "y", "append")

    async def test_too_large_is_a_file_storage_not_text_error(self, notes_repo) -> None:
        """大きすぎるときはコアの `FileStorageNotTextError` としても捕まえられる。"""
        with pytest.raises(FileStorageNotTextError):
            await service.write_note("user/a.md", "x" * 101, "overwrite")

    async def test_cannot_write_to_a_directory(self, notes_repo) -> None:
        """配下にノートがあるパスには書けない。"""
        await service.write_note("journal/a.md", "x", "create")
        with pytest.raises(FileStoragePathError):
            await service.write_note("journal", "x", "overwrite")

    async def test_cannot_write_under_a_file(self, notes_repo) -> None:
        """親の要素がファイルなら書けない。"""
        await service.write_note("user/memo", "x", "create")
        with pytest.raises(FileStoragePathError, match="user/memo"):
            await service.write_note("user/memo/a.md", "x", "create")

    async def test_rejects_non_string_content(self, notes_repo) -> None:
        """`content` が文字列でなければ断る。"""
        with pytest.raises(NotesError):
            await service.write_note("user/a.md", 1, "overwrite")

    async def test_rejects_unknown_mode(self, notes_repo) -> None:
        """知らない `mode` は `ValueError`。"""
        with pytest.raises(ValueError):
            await service.write_note("user/a.md", "x", "replace")

    async def test_read_missing(self, notes_repo) -> None:
        """無いノートは `FileStorageNotFoundError`。"""
        with pytest.raises(FileStorageNotFoundError):
            await service.read_note("none.md")


class TestListAndExists:
    """一覧と存在確認。"""

    async def test_list_derives_directories(self, notes_repo) -> None:
        """ディレクトリはパスの接頭辞から導き、名前順に返す。"""
        for path in ("user/b.md", "journal/2026/01.md", "journal/x.md", "user/a.md"):
            await service.write_note(path, "x", "create")

        top = await service.list_entries("")
        assert [(e.path, e.type) for e in top] == [
            (".gitignore", "file"), ("journal", "dir"), ("user", "dir"),
        ]
        user = await service.list_entries("user")
        assert [(e.path, e.type) for e in user] == [
            ("user/a.md", "file"), ("user/b.md", "file"),
        ]
        journal = await service.list_entries("journal")
        assert [(e.path, e.type) for e in journal] == [
            ("journal/2026", "dir"), ("journal/x.md", "file"),
        ]
        assert journal[0].size is None
        assert journal[0].modified_time is not None
        assert journal[1].size == 1

    async def test_list_new_top(self, notes_repo) -> None:
        """作ったばかりのリポジトリの最上位はルートの `.gitignore` だけ。"""
        assert [(e.path, e.type) for e in await service.list_entries("")] == [(".gitignore", "file")]

    async def test_list_missing_or_file(self, notes_repo) -> None:
        """無いディレクトリは不在、ファイルはパスの誤り。"""
        await service.write_note("user/a.md", "x", "create")
        with pytest.raises(FileStorageNotFoundError):
            await service.list_entries("none")
        with pytest.raises(FileStoragePathError):
            await service.list_entries("user/a.md")

    async def test_exists(self, notes_repo) -> None:
        """ファイルもディレクトリも True、無ければ False。"""
        await service.write_note("journal/a.md", "x", "create")
        assert await service.exists("journal/a.md") is True
        assert await service.exists("journal") is True
        assert await service.exists("") is True
        assert await service.exists("none") is False

    async def test_list_all(self, notes_repo) -> None:
        """すべてのファイルをパス順に返す。"""
        for path in ("user/b/c.md", "user/a.md"):
            await service.write_note(path, "x", "create")
        assert [e.path for e in await service.list_all()] == [
            ".gitignore", "user/a.md", "user/b/c.md",
        ]


class TestSearch:
    """検索。"""

    async def test_matches_lines_case_insensitively(self, notes_repo) -> None:
        """大文字小文字を区別せず、該当行を行番号つきで返す。"""
        await service.write_note("user/a.md", "first\nHello World\nlast", "create")
        await service.write_note("journal/b.md", "hello", "create")
        await service.write_note("user/c.md", "nothing", "create")

        matches, truncated = await service.search("", "hello")
        assert [(m.path, m.line, m.text) for m in matches] == [
            ("journal/b.md", 1, "hello"), ("user/a.md", 2, "Hello World"),
        ]
        assert truncated is False

    async def test_scoped_to_directory(self, notes_repo) -> None:
        """path を指定すると配下だけを探す。"""
        await service.write_note("user/a.md", "hello", "create")
        await service.write_note("journal/b.md", "hello", "create")
        matches, _ = await service.search("journal", "hello")
        assert [m.path for m in matches] == ["journal/b.md"]

    async def test_result_limit(self, notes_repo) -> None:
        """該当行の上限を超えたら `truncated`。"""
        await service.write_note("user/a.md", "x\nx\nx", "create")
        matches, truncated = await service.search("", "x", max_results=2)
        assert len(matches) == 2
        assert truncated is True


class TestDeleteAndRestore:
    """削除と直前の版への復元。"""

    async def test_delete_then_restore(self, notes_repo) -> None:
        """削除しても直前の版から戻せる。"""
        await service.write_note("user/a.md", "keep", "create")
        await service.delete_note("user/a.md")
        with pytest.raises(FileStorageNotFoundError):
            await service.read_note("user/a.md")
        await service.restore_previous_version("user/a.md")
        assert (await service.read_note("user/a.md")).content == "keep"

    async def test_restore_swaps_versions(self, notes_repo) -> None:
        """戻す前の内容は新しい直前の版になる。"""
        await service.write_note("user/a.md", "v1", "create")
        await service.write_note("user/a.md", "v2", "overwrite")
        await service.restore_previous_version("user/a.md")
        assert (await service.read_note("user/a.md")).content == "v1"
        assert (await service.get_previous_version("user/a.md")).content == "v2"

    async def test_missing(self, notes_repo) -> None:
        """無いものの削除・直前の版の取得・復元は不在。"""
        with pytest.raises(FileStorageNotFoundError):
            await service.delete_note("user/a.md")
        with pytest.raises(FileStorageNotFoundError):
            await service.get_previous_version("user/a.md")
        with pytest.raises(FileStorageNotFoundError):
            await service.restore_previous_version("user/a.md")


class TestWritableTopLevel:
    """ルート直下と許可されていないトップレベルへの書き込みの拒否。"""

    @pytest.mark.parametrize(
        "path",
        ["a.md", ".gitignore", ".gitattributes", "other/a.md", "Journal/a.md", "journal", "user"],
    )
    async def test_rejects_outside_allowed_dirs(self, notes_repo, path) -> None:
        """ルート直下のファイル（`.gitignore` を含む）・許可リスト外のトップレベルへは、どの mode でも書けない。"""
        from lilla_core.extensions.notes.repository import INITIAL_GITIGNORE

        for mode in ("create", "overwrite", "append"):
            with pytest.raises(FileStoragePathError, match="user/、journal/"):
                await service.write_note(path, "x", mode)
        assert [e.path for e in await service.list_entries("")] == [".gitignore"]
        assert (await service.read_note(".gitignore")).content == INITIAL_GITIGNORE

    @pytest.mark.parametrize("path", ["journal/2026-11-08.md", "user/a.md", "user/x/y/z.md"])
    async def test_allows_allowed_dirs(self, notes_repo, path) -> None:
        """宣言された `journal/`・notes 自身の `user/` の配下は作成・更新できる。"""
        await service.write_note(path, "a", "create")
        await service.write_note(path, "b", "overwrite")
        await service.write_note(path, "c", "append")
        assert (await service.read_note(path)).content == "bc"

    async def test_existing_root_file_can_be_read_and_deleted(self, notes_repo) -> None:
        """ルート直下の既存ファイルは読め、一覧・検索に出て、削除できるが、上書き・復元はできない。"""
        await notes_repo.commit({"old.md": "legacy"}, "create: old.md")
        assert (await service.read_note("old.md")).content == "legacy"
        assert [e.path for e in await service.list_entries("")] == [".gitignore", "old.md"]
        assert [m.path for m in (await service.search("", "legacy"))[0]] == ["old.md"]
        with pytest.raises(FileStoragePathError):
            await service.write_note("old.md", "new", "overwrite")
        await service.delete_note("old.md")
        assert await service.exists("old.md") is False
        with pytest.raises(FileStoragePathError):
            await service.restore_previous_version("old.md")

    async def test_follows_declarations(self, notes_repo, declare_notes_dirs) -> None:
        """拡張が宣言したトップレベルへは書け、宣言していないものへは書けない。"""
        declare_notes_dirs({"system": {"ja": "x", "en": "x"}})
        await service.write_note("system/a.md", "x", "create")
        assert await service.exists("system/a.md") is True
        with pytest.raises(FileStoragePathError, match="user/、system/"):
            await service.write_note("journal/a.md", "x", "create")

    async def test_undeclared_dir_stays_readable(self, notes_repo, declare_notes_dirs) -> None:
        """宣言していた拡張を外しても、既存のファイルは読み取り・一覧・検索・削除ができ、書き込みだけが止まる。"""
        await service.write_note("journal/a.md", "kept", "create")
        declare_notes_dirs({})
        assert (await service.read_note("journal/a.md")).content == "kept"
        assert [e.path for e in await service.list_entries("journal")] == ["journal/a.md"]
        assert [m.path for m in (await service.search("", "kept"))[0]] == ["journal/a.md"]
        for mode in ("overwrite", "append"):
            with pytest.raises(FileStoragePathError):
                await service.write_note("journal/a.md", "x", mode)
        with pytest.raises(FileStoragePathError):
            await service.restore_previous_version("journal/a.md")
        await service.delete_note("journal/a.md")
        assert await service.exists("journal/a.md") is False

    async def test_only_user_without_declarations(self, notes_repo, declare_notes_dirs) -> None:
        """どの拡張も宣言していなければ、書けるのは `user/` だけ（`diary/` も書けない）。"""
        declare_notes_dirs({})
        await service.write_note("user/a.md", "x", "create")
        for path in ("diary/a.md", "journal/a.md"):
            with pytest.raises(FileStoragePathError, match="書けるのは次のディレクトリの配下だけです: user/（"):
                await service.write_note(path, "x", "create")

    async def test_storage_rejects_root(self, notes_repo) -> None:
        """保存先 `notes` からもルート直下へは書けず、`journal/` 配下へは書ける。"""
        storage = NotesStorage()
        with pytest.raises(FileStoragePathError):
            await storage.write("a.md", "x", mode="create")
        await storage.write("user/a.md", "x", mode="create")
        await storage.write("journal/a.md", "x", mode="create")


class TestNotesStorage:
    """コアの `FileStorage` としての振る舞い。"""

    async def test_round_trip(self, notes_repo) -> None:
        """write / read / list / exists が service と同じ結果になる。"""
        storage = NotesStorage()
        assert storage.read_only is False
        result = await storage.write("journal/2026-11-08.md", "本文", mode="create")
        assert (result.path, result.created) == ("journal/2026-11-08.md", True)
        assert await storage.read("journal/2026-11-08.md") == "本文"
        entries = await storage.list("")
        assert [(e.path, e.type) for e in entries] == [(".gitignore", "file"), ("journal", "dir")]
        assert await storage.exists("journal/2026-11-08.md") is True

    async def test_errors_are_file_storage_errors(self, notes_repo) -> None:
        """失敗はコアの `FileStorage` の例外で分かる。"""
        storage = NotesStorage()
        with pytest.raises(FileStoragePathError):
            await storage.read("../x")
        with pytest.raises(FileStorageNotFoundError):
            await storage.read("none.md")
        with pytest.raises(FileStoragePathError):
            await storage.write(".gitignore", "x", mode="overwrite")


class TestLargeDeletionAlert:
    """大量削除の通知。"""

    @pytest.fixture
    def notes_config(self):
        """3 行以上消えたら通知する設定。"""
        from lilla_core.extensions.notes import NotesConfig

        return NotesConfig(max_content_chars=10_000, deletion_alert_lines=3)

    @pytest.fixture(autouse=True)
    def plain_messages(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """文言はキーと引数をそのまま並べた形にする（カタログの中身に依らず確かめるため）。"""
        from lilla_core.ui import messages

        monkeypatch.setattr(
            messages,
            "t",
            lambda key, **params: " ".join([key, *(f"{k}={v}" for k, v in sorted(params.items()))]),
        )

    async def test_overwrite_removing_many_lines(self, notes_repo, alert) -> None:
        """消えた行が閾値以上なら、行数・コミット・パッチを添えて通知する（書き込みは成功）。"""
        await service.write_note("user/a.md", "1\n2\n3\n4\n", "create")
        result = await service.write_note("user/a.md", "1\nnew\n", "overwrite")
        assert result.size == 6
        assert (await service.read_note("user/a.md")).content == "1\nnew\n"

        alert.assert_awaited_once()
        message = alert.await_args.args[1]
        assert message.startswith("notes.alert.large_deletion ")
        assert "path=user/a.md" in message and "removed=3" in message and "added=1" in message
        assert f"commit={alert.await_args.kwargs['attachment_name'][6:18]}" in message
        kwargs = alert.await_args.kwargs
        assert kwargs["attachment_name"].startswith("notes-") and kwargs["attachment_name"].endswith(".patch")
        assert "-2\n" in kwargs["attachment_text"] and "+new\n" in kwargs["attachment_text"]

    async def test_below_threshold_or_append(self, notes_repo, alert) -> None:
        """閾値未満・追記・作成では通知しない。"""
        await service.write_note("user/a.md", "1\n2\n3\n", "create")
        await service.write_note("user/a.md", "1\n2\n", "overwrite")
        await service.write_note("user/a.md", "x\ny\nz\n", "append")
        alert.assert_not_awaited()

    async def test_delete_counts_all_lines(self, notes_repo, alert) -> None:
        """ファイルの削除は全行を消えた行として数える。"""
        await service.write_note("user/a.md", "1\n2\n3\n", "create")
        await service.delete_note("user/a.md")
        alert.assert_awaited_once()
        assert "removed=3" in alert.await_args.args[1]

    async def test_restore_can_alert(self, notes_repo, alert) -> None:
        """直前の版へ戻して行が消えるときも通知する。"""
        await service.write_note("user/a.md", "1\n", "create")
        await service.write_note("user/a.md", "1\n2\n3\n4\n", "overwrite")
        await service.restore_previous_version("user/a.md")
        alert.assert_awaited_once()

    async def test_alert_failure_does_not_fail_write(self, notes_repo, alert) -> None:
        """通知に失敗しても書き込みは成功させる。"""
        alert.side_effect = RuntimeError("discord down")
        await service.write_note("user/a.md", "1\n2\n3\n", "create")
        await service.delete_note("user/a.md")
        assert await service.exists("user/a.md") is False

    async def test_long_patch_is_truncated(self, notes_repo, alert, monkeypatch) -> None:
        """パッチが長すぎれば切り詰める。"""
        monkeypatch.setattr(service, "MAX_ALERT_PATCH_CHARS", 10)
        await service.write_note("user/a.md", "line\n" * 5, "create")
        await service.delete_note("user/a.md")
        text = alert.await_args.kwargs["attachment_text"]
        assert text.endswith("notes.alert.patch_truncated\n")
        assert len(text) == 10 + len("\nnotes.alert.patch_truncated\n")


class TestWatchedChangeAlert:
    """拡張が `notes_watched_paths()` で申告したファイルの変更の通知。"""

    @pytest.fixture(autouse=True)
    def plain_messages(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """文言はキーと引数をそのまま並べた形にする（カタログの中身に依らず確かめるため）。"""
        from lilla_core.ui import messages

        monkeypatch.setattr(
            messages,
            "t",
            lambda key, **params: " ".join([key, *(f"{k}={v}" for k, v in sorted(params.items()))]),
        )

    @pytest.fixture
    def alert(self, info_alert: AsyncMock) -> AsyncMock:
        """このクラスでは、申告したファイルの変更の通知先（`notify_info`）を `alert` として見る。"""
        return info_alert

    async def test_uses_notify_info_not_notify_warning(
        self, notes_repo, info_alert, watch_paths, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """申告したファイルの変更は `notify_info` で知らせ、`notify_warning` は使わない。"""
        from lilla_core.core import error_notify

        warning = AsyncMock()
        monkeypatch.setattr(error_notify, "notify_warning", warning)
        watch_paths(["user/core.md"])
        await service.write_note("user/core.md", "a\n", "create")

        assert len(self._watched_messages(info_alert)) == 1
        warning.assert_not_awaited()

    def _watched_messages(self, alert) -> list[str]:
        """送られた通知のうち、申告したファイルの変更の通知の本文を返す。"""
        return [
            c.args[1] for c in alert.await_args_list
            if c.args[1].startswith("notes.alert.watched_change ")
        ]

    async def test_create_overwrite_append_delete_restore_are_notified(
        self, notes_repo, alert, watch_paths
    ) -> None:
        """作成・上書き・追記・削除・復元のどれでも、差分を添えて知らせる。"""
        watch_paths(["user/core.md"])
        await service.write_note("user/core.md", "a\n", "create")
        await service.write_note("user/core.md", "b\n", "overwrite")
        await service.write_note("user/core.md", "c\n", "append")
        await service.restore_previous_version("user/core.md")
        await service.delete_note("user/core.md")

        messages = self._watched_messages(alert)
        assert len(messages) == 5
        assert all("path=user/core.md" in m for m in messages)
        assert "added=1" in messages[0] and "removed=0" in messages[0]
        first = alert.await_args_list[0].kwargs
        assert first["attachment_name"].endswith(".patch")
        assert "--- /dev/null" in first["attachment_text"] and "+a\n" in first["attachment_text"]

    async def test_other_paths_and_unchanged_content_are_not_notified(
        self, notes_repo, alert, watch_paths
    ) -> None:
        """申告していないファイルの変更と、中身が変わらない書き込みは知らせない。"""
        watch_paths(["user/core.md"])
        await service.write_note("user/other.md", "x\n", "create")
        await service.write_note("user/core.md", "a\n", "create")
        alert.reset_mock()
        await service.write_note("user/core.md", "a\n", "overwrite")

        assert self._watched_messages(alert) == []

    async def test_nothing_is_watched_without_declarations(self, notes_repo, alert, watch_paths) -> None:
        """空のリストを返せば通知しない。"""
        watch_paths([])
        await service.write_note("user/core.md", "a\n", "create")
        assert self._watched_messages(alert) == []

    async def test_failing_or_invalid_declarations_are_skipped(
        self, notes_repo, alert, watch_paths, caplog
    ) -> None:
        """申告の例外・不正なパスは WARNING を出して飛ばし、書き込みは成功させる。"""
        watch_paths(RuntimeError("boom"))
        with caplog.at_level(logging.WARNING):
            await service.write_note("user/a.md", "a\n", "create")
        assert "notes_watched_paths() failed" in caplog.text

        watch_paths(["../x.md", "user/a.md"])
        caplog.clear()
        with caplog.at_level(logging.WARNING):
            await service.write_note("user/a.md", "b\n", "overwrite")
        assert "invalid watched notes path" in caplog.text
        assert len(self._watched_messages(alert)) == 1

    async def test_alert_failure_does_not_fail_write(self, notes_repo, alert, watch_paths) -> None:
        """通知に失敗しても書き込みは成功させる。"""
        watch_paths(["user/core.md"])
        alert.side_effect = RuntimeError("discord down")
        await service.write_note("user/core.md", "a\n", "create")
        assert (await service.read_note("user/core.md")).content == "a\n"


class TestFrontMatterChangeAlert:
    """LLM ツールの書き込みで FrontMatter の `lilla-` キーが変わったときの警告。"""

    @pytest.fixture(autouse=True)
    def plain_messages(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """文言はキーと引数をそのまま並べた形にする（カタログの中身に依らず確かめるため）。"""
        from lilla_core.ui import messages

        monkeypatch.setattr(
            messages,
            "t",
            lambda key, **params: " ".join([key, *(f"{k}={v}" for k, v in sorted(params.items()))]),
        )

    def _messages(self, alert) -> list[str]:
        """送られた通知のうち、FrontMatter の変更の警告の本文を返す。"""
        return [
            c.args[1] for c in alert.await_args_list
            if c.args[1].startswith("notes.alert.front_matter_change ")
        ]

    @staticmethod
    def _note(front_matter: str, body: str = "body\n") -> str:
        """FrontMatter つきのノートの本文を作る。"""
        return f"---\n{front_matter}---\n{body}"

    async def _llm_write(self, path: str, content: str, mode: str = "overwrite"):
        """LLM ツールとして書く。"""
        return await service.write_note(path, content, mode, source=service.SOURCE_LLM_TOOL)

    async def test_added_changed_removed(self, notes_repo, alert) -> None:
        """追加・変更・削除をキーの名前順に、前後の値とコミットを添えて 1 通で警告する。"""
        await service.write_note(
            "user/a.md", self._note("lilla-a: 1\nlilla-b: x\ntitle: t\n"), "create"
        )
        await self._llm_write("user/a.md", self._note("lilla-a: 2\nlilla-c: [1, 2]\ntitle: t\n"))

        messages = self._messages(alert)
        assert len(messages) == 1
        lines = messages[0].split("\n")
        assert lines[0].startswith("notes.alert.front_matter_change ")
        assert "path=user/a.md" in lines[0] and "commit=" in lines[0]
        commit = lines[0].split("commit=")[1].split(" ")[0]
        assert len(commit) == 40
        assert lines[1:] == [
            "notes.alert.front_matter_changed after=2 before=1 name=lilla-a",
            'notes.alert.front_matter_removed before="x" name=lilla-b',
            "notes.alert.front_matter_added after=[1, 2] name=lilla-c",
        ]
        assert (await service.read_note("user/a.md")).content.startswith("---\nlilla-a: 2\n")

    async def test_create_and_append_are_added(self, notes_repo, alert) -> None:
        """新規作成（create / append で作った場合も）で `lilla-` キーがあれば追加として警告する。"""
        await self._llm_write("user/a.md", self._note("lilla-x: 5\n"), "create")
        await self._llm_write("user/b.md", self._note("lilla-y: on\n"), "append")
        messages = self._messages(alert)
        assert len(messages) == 2
        assert "notes.alert.front_matter_added after=5 name=lilla-x" in messages[0]
        assert "path=user/b.md" in messages[1]

    async def test_non_lilla_keys_and_same_values_are_not_alerted(self, notes_repo, alert) -> None:
        """`lilla-` 以外のキーだけの変更・値が同じ・本文だけの変更・FrontMatter なしは警告しない。"""
        await self._llm_write("user/a.md", self._note("lilla-a: 1\ntitle: t\n"), "create")
        alert.reset_mock()
        await self._llm_write("user/a.md", self._note("title: u\nlilla-a: 1\n"))
        await self._llm_write("user/a.md", self._note("title: u\nlilla-a: 1\n", "other\n"))
        await self._llm_write("user/b.md", "plain\n", "create")
        await self._llm_write("user/c.md", self._note("title: t\n"), "create")
        assert self._messages(alert) == []

    async def test_other_sources_are_not_alerted(self, notes_repo, alert) -> None:
        """ダッシュボード・`NotesStorage` などの書き込み（既定の source）・削除・復元では警告しない。"""
        await service.write_note("user/a.md", self._note("lilla-a: 1\n"), "create")
        await service.write_note("user/a.md", self._note("lilla-a: 2\n"), "overwrite")
        await NotesStorage().write("user/b.md", self._note("lilla-b: 1\n"), "create")
        await service.restore_previous_version("user/a.md")
        await service.delete_note("user/a.md")
        assert self._messages(alert) == []

    async def test_parse_failure_only_logs(self, notes_repo, alert, caplog) -> None:
        """FrontMatter を読めなければ WARNING ログだけで、書き込みは成功させる。"""
        with caplog.at_level(logging.WARNING):
            result = await self._llm_write("user/a.md", self._note("lilla-a: [\n"), "create")
            await self._llm_write("user/b.md", self._note("- lilla-a\n"), "create")
        assert result.created is True
        assert "Failed to parse note front matter" in caplog.text
        assert "front matter is not a mapping" in caplog.text
        assert self._messages(alert) == []

    async def test_alert_failure_does_not_fail_write(self, notes_repo, alert, caplog) -> None:
        """通知に失敗しても書き込みは成功させる。"""
        alert.side_effect = RuntimeError("discord down")
        with caplog.at_level(logging.WARNING):
            await self._llm_write("user/a.md", self._note("lilla-a: 1\n"), "create")
        assert (await service.read_note("user/a.md")).content.startswith("---\nlilla-a: 1")
        assert "Failed to send front matter change alert" in caplog.text

    async def test_deletion_is_removed(self, alert) -> None:
        """LLM 由来の削除（将来のツール）なら、消えたキーを削除として警告する。"""
        await service.alert_front_matter_changes(
            [("user/a.md", self._note("lilla-a: 1\n"), "")], "c" * 40
        )
        message = alert.await_args.args[1]
        assert "notes.alert.front_matter_removed before=1 name=lilla-a" in message

    def test_long_values_and_backticks(self) -> None:
        """長い値は切り詰め、バッククォートは置き換える。"""
        lines = service.front_matter_change_lines({}, {"lilla-a": "`" + "x" * 500})
        assert "`" not in lines[0].split("after=")[1]
        assert "…" in lines[0]


class TestFrontMatterAlertCatalog:
    """FrontMatter の変更の警告の文言が ja / en のカタログにあること。"""

    @pytest.mark.parametrize("locale", ["ja", "en"])
    def test_keys_exist(self, locale: str) -> None:
        """どのキーもカタログにあり、引数が埋まる。"""
        import yaml

        from lilla_core.extensions import notes

        path = Path(notes.__file__).parent / "locales" / f"{locale}.yaml"
        alert = yaml.safe_load(path.read_text(encoding="utf-8"))["notes"]["alert"]
        params = {"path": "user/a.md", "commit": "c", "name": "lilla-a", "before": "1", "after": "2"}
        for key in ("front_matter_change", "front_matter_added",
                    "front_matter_changed", "front_matter_removed"):
            assert "{" not in alert[key].format(**params)


class TestDiffStats:
    """差分の行数。"""

    def test_counts(self) -> None:
        """追加・削除の行数を数える（ヘッダーは含めない）。"""
        stats = service.diff_stats("a.md", "1\n2\n3\n", "1\nx\n")
        assert (stats.added, stats.removed) == (1, 2)
        assert stats.patch.startswith("--- a/a.md\n+++ b/a.md\n")

    def test_missing_trailing_newline(self) -> None:
        """末尾に改行の無い行も 1 行と数え、パッチは行ごとに改行で終わる。"""
        stats = service.diff_stats("a.md", "1\n2", "")
        assert (stats.added, stats.removed) == (0, 2)
        assert "+++ /dev/null\n" in stats.patch
        assert stats.patch.endswith("\n")
