"""`lilla_core.core.extension` の `Extension` とロード・参照 API のテスト。"""
from __future__ import annotations

import importlib
import inspect
import logging
import os
import sys
from pathlib import Path
from types import ModuleType
from unittest.mock import AsyncMock, MagicMock

import pytest
from pydantic import BaseModel

from lilla_core.core import extension as ext_module
from lilla_core.core.extension import Extension
from lilla_core.testing import use_extensions as use_extensions_cm


def config_module():
    """`load_extensions()` が実際に触る `lilla_core.core.config` を都度解決する。

    他のテストモジュールが `sys.modules` から `lilla_core.core.config` を
    取り除くことがあり、その後の再 import では別のモジュールオブジェクトに
    なる。import 時に束縛した参照では `set_config()` の相手とズレるため、
    参照のたびに `sys.modules` から引き直す。
    """
    import lilla_core.core.config as module

    return module


@pytest.fixture(autouse=True)
def _isolate_registry():
    """登録内容はプロセス全体で共有されるため、テストごとに前後で復元する。

    `load_extensions()` は設定の合成まで行い `set_config()` するため、拡張の
    登録内容だけでなくプロセスの設定インスタンスと OS 変数名のレジストリも
    元へ戻す必要がある。その退避と復元はコアが拡張リポジトリ向けに公開している
    `lilla_core.testing.use_extensions()` がそのまま担うので、そちらを使う。
    """
    with use_extensions_cm():
        yield


class SampleSectionConfig(BaseModel):
    """テスト用の YAML セクションモデル（全フィールドにデフォルトあり）。"""

    value: str = "default"


class OtherSectionConfig(BaseModel):
    """`SampleSectionConfig` と区別するためのもう 1 つのセクションモデル。"""

    other: int = 0


def _make_module(name: str, attrs: dict) -> ModuleType:
    """`sys.modules` へ差し込むためのダミーモジュールを組み立てる。"""
    module = ModuleType(name)
    for key, value in attrs.items():
        setattr(module, key, value)
    return module


@pytest.fixture
def register_module(monkeypatch: pytest.MonkeyPatch):
    """import パスに対応するダミーモジュールを `sys.modules` へ差し込むヘルパー。"""
    def _register(name: str, **attrs) -> ModuleType:
        module = _make_module(name, attrs)
        monkeypatch.setitem(sys.modules, name, module)
        return module

    return _register


# ---------------------------------------------------------------------------
# TestExtensionDefaults
# ---------------------------------------------------------------------------


class TestExtensionDefaults:
    """貢献・フックのデフォルトが「空・何もしない」であること。"""

    def test_contribution_defaults_are_empty(self) -> None:
        """オーバーライドしなければ何も貢献しない。"""
        ext = Extension()
        assert ext.config_model() is None
        assert ext.env_fields() == {}
        assert ext.tool_roots() == []
        assert ext.tool_config_roots() == []
        assert ext.command_packages() == []
        assert ext.startup_repos() == []
        assert ext.tool_context_providers() == {}
        assert ext.result_deliveries() == {}
        assert ext.client_prompt_providers() == {}
        assert ext.conversation_start_hooks() == {}
        assert ext.default_prompt() is None
        assert ext.requires == ()
        assert ext.api_version == ext_module.EXTENSION_API_VERSION
        assert ext.required_env_fields() == []
        assert ext.required_tool_context_keys() == []
        assert ext.http_routes() == []
        assert ext.config_template_dir() is None

    async def test_on_message_default_is_false(self) -> None:
        """デフォルトの `on_message` は「処理しなかった」を返す。"""
        assert await Extension().on_message(MagicMock()) is False

    async def test_setup_default_does_nothing(self) -> None:
        """デフォルトの `setup` は何もせず None を返す。"""
        ctx = ext_module.SetupContext(tools={}, llm_tools={}, bot=MagicMock(), config=MagicMock())
        assert await Extension().setup(ctx) is None


# ---------------------------------------------------------------------------
# TestLoadExtensions（`${CONFIG_ROOT}/extensions/<拡張名>/extension.yaml` からの読み込み）
# ---------------------------------------------------------------------------


class NestedItemConfig(BaseModel):
    """入れ子の未知キーの検出を確かめるための要素モデル。"""

    id: str = ""


class NestedSectionConfig(BaseModel):
    """モデルのリストを持つセクションモデル。"""

    items: list[NestedItemConfig] = []
    child: NestedItemConfig | None = None


class SampleSettings(BaseModel):
    """ダッシュボードで編集する設定のモデル（`config` に書いてはいけない項目）。"""

    template: str = ""


@pytest.fixture
def config_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """最小構成の lilla.yaml を置いた `CONFIG_ROOT` を用意する。

    cwd も `tmp_path` へ移し、リポジトリ直下の `.env` を読まないようにする。
    """
    from lilla_core.testing import write_minimal_lilla_yaml

    monkeypatch.setenv("CONFIG_ROOT", str(tmp_path))
    monkeypatch.delenv("LILLA_EXTENSIONS", raising=False)
    monkeypatch.chdir(tmp_path)
    write_minimal_lilla_yaml(tmp_path)
    return tmp_path


#: ビルトイン拡張（ディレクトリが無くても常に読み込まれる）の既定のロード順。
_BUILTINS = ["notes", "memory"]


def _names(extensions) -> list[str]:
    """拡張の名前をロード順に並べ、ビルトイン拡張を除いたリストを返す。"""
    return [e.name for e in extensions if e.name not in _BUILTINS]


def _write_ext(config_root: Path, name: str, text: str = "") -> Path:
    """`extensions/<name>/extension.yaml` に生のテキストを書く。"""
    directory = config_root / "extensions" / name
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "extension.yaml"
    path.write_text(text, encoding="utf-8")
    return path


class TestLoadExtensions:
    """`load_extensions()` が設定ディレクトリから拡張を読み込むこと。"""

    def test_no_extensions_dir_loads_only_builtins(self, config_root: Path) -> None:
        """`extensions/` が無ければビルトイン拡張だけを既定値で読み込む。"""
        assert [e.name for e in ext_module.load_extensions()] == _BUILTINS
        assert [e.name for e in ext_module.get_extensions()] == _BUILTINS
        assert config_module().get_config().extensions.notes.max_content_chars == 1_000_000

    def test_builtin_extension_yaml_config_is_read(self, config_root: Path) -> None:
        """ビルトイン拡張でも `extension.yaml` を置けば `config` を読む。"""
        from lilla_core.testing import write_extension_yaml

        write_extension_yaml(config_root, "notes", {"max_read_chars": 1234})

        assert [e.name for e in ext_module.load_extensions()] == _BUILTINS
        assert config_module().get_config().extensions.notes.max_read_chars == 1234

    def test_builtin_directory_without_extension_yaml_is_allowed(
        self, config_root: Path
    ) -> None:
        """ビルトイン拡張のディレクトリは `extension.yaml` が無くても既定値で読み込む。"""
        (config_root / "extensions" / "notes" / "tools").mkdir(parents=True)

        assert [e.name for e in ext_module.load_extensions()] == _BUILTINS

    @pytest.mark.parametrize(
        ("text", "message"),
        [
            ("enabled: false\n", "built-in extension and cannot be disabled"),
            ("module: lilla_core.extensions.notes\n", "built-in extension and its module"),
            ("module:\n", "built-in extension and its module"),
        ],
    )
    @pytest.mark.parametrize("name", _BUILTINS)
    def test_builtin_cannot_be_disabled_or_replaced(
        self, name: str, text: str, message: str, config_root: Path
    ) -> None:
        """ビルトイン拡張の `extension.yaml` に `enabled: false` か `module` があれば落とす。"""
        _write_ext(config_root, name, text)

        with pytest.raises(ValueError, match=message):
            ext_module.load_extensions()

    def test_builtin_enabled_true_is_allowed(self, config_root: Path) -> None:
        """`enabled: true` は書いてもよい（既定と同じため）。"""
        _write_ext(config_root, "memory", "enabled: true\n")

        assert [e.name for e in ext_module.load_extensions()] == _BUILTINS

    def test_loads_module_and_config(
        self, config_root: Path, register_module, make_extension
    ) -> None:
        """`module` の拡張を読み込み、`config` の値が `cfg.extensions.<節名>` に入る。"""
        from lilla_core.testing import write_extension_yaml

        register_module(
            "third_party.pack",
            extension=make_extension("my-cfg", config_model=SampleSectionConfig),
        )
        write_extension_yaml(
            config_root, "my-cfg", {"value": "set"}, module="third_party.pack"
        )

        loaded = ext_module.load_extensions()

        assert _names(loaded) == ["my-cfg"]
        assert config_module().get_config().extensions.my_cfg.value == "set"

    @pytest.mark.parametrize("text", ["", "# comment only\n", "{}\n", "config:\n", "config: {}\n"])
    def test_empty_extension_yaml_uses_defaults(
        self, text: str, config_root: Path, register_module, make_extension
    ) -> None:
        """空・コメントだけ・`{}`・空の `config` はすべて既定値として受け付ける。"""
        register_module(
            "lilla_core.extensions.short_demo",
            extension=make_extension("short-demo", config_model=SampleSectionConfig),
        )
        _write_ext(config_root, "short-demo", text)

        ext_module.load_extensions()

        assert config_module().get_config().extensions.short_demo.value == "default"

    def test_official_extension_omits_module(
        self, config_root: Path, register_module, make_extension
    ) -> None:
        """`module` を省略すると `lilla_core.extensions.<名前のハイフンを _ にしたもの>` を読む。"""
        register_module(
            "lilla_core.extensions.short_demo", extension=make_extension("short-demo")
        )
        _write_ext(config_root, "short-demo")

        assert _names(ext_module.load_extensions()) == ["short-demo"]

    def test_non_official_without_module_raises(self, config_root: Path) -> None:
        """公式拡張パックに無い名前で `module` を省略すると、書くよう案内して落とす。"""
        _write_ext(config_root, "no-such-official-extension")

        with pytest.raises(ValueError, match="not an official extension.*Set 'module'"):
            ext_module.load_extensions()

    def test_missing_module_raises(self, config_root: Path) -> None:
        """`module` を import できなければ起動エラー。"""
        _write_ext(config_root, "x", "module: no_such_extension_module\n")

        with pytest.raises(ImportError):
            ext_module.load_extensions()

    def test_module_without_extension_attr_raises(
        self, config_root: Path, register_module
    ) -> None:
        """`extension` 属性が無いモジュールは fail-fast。"""
        register_module("bad_pack", something_else=object())
        _write_ext(config_root, "bad", "module: bad_pack\n")

        with pytest.raises(AttributeError, match="must export"):
            ext_module.load_extensions()

    def test_module_with_wrong_type_raises(self, config_root: Path, register_module) -> None:
        """`extension` が `Extension` インスタンスでなければ fail-fast。"""
        register_module("bad_pack", extension=object())
        _write_ext(config_root, "bad", "module: bad_pack\n")

        with pytest.raises(TypeError, match="Extension instance"):
            ext_module.load_extensions()

    def test_directory_name_must_match_extension_name(
        self, config_root: Path, register_module, make_extension
    ) -> None:
        """ディレクトリ名と拡張の `name` が違えば、正しい名前を示して落とす。"""
        register_module("pack_a", extension=make_extension("a"))
        _write_ext(config_root, "other", "module: pack_a\n")

        with pytest.raises(ValueError, match="must match.*extensions/a/"):
            ext_module.load_extensions()

    def test_directory_without_extension_yaml_raises(self, config_root: Path) -> None:
        """ビルトイン以外で `extension.yaml` の無いディレクトリは起動エラー。"""
        (config_root / "extensions" / "files" / "tools").mkdir(parents=True)

        with pytest.raises(ValueError, match="has no extension.yaml"):
            ext_module.load_extensions()

    def test_files_and_dot_directories_are_ignored(
        self, config_root: Path, register_module, make_extension
    ) -> None:
        """`extensions/` 直下のファイルと `.` で始まるディレクトリは見ない。"""
        register_module("pack_a", extension=make_extension("a"))
        _write_ext(config_root, "a", "module: pack_a\n")
        (config_root / "extensions" / "README.md").write_text("memo", encoding="utf-8")
        (config_root / "extensions" / ".git").mkdir()

        assert _names(ext_module.load_extensions()) == ["a"]

    @pytest.mark.parametrize(
        ("text", "message"),
        [
            ("modules: x\n", "unknown top-level key.*modules"),
            ("enabled: 'no'\n", "'enabled' must be true or false"),
            ("module: ''\n", "'module' must be a non-empty string"),
            ("module: [a]\n", "'module' must be a non-empty string"),
            ("- a\n", "top level must be a mapping"),
            ("config: [\n", "invalid YAML"),
        ],
    )
    def test_invalid_extension_yaml_raises(
        self, text: str, message: str, config_root: Path
    ) -> None:
        """未知のキー・型違い・YAML の誤りは、ファイルの場所つきで落とす。"""
        _write_ext(config_root, "x", text)

        with pytest.raises(ValueError, match=message):
            ext_module.load_extensions()

    def test_disabled_extension_is_skipped_without_inspection(
        self, config_root: Path
    ) -> None:
        """`enabled: false` なら import も `config` の検査もしない。"""
        path = _write_ext(
            config_root,
            "off",
            "module: no_such_extension_module\nenabled: false\nconfig:\n  unknown: 1\n",
        )
        (path.parent / "tools").mkdir()

        assert _names(ext_module.load_extensions()) == []

    def test_unknown_config_key_raises(
        self, config_root: Path, register_module, make_extension
    ) -> None:
        """`config` の未知キーは、入れ子の場所まで示して落とす。"""
        from lilla_core.testing import write_extension_yaml

        register_module(
            "pack_n", extension=make_extension("n", config_model=NestedSectionConfig)
        )
        write_extension_yaml(
            config_root,
            "n",
            {"items": [{"id": "a", "typo": 1}], "child": {"idd": "b"}, "nope": 1},
            module="pack_n",
        )

        with pytest.raises(
            ValueError,
            match=r"unknown config key\(s\): config\.items\[0\]\.typo, config\.child\.idd, config\.nope",
        ):
            ext_module.load_extensions()

    def test_config_for_extension_without_model_raises(
        self, config_root: Path, register_module, make_extension
    ) -> None:
        """`config_model()` を持たない拡張に `config` を書いたら落とす（空の `{}` は許す）。"""
        from lilla_core.testing import write_extension_yaml

        register_module("pack_a", extension=make_extension("a"))
        write_extension_yaml(config_root, "a", {"x": 1}, module="pack_a")

        with pytest.raises(ValueError, match="has no config"):
            ext_module.load_extensions()

        write_extension_yaml(config_root, "a", {}, module="pack_a")
        assert _names(ext_module.load_extensions()) == ["a"]

    def test_config_must_be_a_mapping(
        self, config_root: Path, register_module, make_extension
    ) -> None:
        """`config` が辞書でなければ落とす。"""
        register_module(
            "pack_a", extension=make_extension("a", config_model=SampleSectionConfig)
        )
        _write_ext(config_root, "a", "module: pack_a\nconfig: [1]\n")

        with pytest.raises(ValueError, match="'config' must be a mapping"):
            ext_module.load_extensions()

    def test_dashboard_managed_key_raises(
        self, config_root: Path, register_module, make_extension
    ) -> None:
        """ダッシュボードで編集する設定の項目を `config` に書いたら移行先を示して落とす。"""
        from lilla_core.testing import write_extension_yaml

        register_module(
            "pack_a",
            extension=make_extension(
                "a", config_model=SampleSectionConfig, settings_model=SampleSettings
            ),
        )
        write_extension_yaml(config_root, "a", {"template": "x"}, module="pack_a")

        with pytest.raises(ValueError, match="managed in the dashboard.*config.template"):
            ext_module.load_extensions()

    def test_declared_env_field_is_readable_after_load(
        self, config_root: Path, register_module, make_extension,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """ロード後の `get_config().env` で拡張の秘匿フィールドが読める。"""
        monkeypatch.setenv("SAMPLE_SECRET", "s3cret")
        register_module(
            "pack_env",
            extension=make_extension("env", env_fields={"sample_secret": "SAMPLE_SECRET"}),
        )
        _write_ext(config_root, "env", "module: pack_env\n")

        ext_module.load_extensions()

        assert config_module().get_config().env.sample_secret == "s3cret"

    def test_composition_overrides_import_side_effect_set_config(
        self, config_root: Path, register_module, make_extension
    ) -> None:
        """拡張が import 副作用で差し込んだ設定は、合成結果で上書きされる。"""
        host_instance = config_module().AppConfig()
        config_module().set_config(host_instance)
        register_module("pack_cfg", extension=make_extension("cfg"))
        _write_ext(config_root, "cfg", "module: pack_cfg\n")

        ext_module.load_extensions()

        assert config_module().get_config() is not host_instance

    def test_config_root_argument(
        self, tmp_path: Path, config_root: Path, register_module, make_extension
    ) -> None:
        """引数で渡した `config_root` の `extensions/` を読む。"""
        other = tmp_path / "other"
        other.mkdir()
        register_module("pack_a", extension=make_extension("a"))
        _write_ext(other, "a", "module: pack_a\n")

        assert _names(ext_module.load_extensions(other)) == ["a"]

    def test_config_root_from_dotenv(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, register_module, make_extension
    ) -> None:
        """`CONFIG_ROOT` が `.env` にだけあるときも、そこの `extensions/` を読む。"""
        from lilla_core.testing import write_minimal_lilla_yaml

        config_dir = tmp_path / "conf"
        config_dir.mkdir()
        write_minimal_lilla_yaml(config_dir)
        register_module("pack_a", extension=make_extension("a"))
        _write_ext(config_dir, "a", "module: pack_a\n")
        (tmp_path / ".env").write_text(f"CONFIG_ROOT={config_dir}\n", encoding="utf-8")
        monkeypatch.delenv("CONFIG_ROOT", raising=False)
        monkeypatch.delenv("LILLA_EXTENSIONS", raising=False)
        monkeypatch.chdir(tmp_path)

        values = ext_module._dotenv_file_values()

        assert ext_module._config_root(values) == config_dir
        assert [e.name for e in ext_module.scan_extension_dirs(config_dir)] == ["a"]

    def test_default_config_root(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """どちらにも無ければ `/app/config`。"""
        monkeypatch.delenv("CONFIG_ROOT", raising=False)

        assert ext_module._config_root({}) == Path("/app/config")

    def test_does_not_import_core_config_before_extensions(self, tmp_path: Path) -> None:
        """読み込みでは `core/config.py` を import せず、拡張の import が先に来る。

        `sys.modules` を書き換えると他のテストの参照とずれるため、別プロセスで確かめる。
        """
        import subprocess

        from lilla_core.testing import write_extension_yaml, write_minimal_lilla_yaml

        write_minimal_lilla_yaml(tmp_path)
        write_extension_yaml(tmp_path, "probe", module="probe_ext")
        (tmp_path / "probe_ext.py").write_text(
            "import sys\n"
            "from lilla_core.core.extension import Extension\n"
            "print('config_imported=' + str('lilla_core.core.config' in sys.modules))\n"
            "class _Probe(Extension):\n"
            "    name = 'probe'\n"
            "extension = _Probe()\n",
            encoding="utf-8",
        )
        env = {k: v for k, v in os.environ.items() if k != "LILLA_EXTENSIONS"}
        env.update(
            CONFIG_ROOT=str(tmp_path),
            PYTHONPATH=str(tmp_path) + os.pathsep
            + str(Path(ext_module.__file__).resolve().parents[2]),
        )
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                "from lilla_core.core.extension import load_extensions; load_extensions()",
            ],
            cwd=tmp_path,
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
        )

        assert result.returncode == 0, result.stderr
        assert "config_imported=False" in result.stdout

    def test_load_extensions_does_not_log_results(
        self, config_root: Path, register_module, make_extension,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """`load_extensions()` 自体は読み込みの結果をログに出さない。

        ログの設定より前に呼ばれ、ここで出したログは捨てられるため。
        """
        register_module("pack_a", extension=make_extension("a"))
        _write_ext(config_root, "a", "module: pack_a\n")
        _write_ext(config_root, "off", "enabled: false\n")

        with caplog.at_level(logging.INFO, logger=ext_module.__name__):
            ext_module.load_extensions()

        messages = [r.getMessage() for r in caplog.records]
        assert not any(m.startswith("Extensions loaded") for m in messages)
        assert not any(m.startswith("Extensions disabled") for m in messages)

    def test_log_loaded_extensions_logs_loaded_and_disabled(
        self, config_root: Path, register_module, make_extension,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """`log_loaded_extensions()` が読み込んだ拡張と止めた拡張を INFO ログに出す。"""
        register_module("pack_a", extension=make_extension("a"))
        _write_ext(config_root, "a", "module: pack_a\n")
        _write_ext(config_root, "off", "enabled: false\n")
        _write_ext(config_root, "also-off", "enabled: false\n")
        ext_module.load_extensions()

        with caplog.at_level(logging.INFO, logger=ext_module.__name__):
            ext_module.log_loaded_extensions()

        records = [
            r for r in caplog.records
            if r.getMessage().startswith(("Extensions loaded", "Extensions disabled"))
        ]
        assert [r.getMessage() for r in records] == [
            "Extensions loaded: a, notes, memory",
            "Extensions disabled: also-off, off",
        ]
        assert all(r.levelno == logging.INFO for r in records)

    def test_log_loaded_extensions_omits_disabled_line_without_disabled(
        self, config_root: Path, register_module, make_extension,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """止めた拡張が無ければ `Extensions disabled` の行は出さない。"""
        register_module("pack_a", extension=make_extension("a"))
        _write_ext(config_root, "a", "module: pack_a\n")
        ext_module.load_extensions()

        with caplog.at_level(logging.INFO, logger=ext_module.__name__):
            ext_module.log_loaded_extensions()

        messages = [r.getMessage() for r in caplog.records]
        assert "Extensions loaded: a, notes, memory" in messages
        assert not any(m.startswith("Extensions disabled") for m in messages)

    def test_set_extensions_clears_disabled_names(
        self, config_root: Path, register_module, make_extension,
    ) -> None:
        """拡張を登録し直したら、前の読み込みで止めた拡張の名前を残さない。"""
        _write_ext(config_root, "off", "enabled: false\n")
        ext_module.load_extensions()
        assert ext_module.get_disabled_extension_names() == ["off"]

        ext_module.set_extensions([make_extension("a")])

        assert ext_module.get_disabled_extension_names() == []


class TestRemovedSettings:
    """廃止した設定が残っていたら、移行先を示して起動エラーにする。"""

    @pytest.mark.parametrize(
        "extra",
        [
            {"extension_modules": ["google_oauth"]},
            {"extension_modules": []},
            {"extensions": {"notes": {"max_read_chars": 1}}},
            {"extensions": None},
        ],
    )
    def test_lilla_yaml_keys_raise(
        self, extra: dict, config_root: Path
    ) -> None:
        """`lilla.yaml` の `extension_modules` / `extensions:` は、空でも notes / memory の案内つきで落とす。"""
        import yaml

        path = config_root / "lilla.yaml"
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        data.update(extra)
        path.write_text(yaml.safe_dump(data), encoding="utf-8")

        with pytest.raises(
            ValueError,
            match=r"(?s)no longer supported.*extensions/<extension name>/extension.yaml.*built-in notes and memory extensions are still always loaded",
        ):
            ext_module.load_extensions()

    @pytest.mark.parametrize("value", ["google_oauth", ""])
    def test_os_environ_raises(
        self, value: str, config_root: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """OS 環境変数 `LILLA_EXTENSIONS` が残っていれば、空でも移行を案内して落とす。"""
        monkeypatch.setenv("LILLA_EXTENSIONS", value)

        with pytest.raises(ValueError, match="LILLA_EXTENSIONS.*extension.yaml"):
            ext_module.load_extensions()

    def test_dotenv_raises(self, config_root: Path) -> None:
        """`.env` に残っていても落とす。"""
        (config_root / ".env").write_text("LILLA_EXTENSIONS=\n", encoding="utf-8")

        with pytest.raises(ValueError, match="no longer supported"):
            ext_module.load_extensions()


class TestSortByRequires:
    """`load_extensions()` が `requires` でロード順を並べ替えること。"""

    def test_dependency_is_loaded_first(
        self, config_root: Path, register_module, make_extension
    ) -> None:
        """名前が後ろでも依存先が先にロードされる。"""
        calendar = make_extension("a-calendar")
        calendar.requires = ("google-oauth",)
        register_module("pack_calendar", extension=calendar)
        register_module("pack_oauth", extension=make_extension("google-oauth"))
        _write_ext(config_root, "a-calendar", "module: pack_calendar\n")
        _write_ext(config_root, "google-oauth", "module: pack_oauth\n")

        loaded = ext_module.load_extensions()

        assert _names(loaded) == ["google-oauth", "a-calendar"]

    def test_unrelated_extensions_are_sorted_by_name(self, make_extension) -> None:
        """依存で前後が決まらないものは名前の昇順（渡した順には依らない）。"""
        d = make_extension("d")
        b = make_extension("b")
        b.requires = ("d",)
        c = make_extension("c")
        a = make_extension("a")

        ordered = ext_module._sort_by_requires([d, c, b, a])

        assert [e.name for e in ordered] == ["a", "c", "d", "b"]

    def test_missing_dependency_names_extensions(self, make_extension) -> None:
        """依存先が読み込まれていなければ、置くべきディレクトリを示して落とす。"""
        ext = make_extension("calendar")
        ext.requires = ("google-oauth",)

        with pytest.raises(
            ValueError,
            match="Extension 'calendar' requires extension 'google-oauth'.*extensions/google-oauth/extension.yaml",
        ):
            ext_module._sort_by_requires([ext])

    def test_disabled_dependency_names_extensions(
        self, config_root: Path, register_module, make_extension
    ) -> None:
        """依存先を `enabled: false` で止めていれば、そう示して落とす。"""
        memory = make_extension("memory-x")
        memory.requires = ("notes-x",)
        register_module("pack_memory", extension=memory)
        _write_ext(config_root, "memory-x", "module: pack_memory\n")
        _write_ext(config_root, "notes-x", "enabled: false\n")

        with pytest.raises(ValueError, match="'memory-x' requires extension 'notes-x'.*disabled"):
            ext_module.load_extensions()

    def test_cycle_names_extensions(self, make_extension) -> None:
        """循環していれば、循環をたどった名前つきで落とす。"""
        a = make_extension("a")
        a.requires = ("b",)
        b = make_extension("b")
        b.requires = ("c",)
        c = make_extension("c")
        c.requires = ("a",)
        free = make_extension("free")

        with pytest.raises(ValueError, match="cycle: a -> b -> c -> a"):
            ext_module._sort_by_requires([free, a, b, c])

    def test_self_dependency_is_a_cycle(self, make_extension) -> None:
        """自分自身への依存も循環として落とす。"""
        a = make_extension("a")
        a.requires = ("a",)

        with pytest.raises(ValueError, match="cycle: a -> a"):
            ext_module._sort_by_requires([a])


# ---------------------------------------------------------------------------
# TestOfficialExtensionTemplates
# ---------------------------------------------------------------------------


#: 設定テンプレートを同梱する公式拡張パックの拡張（ディレクトリ名 = `name`）。
_OFFICIAL_EXTENSIONS = (
    "diary", "files", "google-calendar", "google-drive", "google-oauth", "memory", "notes",
)


class TestOfficialExtensionTemplates:
    """公式拡張パックの拡張は、同梱の設定テンプレートをそのまま置けば読み込めること。"""

    def _copy_templates(self, config_root: Path, names: tuple[str, ...]) -> None:
        """各拡張の `config_template_dir()` を `extensions/<name>/` へコピーする。"""
        import shutil

        for name in names:
            module = importlib.import_module(
                f"lilla_core.extensions.{name.replace('-', '_')}"
            )
            template = module.extension.config_template_dir()
            assert template is not None and (template / "extension.yaml").is_file()
            shutil.copytree(template, config_root / "extensions" / name)

    def test_all_templates_load(self, config_root: Path) -> None:
        """7 つのテンプレートで起動でき、memory は notes の後ろにロードされる。"""
        self._copy_templates(config_root, _OFFICIAL_EXTENSIONS)

        names = [e.name for e in ext_module.load_extensions()]

        assert sorted(names) == sorted(_OFFICIAL_EXTENSIONS)
        assert names.index("notes") < names.index("memory")
        assert names.index("google-oauth") < names.index("google-calendar")
        assert ext_module.get_file_storage("notes") is not None
        assert config_module().get_config().extensions.notes.max_content_chars == 1_000_000

    def test_memory_requires_notes(self, config_root: Path) -> None:
        """memory は notes を requires し、notes の後ろにロードされる。"""
        from lilla_core.extensions.memory import extension as memory

        assert memory.requires == ("notes",)
        self._copy_templates(config_root, ("memory",))

        assert [e.name for e in ext_module.load_extensions()] == _BUILTINS

    def test_diary_does_not_require_notes(self, config_root: Path) -> None:
        """diary は notes が無くても読み込める（清書は notes が無ければ書かないだけ）。"""
        self._copy_templates(config_root, ("diary",))

        assert _names(ext_module.load_extensions()) == ["diary"]


# ---------------------------------------------------------------------------
# TestValidation
# ---------------------------------------------------------------------------


class TestValidation:
    def test_missing_name_raises(self) -> None:
        """`name` 未設定は型注釈では防げないのでロード時に落とす。"""
        with pytest.raises(ValueError, match="non-empty 'name'"):
            ext_module.set_extensions([Extension()])

    def test_blank_name_raises(self, make_extension) -> None:
        """空白だけの `name` も落とす。"""
        with pytest.raises(ValueError, match="non-empty 'name'"):
            ext_module.set_extensions([make_extension("   ")])

    def test_duplicate_name_raises(self, make_extension) -> None:
        """`name` の重複は fail-fast。"""
        with pytest.raises(ValueError, match="Duplicate extension name"):
            ext_module.set_extensions([make_extension("same"), make_extension("same")])

    @pytest.mark.parametrize("key", ["llm_tools", "client_type", "now", "discord_client", "params", "call_tool"])
    def test_core_tool_context_key_is_reserved(self, make_extension, key: str) -> None:
        """コアが注入する context キーは拡張から提供できない（静かな上書きを防ぐ）。"""
        ext = make_extension("a", tool_context_providers={key: lambda: 1})

        with pytest.raises(ValueError, match=f"reserved key '{key}'"):
            ext_module.set_extensions([ext])

    def test_duplicate_tool_context_key_raises(self, make_extension) -> None:
        """ツール context プロバイダのキー重複は fail-fast。"""
        first = make_extension("a", tool_context_providers={"client": lambda: 1})
        second = make_extension("b", tool_context_providers={"client": lambda: 2})

        with pytest.raises(ValueError, match="Duplicate tool context provider key"):
            ext_module.set_extensions([first, second])

    def test_client_prompt_providers_are_concatenated_in_load_order(
        self, make_extension
    ) -> None:
        """同じ client_type のプロンプトプロバイダは排他にせず、ロード順に連結する。"""
        p_a, p_b = (lambda: "a"), (lambda: "b")
        first = make_extension("a", client_prompt_providers={"web": [p_a]})
        second = make_extension("b", client_prompt_providers={"web": [p_b]})

        ext_module.set_extensions([first, second])

        assert ext_module.get_client_prompt_providers("web") == [p_a, p_b]

    def test_conversation_start_hooks_are_concatenated_in_load_order(
        self, make_extension
    ) -> None:
        """同じ client_type の会話開始フックは排他にせず、ロード順に連結する。"""
        h_a, h_b = AsyncMock(), AsyncMock()
        first = make_extension("a", conversation_start_hooks={"web": [h_a]})
        second = make_extension("b", conversation_start_hooks={"web": [h_b, h_a]})

        ext_module.set_extensions([first, second])

        assert ext_module.get_conversation_start_hooks("web") == [h_a, h_b, h_a]

    def test_client_prompt_provider_must_be_a_list(self, make_extension) -> None:
        """旧契約（キー -> 関数 1 つ）のまま返した拡張はロード時に落とす。"""
        ext = make_extension("a", client_prompt_providers={"web": lambda: "x"})

        with pytest.raises(ValueError, match="must return a list for client prompt provider"):
            ext_module.set_extensions([ext])

    def test_conversation_start_hook_must_be_a_list(self, make_extension) -> None:
        """旧契約（キー -> 関数 1 つ）のまま返した拡張はロード時に落とす。"""
        ext = make_extension("a", conversation_start_hooks={"web": AsyncMock()})

        with pytest.raises(ValueError, match="must return a list for conversation start hook"):
            ext_module.set_extensions([ext])

    def test_duplicate_result_delivery_raises(self, make_extension) -> None:
        """result delivery の client_type 重複は fail-fast。"""
        first = make_extension("a", result_deliveries={"web": AsyncMock()})
        second = make_extension("b", result_deliveries={"web": AsyncMock()})

        with pytest.raises(ValueError, match="Duplicate result delivery key"):
            ext_module.set_extensions([first, second])

    def test_discord_result_delivery_is_reserved(self, make_extension) -> None:
        """"discord" はコアが配送を持つ予約キーで、拡張は登録できない。"""
        ext = make_extension("a", result_deliveries={"discord": AsyncMock()})

        with pytest.raises(ValueError, match="reserved key"):
            ext_module.set_extensions([ext])

    def test_discord_client_prompt_is_not_reserved(self, make_extension) -> None:
        """"discord" のプロンプトは内蔵デフォルトがあるだけで、上書きは許す。"""
        def provider() -> str:
            """テスト用のプロバイダ。"""
            return "custom"

        ext_module.set_extensions(
            [make_extension("a", client_prompt_providers={"discord": [provider]})]
        )

        assert ext_module.get_client_prompt_providers("discord") == [provider]

    def test_nothing_is_registered_when_validation_fails(self, make_extension) -> None:
        """検証に失敗したら登録内容を一切残さない。"""
        ext_module.set_extensions([make_extension("ok", tool_context_providers={"a": lambda: 1})])

        with pytest.raises(ValueError):
            ext_module.set_extensions([make_extension("dup"), make_extension("dup")])

        assert [e.name for e in ext_module.get_extensions()] == ["ok"]
        assert "a" in ext_module.get_tool_context_providers()


# ---------------------------------------------------------------------------
# TestConfigContributions
# ---------------------------------------------------------------------------


class TestConfigContributions:
    """`config_model()` / `env_fields()` のマージと衝突検査。"""

    def test_section_name_is_derived_from_the_extension_name(
        self, make_extension, use_extensions
    ) -> None:
        """節名は `name` のハイフンをアンダースコアに置き換えたもの。"""
        use_extensions(
            make_extension("google-oauth", config_model=SampleSectionConfig),
            make_extension(
                "b",
                config_model=OtherSectionConfig,
                env_fields={"beta_secret": "BETA_SECRET"},
            ),
        )

        assert ext_module.get_config_models() == {
            "google_oauth": SampleSectionConfig,
            "b": OtherSectionConfig,
        }
        assert ext_module.get_env_fields() == {"beta_secret": "BETA_SECRET"}

    def test_name_without_hyphen_is_used_as_is(self, make_extension, use_extensions) -> None:
        """ハイフンの無い `name` はそのまま節名になる。"""
        use_extensions(make_extension("habits", config_model=SampleSectionConfig))

        assert ext_module.get_config_models() == {"habits": SampleSectionConfig}

    def test_none_adds_no_section(self, make_extension, use_extensions) -> None:
        """`config_model()` が `None` の拡張は節を足さない。"""
        use_extensions(
            make_extension("a", config_model=None),
            make_extension("b"),
        )

        assert ext_module.get_config_models() == {}

    def test_same_model_in_two_extensions_is_allowed(
        self, make_extension, use_extensions
    ) -> None:
        """節名は拡張ごとに別なので、同じモデルを 2 つの拡張が使っても衝突しない。"""
        use_extensions(
            make_extension("a", config_model=SampleSectionConfig),
            make_extension("b", config_model=SampleSectionConfig),
        )

        assert ext_module.get_config_models() == {
            "a": SampleSectionConfig,
            "b": SampleSectionConfig,
        }

    @pytest.mark.parametrize("value", [SampleSectionConfig(), {"a": SampleSectionConfig}, str])
    def test_non_model_value_fails_fast(self, make_extension, value) -> None:
        """モデルクラス以外を返したら拡張名つきで落とす。"""
        with pytest.raises(ValueError, match="Extension 'a' config_model\\(\\) must return"):
            ext_module.set_extensions([make_extension("a", config_model=value)])

    def test_name_starting_with_digit_cannot_declare_a_model(self, make_extension) -> None:
        """節名が識別子にならない `name`（数字始まり）はモデルを申告できない。"""
        with pytest.raises(ValueError, match="'1pack' is not a valid identifier"):
            ext_module.set_extensions([make_extension("1pack", config_model=SampleSectionConfig)])

    def test_name_starting_with_digit_is_fine_without_a_model(
        self, make_extension, use_extensions
    ) -> None:
        """モデルを申告しなければ数字始まりの `name` でも登録できる。"""
        use_extensions(make_extension("1pack"))

        assert ext_module.get_config_models() == {}

    def test_core_section_name_is_not_reserved(self, make_extension, use_extensions) -> None:
        """拡張の節は `extensions:` の下に置かれるため、コア確定と同名でも提供できる。"""
        use_extensions(make_extension("discord", config_model=SampleSectionConfig))

        assert ext_module.get_config_models() == {"discord": SampleSectionConfig}

    def test_duplicate_env_field_between_extensions_raises(self, make_extension) -> None:
        """同じ env フィールド名を 2 つの拡張が提供したら fail-fast する。"""
        with pytest.raises(ValueError, match="Duplicate env field key 'shared_secret'"):
            ext_module.set_extensions([
                make_extension("a", env_fields={"shared_secret": "SHARED_SECRET"}),
                make_extension("b", env_fields={"shared_secret": "OTHER_SECRET"}),
            ])

    def test_core_env_field_name_is_reserved(self, make_extension) -> None:
        """コア確定の `EnvConfig` フィールド名は拡張から提供できない。"""
        with pytest.raises(ValueError, match="reserved key 'discord_token'"):
            ext_module.set_extensions([
                make_extension("a", env_fields={"discord_token": "DISCORD_TOKEN"}),
            ])

    def test_set_extensions_does_not_replace_process_config(
        self, make_extension, use_extensions
    ) -> None:
        """`set_extensions()` は登録と検証だけで、プロセスの設定を差し替えない。"""
        sentinel = config_module().get_config()

        use_extensions(make_extension("a", config_model=SampleSectionConfig))

        assert config_module().get_config() is sentinel


class TestRemovedMethods:
    """契約から外したメソッドを上書きしている拡張はロード時に落とす（api_version 2）。"""

    @pytest.mark.parametrize(
        ("method_name", "value", "replacement"),
        [
            ("config_models", {"alpha": SampleSectionConfig}, "config_model"),
            ("required_config_sections", ["alpha"], "requires"),
        ],
    )
    def test_overriding_a_removed_method_fails_fast(
        self, make_extension, method_name: str, value, replacement: str
    ) -> None:
        """上書きしていれば、メソッド名と代わりの経路を示して落とす。"""
        with pytest.raises(ValueError, match=f"'{method_name}\\(\\)'.*use {replacement}"):
            ext_module.set_extensions([make_extension("old", **{method_name: value})])

    def test_subclass_override_is_detected(self) -> None:
        """クラス定義で上書きした旧メソッドも検出する。"""

        class OldExtension(Extension):
            name = "old"

            def config_models(self):
                return {"alpha": SampleSectionConfig}

        with pytest.raises(ValueError, match="'config_models\\(\\)'"):
            ext_module.set_extensions([OldExtension()])

    def test_base_class_no_longer_has_the_removed_methods(self) -> None:
        """基底クラスから旧メソッドが消えている（節名を自分で書く API が無い）。"""
        assert not hasattr(Extension, "config_models")
        assert not hasattr(Extension, "required_config_sections")


# ---------------------------------------------------------------------------
# TestApiVersion
# ---------------------------------------------------------------------------


class TestApiVersion:
    """`api_version`（拡張が書かれた契約バージョン）の検証。"""

    def test_current_version_is_supported(self) -> None:
        """現在の契約バージョンは受け付ける集合に含まれる。"""
        assert ext_module.EXTENSION_API_VERSION in ext_module.SUPPORTED_EXTENSION_API_VERSIONS

    def test_default_passes(self, make_extension, use_extensions) -> None:
        """宣言しない拡張は現在のバージョン扱いで通る。"""
        use_extensions(make_extension("a"))

        assert [e.name for e in ext_module.get_extensions()] == ["a"]

    def test_explicit_current_version_passes(self, make_extension, use_extensions) -> None:
        """現在のバージョンを明示しても通る。"""
        ext = make_extension("a")
        ext.api_version = ext_module.EXTENSION_API_VERSION

        use_extensions(ext)

        assert [e.name for e in ext_module.get_extensions()] == ["a"]

    def test_unsupported_version_fails_fast(self, make_extension) -> None:
        """受け付けないバージョンは、拡張名と両方のバージョンを含むエラーで落とす。"""
        ext = make_extension("future-pack")
        ext.api_version = ext_module.EXTENSION_API_VERSION + 1

        with pytest.raises(
            ValueError,
            match=f"Extension 'future-pack' declares api_version "
                  f"{ext_module.EXTENSION_API_VERSION + 1}, but this lilla-core supports",
        ):
            ext_module.set_extensions([ext])

    @pytest.mark.parametrize("bad", ["1", 1.0, None, True])
    def test_non_int_version_fails_fast(self, make_extension, bad) -> None:
        """整数以外（文字列・浮動小数・None・bool）は落とす。"""
        ext = make_extension("a")
        ext.api_version = bad

        with pytest.raises(ValueError, match="must define 'api_version' as an int"):
            ext_module.set_extensions([ext])

    def test_nothing_is_registered_when_version_check_fails(self, make_extension) -> None:
        """バージョン検証に失敗しても、先に登録済みの内容は壊さない。"""
        ext_module.set_extensions([make_extension("ok")])
        ext = make_extension("b")
        ext.api_version = 999

        with pytest.raises(ValueError):
            ext_module.set_extensions([ext])

        assert [e.name for e in ext_module.get_extensions()] == ["ok"]


# ---------------------------------------------------------------------------
# TestRequires
# ---------------------------------------------------------------------------


class TestRequires:
    """`requires`（依存する拡張名）の検証。"""

    def test_dependency_listed_before_is_accepted(self, make_extension, use_extensions) -> None:
        """依存先が自分より前に並んでいれば通る。"""
        oauth = make_extension("lilla-google-oauth")
        calendar = make_extension("lilla-google-calendar", requires=("lilla-google-oauth",))
        calendar.requires = ("lilla-google-oauth",)

        use_extensions(oauth, calendar)

        assert [e.name for e in ext_module.get_extensions()] == [
            "lilla-google-oauth", "lilla-google-calendar",
        ]

    def test_missing_dependency_fails_fast(self, make_extension) -> None:
        """依存先がロードされていなければ、要求元と依存先の名前つきで落とす。"""
        calendar = make_extension("lilla-google-calendar")
        calendar.requires = ("lilla-google-oauth",)

        with pytest.raises(
            ValueError,
            match="Extension 'lilla-google-calendar' requires extension 'lilla-google-oauth', "
                  "but it is not loaded",
        ):
            ext_module.set_extensions([calendar])

    def test_dependency_listed_after_fails_fast(self, make_extension) -> None:
        """`set_extensions()` に渡した順で依存先が後ろなら落とす（並べ替えるのは `load_extensions()` だけ）。"""
        oauth = make_extension("lilla-google-oauth")
        calendar = make_extension("lilla-google-calendar")
        calendar.requires = ("lilla-google-oauth",)

        with pytest.raises(ValueError, match="which must be loaded before it"):
            ext_module.set_extensions([calendar, oauth])

    def test_self_dependency_fails_fast(self, make_extension) -> None:
        """自分自身への依存は「前にロードされていない」として落とす。"""
        ext = make_extension("a")
        ext.requires = ("a",)

        with pytest.raises(ValueError, match="which must be loaded before it"):
            ext_module.set_extensions([ext])

    def test_requires_must_be_a_tuple_of_names(self, make_extension) -> None:
        """文字列 1 つをそのまま書いた場合（タプルにし忘れ）は落とす。"""
        ext = make_extension("a")
        ext.requires = "lilla-google-oauth"

        with pytest.raises(ValueError, match="must define 'requires' as a tuple"):
            ext_module.set_extensions([ext])

    def test_list_is_accepted_as_requires(self, make_extension, use_extensions) -> None:
        """リストで書いても通る。"""
        base = make_extension("base")
        ext = make_extension("b")
        ext.requires = ["base"]

        use_extensions(base, ext)

        assert [e.name for e in ext_module.get_extensions()] == ["base", "b"]

    def test_nothing_is_registered_when_requires_fails(self, make_extension) -> None:
        """依存の検証に失敗したら登録内容を一切残さない。"""
        ext_module.set_extensions([make_extension("ok", tool_context_providers={"a": lambda: 1})])
        broken = make_extension("b")
        broken.requires = ("missing",)

        with pytest.raises(ValueError):
            ext_module.set_extensions([broken])

        assert [e.name for e in ext_module.get_extensions()] == ["ok"]
        assert set(ext_module.get_tool_context_providers()) == {"a"}


# ---------------------------------------------------------------------------
# TestRequiredEnvFields / TestRequiredToolContextKeys
# ---------------------------------------------------------------------------


class TestRequiredEnvFields:
    """`required_env_fields()` の存在検査。"""

    def test_field_provided_by_another_extension_is_accepted(
        self, make_extension, use_extensions
    ) -> None:
        """他の拡張が `env_fields()` で提供していれば要求できる。"""
        use_extensions(
            make_extension("consumer", required_env_fields=["google_client_secret"]),
            make_extension("provider", env_fields={"google_client_secret": "GOOGLE_CLIENT_SECRET"}),
        )

        assert ext_module.get_env_fields() == {"google_client_secret": "GOOGLE_CLIENT_SECRET"}

    def test_core_field_is_always_available(self, make_extension, use_extensions) -> None:
        """コア確定の `EnvConfig` フィールドは誰も提供しなくても要求できる。"""
        use_extensions(make_extension("consumer", required_env_fields=["discord_token"]))

        assert ext_module.get_env_fields() == {}

    def test_unprovided_field_fails_fast(self, make_extension) -> None:
        """誰も提供していないフィールドを要求したら、要求元の名前つきで落とす。"""
        with pytest.raises(
            ValueError,
            match="Extension 'consumer' requires env field 'google_client_secret'",
        ):
            ext_module.set_extensions([
                make_extension("consumer", required_env_fields=["google_client_secret"]),
            ])


class TestRequiredToolContextKeys:
    """`required_tool_context_keys()` の存在検査。"""

    def test_key_provided_by_another_extension_is_accepted(
        self, make_extension, use_extensions
    ) -> None:
        """他の拡張が `tool_context_providers()` で提供していれば要求できる。"""
        def provider() -> str:
            """テスト用のプロバイダ。"""
            return "client"

        use_extensions(
            make_extension("consumer", required_tool_context_keys=["google_client"]),
            make_extension("provider", tool_context_providers={"google_client": provider}),
        )

        assert ext_module.get_tool_context_providers() == {"google_client": provider}

    @pytest.mark.parametrize("key", ["client_type", "llm_tools", "call_tool", "client_state"])
    def test_core_runtime_key_is_always_available(
        self, make_extension, use_extensions, key: str
    ) -> None:
        """コアが実行時に注入する共通キーは誰も提供しなくても要求できる。"""
        use_extensions(make_extension("consumer", required_tool_context_keys=[key]))

        assert ext_module.get_tool_context_providers() == {}

    def test_unprovided_key_fails_fast(self, make_extension) -> None:
        """誰も提供していないキーを要求したら、要求元の名前つきで落とす。"""
        with pytest.raises(
            ValueError,
            match="Extension 'consumer' requires tool context key 'google_client'",
        ):
            ext_module.set_extensions([
                make_extension("consumer", required_tool_context_keys=["google_client"]),
            ])


# ---------------------------------------------------------------------------
# TestAggregatedContributions
# ---------------------------------------------------------------------------


class TestAggregatedContributions:
    def test_startup_repos_are_concatenated_in_load_order(self, make_extension) -> None:
        """起動時リポジトリはロード順に連結される。"""
        first, second, third = MagicMock(), MagicMock(), MagicMock()
        ext_module.set_extensions([
            make_extension("a", startup_repos=[first, second]),
            make_extension("b", startup_repos=[third]),
        ])

        assert ext_module.get_startup_repos() == [first, second, third]

    def test_tool_config_roots_carry_extension_names_in_load_order(self, make_extension) -> None:
        """同梱 YAML のディレクトリは拡張名つきでロード順に返す。"""
        ext_module.set_extensions([
            make_extension("a", tool_config_roots=[Path("/one/tools")]),
            make_extension("b", tool_config_roots=[Path("/two/tools"), Path("/three/tools")]),
        ])

        assert ext_module.get_tool_config_roots() == [
            ("a", Path("/one/tools")),
            ("b", Path("/two/tools")),
            ("b", Path("/three/tools")),
        ]

    def test_locale_dirs_carry_extension_names_in_load_order(self, make_extension) -> None:
        """同梱カタログのディレクトリは拡張名つきでロード順に返す。"""
        ext_module.set_extensions([
            make_extension("a", locale_dirs=[Path("/one/locales")]),
            make_extension("b", locale_dirs=[Path("/two/locales"), Path("/three/locales")]),
        ])

        assert ext_module.get_locale_dirs() == [
            ("a", Path("/one/locales")),
            ("b", Path("/two/locales")),
            ("b", Path("/three/locales")),
        ]

    def test_locale_dirs_default_to_empty(self, make_extension) -> None:
        """`locale_dirs()` を実装しない拡張は何も貢献しない。"""
        ext_module.set_extensions([make_extension("a")])

        assert ext_module.get_locale_dirs() == []

    def test_tool_roots_are_concatenated_in_load_order(self, make_extension) -> None:
        """ツール探索ルートはロード順に連結される。"""
        ext_module.set_extensions([
            make_extension("a", tool_roots=[Path("/one")]),
            make_extension("b", tool_roots=[Path("/two")]),
        ])

        assert ext_module.get_tool_roots() == [Path("/one"), Path("/two")]

    def test_command_packages_drop_duplicates(self, make_extension) -> None:
        """同じパッケージを複数の拡張が指定しても 1 度だけ返す。"""
        ext_module.set_extensions([
            make_extension("a", command_packages=["pkg.one", "pkg.two"]),
            make_extension("b", command_packages=["pkg.two", "pkg.three"]),
        ])

        assert ext_module.get_command_packages() == ["pkg.one", "pkg.two", "pkg.three"]

    async def test_result_delivery_receives_text_and_saved_conversation(
        self, make_extension
    ) -> None:
        """登録した配送関数は本文と SavedConversation（`_id`・`time`）の 2 引数で呼べる。"""
        from datetime import datetime, timezone

        from lilla_core.repository.conversation_repository import SavedConversation

        received: list = []

        async def deliver(text: str, saved: SavedConversation) -> None:
            received.append((text, saved))

        ext_module.set_extensions([make_extension("a", result_deliveries={"web": deliver})])
        saved = SavedConversation(
            id="65f0a1b2c3d4e5f6a7b8c9d0",
            time=datetime(2026, 10, 30, 5, 15, tzinfo=timezone.utc),
        )

        await ext_module.get_result_delivery("web")("本文", saved)

        assert received == [("本文", saved)]

    def test_delivery_fn_signature_includes_saved_conversation(self) -> None:
        """`DeliveryFn` は本文と SavedConversation を受け取る形になっている。"""
        import typing

        params, _ret = typing.get_args(ext_module.DeliveryFn)
        assert len(params) == 2
        assert params[0] is str
        assert "SavedConversation" in repr(params[1])

    def test_one_arg_delivery_fails_at_load(self, make_extension) -> None:
        """`(text, saved)` で呼べない 1 引数の配送関数はロード時に落とす。"""

        async def deliver(text: str) -> None:
            pass

        with pytest.raises(ValueError, match=r"'a'.*'web'.*\(text, saved\)"):
            ext_module.set_extensions(
                [make_extension("a", result_deliveries={"web": deliver})]
            )
        assert ext_module.get_result_delivery("web") is None

    def test_three_required_args_delivery_fails_at_load(self, make_extension) -> None:
        """必須の引数が 3 つある配送関数も 2 引数では呼べないので落とす。"""

        async def deliver(text, saved, extra) -> None:
            pass

        with pytest.raises(ValueError, match="two arguments"):
            ext_module.set_extensions(
                [make_extension("a", result_deliveries={"web": deliver})]
            )

    def test_compatible_delivery_signatures_load(self, make_extension) -> None:
        """2 引数・`*args`・2 つ目に既定値のある配送関数は読み込める。"""

        async def two_args(text, saved) -> None:
            pass

        async def var_args(*args) -> None:
            pass

        async def with_default(text, saved=None) -> None:
            pass

        ext_module.set_extensions(
            [
                make_extension(
                    "a",
                    result_deliveries={
                        "two": two_args,
                        "var": var_args,
                        "default": with_default,
                    },
                )
            ]
        )

        assert ext_module.get_result_delivery("two") is two_args
        assert ext_module.get_result_delivery("var") is var_args
        assert ext_module.get_result_delivery("default") is with_default

    def test_delivery_without_signature_is_not_checked(self, make_extension) -> None:
        """シグネチャを取れない呼び出し可能オブジェクトは検査せずに読み込む。"""

        class NoSignature:
            # Signature 以外の `__signature__` は inspect.signature() が TypeError にする
            __signature__ = "not a signature"

            async def __call__(self, text: str) -> None:
                pass

        deliver = NoSignature()
        with pytest.raises((ValueError, TypeError)):
            inspect.signature(deliver)

        ext_module.set_extensions(
            [make_extension("a", result_deliveries={"web": deliver})]
        )

        assert ext_module.get_result_delivery("web") is deliver

    def test_lookups_return_empty_when_unregistered(self) -> None:
        """未登録の client_type は、排他の参照では None、加算式の参照では空リスト。"""
        assert ext_module.get_result_delivery("web") is None
        assert ext_module.get_client_prompt_providers("web") == []
        assert ext_module.get_conversation_start_hooks("web") == []

    def test_hook_lists_are_copies(self, make_extension) -> None:
        """加算式の参照の戻り値を書き換えても登録内容には影響しない。"""
        hook = AsyncMock()
        ext_module.set_extensions(
            [make_extension("a", conversation_start_hooks={"web": [hook]})]
        )

        ext_module.get_conversation_start_hooks("web").clear()

        assert ext_module.get_conversation_start_hooks("web") == [hook]

    def test_conversation_context_is_immutable(self) -> None:
        """`ConversationContext` は frozen で、フックが中身を差し替えられない。"""
        ctx = ext_module.ConversationContext(client_type="web")

        assert ctx.client_state is None
        with pytest.raises(Exception):
            ctx.client_state = {"x"}  # type: ignore[misc]

    def test_tool_context_providers_returns_a_copy(self, make_extension) -> None:
        """戻り値を書き換えても登録内容には影響しない。"""
        ext_module.set_extensions([make_extension("a", tool_context_providers={"x": lambda: 1})])

        providers = ext_module.get_tool_context_providers()
        providers["y"] = lambda: 2

        assert "y" not in ext_module.get_tool_context_providers()


# ---------------------------------------------------------------------------
# TestRunSetupHooks
# ---------------------------------------------------------------------------


class TestDefaultPrompts:
    """`default_prompt()` の検証と集約。"""

    def test_prompts_are_listed_in_load_order(self, make_extension) -> None:
        """デフォルトプロンプトを持つ拡張だけが、ロード順に並ぶ。"""
        ext_module.set_extensions([
            make_extension("b", default_prompt={"ja": "B", "en": "B-en"}),
            make_extension("none"),
            make_extension("a", default_prompt={"ja": "A"}),
        ])

        assert ext_module.get_default_prompts() == [
            ("b", {"ja": "B", "en": "B-en"}),
            ("a", {"ja": "A"}),
        ]

    def test_returned_list_is_a_copy(self, make_extension) -> None:
        """戻り値を書き換えても登録内容は変わらない。"""
        ext_module.set_extensions([make_extension("a", default_prompt={"ja": "A"})])

        ext_module.get_default_prompts()[0][1]["ja"] = "changed"

        assert ext_module.get_default_prompts() == [("a", {"ja": "A"})]

    @pytest.mark.parametrize(
        "prompts",
        [
            "ja only string",
            ["ja"],
            {},
            {"ja": 1},
            {"ja": "ok", "en": None},
            {"ja": "ok", 1: "number key"},
        ],
    )
    def test_invalid_shape_fails_fast(self, make_extension, prompts) -> None:
        """dict でない・空・文字列以外を含む形はロード時に落とす。"""
        with pytest.raises(ValueError, match="default_prompt"):
            ext_module.set_extensions([make_extension("bad", default_prompt=prompts)])

    def test_language_other_than_ja_is_not_required(self, make_extension) -> None:
        """`ja` を持たない（英語だけの）拡張もロードできる。"""
        ext_module.set_extensions([make_extension("en-only", default_prompt={"en": "x"})])

        assert ext_module.get_default_prompts() == [("en-only", {"en": "x"})]

    def test_invalid_shape_leaves_registry_untouched(self, make_extension) -> None:
        """検証に失敗したら、以前の登録内容がそのまま残る。"""
        ext_module.set_extensions([make_extension("a", default_prompt={"ja": "A"})])

        with pytest.raises(ValueError):
            ext_module.set_extensions([make_extension("bad", default_prompt={})])

        assert ext_module.get_default_prompts() == [("a", {"ja": "A"})]


class TestRunSetupHooks:
    async def test_awaits_each_setup_in_load_order(self, make_extension) -> None:
        """`setup()` はロード順に await される。"""
        order = []
        first = AsyncMock(side_effect=lambda *_a: order.append("a"))
        second = AsyncMock(side_effect=lambda *_a: order.append("b"))
        ext_module.set_extensions([
            make_extension("a", setup=first),
            make_extension("b", setup=second),
        ])

        tools, llm_tools, bot = {}, {}, MagicMock()
        await ext_module.run_setup_hooks(tools, llm_tools, bot)

        assert order == ["a", "b"]
        first.assert_awaited_once()
        (ctx,), _ = first.await_args
        assert isinstance(ctx, ext_module.SetupContext)
        assert ctx.tools is tools
        assert ctx.llm_tools is llm_tools
        assert ctx.bot is bot

    async def test_context_carries_process_config(self, make_extension) -> None:
        """`SetupContext.config` は呼び出し時点の `get_config()` と同じインスタンス。"""
        from lilla_core.core.config import get_config

        setup = AsyncMock()
        ext_module.set_extensions([make_extension("a", setup=setup)])

        await ext_module.run_setup_hooks({}, {}, MagicMock())

        (ctx,), _ = setup.await_args
        assert ctx.config is get_config()

    async def test_same_context_is_shared_by_all_extensions(self, make_extension) -> None:
        """全拡張へ同じ `SetupContext` インスタンスを渡す。"""
        first, second = AsyncMock(), AsyncMock()
        ext_module.set_extensions([
            make_extension("a", setup=first),
            make_extension("b", setup=second),
        ])

        await ext_module.run_setup_hooks({}, {}, MagicMock())

        assert first.await_args.args[0] is second.await_args.args[0]

    async def test_context_is_immutable(self) -> None:
        """`SetupContext` は frozen で、拡張が中身を差し替えられない。"""
        ctx = ext_module.SetupContext(tools={}, llm_tools={}, bot=MagicMock(), config=MagicMock())

        with pytest.raises(Exception):
            ctx.tools = {"x": 1}  # type: ignore[misc]

    async def test_exception_propagates(self, make_extension) -> None:
        """`setup()` の例外は握りつぶさず起動を止める。"""
        ext_module.set_extensions([
            make_extension("a", setup=AsyncMock(side_effect=RuntimeError("boom")))
        ])

        with pytest.raises(RuntimeError, match="boom"):
            await ext_module.run_setup_hooks({}, {}, MagicMock())


# ---------------------------------------------------------------------------
# TestDispatchOnMessage
# ---------------------------------------------------------------------------


class TestDispatchOnMessage:
    @pytest.fixture
    def mock_notify_error(self, monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
        """エラー通知をモックに差し替える（遅延 import 先を直接差し替える）。"""
        from lilla_core.core import error_notify

        mock = AsyncMock()
        monkeypatch.setattr(error_notify, "notify_error", mock)
        return mock

    async def test_returns_false_without_extensions(self) -> None:
        """拡張が 0 個なら常に False で、通常フローへ進む。"""
        assert await ext_module.dispatch_on_message(MagicMock()) is False

    async def test_chains_until_one_returns_true(self, make_extension) -> None:
        """先の拡張が True を返したら後続は呼ばれない。"""
        first = AsyncMock(return_value=True)
        second = AsyncMock(return_value=False)
        ext_module.set_extensions([
            make_extension("a", on_message=first),
            make_extension("b", on_message=second),
        ])

        assert await ext_module.dispatch_on_message(MagicMock()) is True
        first.assert_awaited_once()
        second.assert_not_awaited()

    async def test_falls_through_when_all_return_false(self, make_extension) -> None:
        """全員が False なら False（通常フローへ進む）。"""
        first = AsyncMock(return_value=False)
        second = AsyncMock(return_value=False)
        ext_module.set_extensions([
            make_extension("a", on_message=first),
            make_extension("b", on_message=second),
        ])

        assert await ext_module.dispatch_on_message(MagicMock()) is False
        first.assert_awaited_once()
        second.assert_awaited_once()

    async def test_exception_stops_chain_and_normal_flow(
        self, make_extension, mock_notify_error: AsyncMock
    ) -> None:
        """例外時は後続も通常フローも進まない（True を返す）。"""
        failing = AsyncMock(side_effect=RuntimeError("boom"))
        later = AsyncMock(return_value=False)
        ext_module.set_extensions([
            make_extension("a", on_message=failing),
            make_extension("b", on_message=later),
        ])

        assert await ext_module.dispatch_on_message(MagicMock()) is True
        later.assert_not_awaited()

    async def test_exception_notifies_error(
        self, make_extension, mock_notify_error: AsyncMock, caplog: pytest.LogCaptureFixture
    ) -> None:
        """例外は ERROR ログとエラー通知チャンネルの両方へ出す。"""
        error = RuntimeError("boom")
        ext_module.set_extensions([
            make_extension("broken-pack", on_message=AsyncMock(side_effect=error))
        ])
        bot = MagicMock()

        with caplog.at_level("ERROR"):
            await ext_module.dispatch_on_message(MagicMock(), bot)

        assert "broken-pack" in caplog.text
        mock_notify_error.assert_awaited_once()
        assert mock_notify_error.await_args[0][0] is bot
        assert "broken-pack" in mock_notify_error.await_args[0][1]
        assert mock_notify_error.await_args[0][2] is error


# ---------------------------------------------------------------------------
# TestExtensionNameRules
# ---------------------------------------------------------------------------


class TestExtensionNameRules:
    """`name` は経路へそのまま埋まるため、形と予約語を検査する。"""

    @pytest.mark.parametrize(
        "name",
        ["Google-OAuth", "google_oauth", "google oauth", "../evil", "a/b", "-lead", "café"],
    )
    def test_invalid_name_shapes_are_rejected(self, make_extension, name: str) -> None:
        """URL を壊しうる文字を含む `name` はロード時に落とす。"""
        with pytest.raises(ValueError, match="must match"):
            ext_module.set_extensions([make_extension(name)])

    @pytest.mark.parametrize("name", sorted(ext_module.RESERVED_EXTENSION_NAMES))
    def test_reserved_names_are_rejected(self, make_extension, name: str) -> None:
        """組み込みの経路と衝突する `name` はロード時に落とす。"""
        with pytest.raises(ValueError, match="is reserved by the core"):
            ext_module.set_extensions([make_extension(name)])

    @pytest.mark.parametrize("name", ["google-oauth", "a", "0", "lilla-agent2"])
    def test_valid_names_are_accepted(self, make_extension, name: str) -> None:
        """英小文字・数字・ハイフンからなる名前は通る。"""
        ext_module.set_extensions([make_extension(name)])

        assert [e.name for e in ext_module.get_extensions()] == [name]

    def test_path_traversal_in_name_cannot_slip_through_route_checks(
        self, make_extension
    ) -> None:
        """`name` に `/` が入るとパス検査を素通りしうるので、名前の段で落とす。"""
        route = ext_module.DashboardRoute("GET", "/api/x/../../evil", AsyncMock())
        with pytest.raises(ValueError, match="must match"):
            ext_module.set_extensions([
                make_extension("x/../../evil", dashboard_routes=[route])
            ])


class TestDisplayName:
    """`display_name()` の検査と、表示名・種類の判定。"""

    def test_defaults_to_name(self, make_extension) -> None:
        """`display_name()` を持たない拡張の表示名は `name`。"""
        ext = make_extension("habits")
        ext_module.set_extensions([ext])

        assert ext.display_name() is None
        assert ext_module.extension_display_name(ext) == "habits"

    def test_uses_declared_display_name(self, make_extension) -> None:
        """宣言した表示名を返す。"""
        ext = make_extension("habits", display_name="習慣")
        ext_module.set_extensions([ext])

        assert ext_module.extension_display_name(ext) == "習慣"

    @pytest.mark.parametrize("value", ["", "   ", 1, ["習慣"]])
    def test_invalid_display_name_is_rejected(self, make_extension, value) -> None:
        """空文字・空白だけ・文字列以外はロード時に落とす。"""
        with pytest.raises(ValueError, match="display_name"):
            ext_module.set_extensions([make_extension("habits", display_name=value)])

    def test_official_follows_the_module(self) -> None:
        """モジュールが `lilla_core.extensions.` の下にあれば公式（notes / memory も同じ扱い）。"""

        def _ext(module: str):
            return type("Ext", (Extension,), {"__module__": module, "name": "x"})()

        assert ext_module.is_official_extension(_ext("lilla_core.extensions.notes")) is True
        assert ext_module.is_official_extension(_ext("lilla_core.extensions.diary")) is True
        assert ext_module.is_official_extension(_ext("habits")) is False


# ---------------------------------------------------------------------------
# TestDashboardPage
# ---------------------------------------------------------------------------


class TestDashboardPage:
    """`DashboardPage` の値の検査（`Literal` は実行時に効かないため明示的に見る）。"""

    def test_accepts_known_groups(self) -> None:
        """`main` / `admin` はそのまま通る。"""
        assert ext_module.DashboardPage("Habits", "main").group == "main"
        assert ext_module.DashboardPage("Habits", "admin").group == "admin"

    def test_unknown_group_raises(self) -> None:
        """未知の `group` はインスタンス生成の時点で落とす。"""
        with pytest.raises(ValueError, match="group must be one of"):
            ext_module.DashboardPage("Habits", "sidebar")

    @pytest.mark.parametrize("label", ["", "   ", None])
    def test_blank_label_raises(self, label) -> None:
        """空の `label` はナビに出しようがないので落とす。"""
        with pytest.raises(ValueError, match="label must be a non-empty string"):
            ext_module.DashboardPage(label, "main")


# ---------------------------------------------------------------------------
# TestDashboardRoute
# ---------------------------------------------------------------------------


class TestDashboardRoute:
    """`DashboardRoute` の値の検査と正規化。"""

    def test_method_is_normalized_to_upper(self) -> None:
        """メソッドは大文字へ揃える（ホスト側での分岐を単純にするため）。"""
        assert ext_module.DashboardRoute("get", "/api/x", AsyncMock()).method == "GET"

    def test_relative_path_raises(self) -> None:
        """`/` 始まりでないパスは落とす。"""
        with pytest.raises(ValueError, match="must start with"):
            ext_module.DashboardRoute("GET", "api/x", AsyncMock())

    def test_blank_method_raises(self) -> None:
        """空のメソッドは落とす。"""
        with pytest.raises(ValueError, match="method must be a non-empty string"):
            ext_module.DashboardRoute("  ", "/api/x", AsyncMock())

    def test_non_callable_handler_raises(self) -> None:
        """ハンドラーが callable でなければ落とす。"""
        with pytest.raises(ValueError, match="handler must be callable"):
            ext_module.DashboardRoute("GET", "/api/x", "not-a-handler")


# ---------------------------------------------------------------------------
# TestDashboardContributions
# ---------------------------------------------------------------------------


class TestDashboardContributions:
    """ダッシュボード申告の集約と、`name` からの経路の導出。"""

    def test_defaults_contribute_nothing(self, make_extension) -> None:
        """申告しない拡張はダッシュボードに何も足さない。"""
        ext = Extension()
        assert ext.dashboard_page() is None
        assert ext.dashboard_static_dir() is None
        assert ext.dashboard_routes() == []
        assert ext.dashboard_public_routes() == []

        ext_module.set_extensions([make_extension("plain")])

        assert ext_module.get_dashboard_pages() == []
        assert ext_module.get_dashboard_static_mounts() == []
        assert ext_module.get_dashboard_routes() == []
        assert ext_module.get_dashboard_public_routes() == []

    def test_paths_are_derived_from_name(self, make_extension, tmp_path: Path) -> None:
        """Issue の対応表どおりに経路が決まる（常用グループ）。"""
        ext_module.set_extensions([
            make_extension(
                "google-oauth",
                dashboard_page=ext_module.DashboardPage("Google", "main"),
                dashboard_static_dir=tmp_path,
            )
        ])

        (entry,) = ext_module.get_dashboard_pages()
        assert entry.name == "google-oauth"
        assert entry.label == "Google"
        assert entry.group == "main"
        assert entry.hash == "#/google-oauth"
        assert entry.api_prefix == "/api/google-oauth"
        assert entry.callback_prefix == "/oauth/google-oauth"
        assert entry.static_url == "/static/ext/google-oauth/"
        assert entry.module_url == "/static/ext/google-oauth/page.js"

    def test_admin_group_uses_admin_hash(self, make_extension, tmp_path: Path) -> None:
        """管理グループのページは `#/admin/{name}` に載る。"""
        ext_module.set_extensions([
            make_extension(
                "google-oauth",
                dashboard_page=ext_module.DashboardPage("Google", "admin"),
                dashboard_static_dir=tmp_path,
            )
        ])

        assert ext_module.get_dashboard_pages()[0].hash == "#/admin/google-oauth"

    def test_pages_keep_load_order(self, make_extension, tmp_path: Path) -> None:
        """ページの並びはロード順。"""
        ext_module.set_extensions([
            make_extension(
                "first-pack",
                dashboard_page=ext_module.DashboardPage("First", "main"),
                dashboard_static_dir=tmp_path,
            ),
            make_extension("middle-pack"),
            make_extension(
                "last-pack",
                dashboard_page=ext_module.DashboardPage("Last", "admin"),
                dashboard_static_dir=tmp_path,
            ),
        ])

        assert [p.name for p in ext_module.get_dashboard_pages()] == [
            "first-pack",
            "last-pack",
        ]

    def test_static_mount_url_is_derived(self, make_extension, tmp_path: Path) -> None:
        """静的ディレクトリは `/static/ext/{name}/` へ載る形で返る。"""
        ext_module.set_extensions([
            make_extension("habits", dashboard_static_dir=tmp_path)
        ])

        (mount,) = ext_module.get_dashboard_static_mounts()
        assert mount.name == "habits"
        assert mount.url_prefix == "/static/ext/habits/"
        assert mount.directory == tmp_path

    def test_missing_static_dir_logs_warning(
        self, make_extension, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        """存在しないディレクトリは WARNING のみで、登録自体は通す。"""
        missing = tmp_path / "nope"
        with caplog.at_level("WARNING"):
            ext_module.set_extensions([
                make_extension("habits", dashboard_static_dir=missing)
            ])

        assert "does not exist" in caplog.text
        assert ext_module.get_dashboard_static_mounts()[0].directory == missing

    def test_page_without_static_dir_raises(self, make_extension) -> None:
        """ページを出すのに静的ディレクトリが無いと `page.js` が 404 になるので落とす。"""
        with pytest.raises(ValueError, match="no dashboard_static_dir"):
            ext_module.set_extensions([
                make_extension(
                    "habits", dashboard_page=ext_module.DashboardPage("Habits", "main")
                )
            ])

    def test_static_dir_without_page_is_allowed(
        self, make_extension, tmp_path: Path
    ) -> None:
        """タブを出さずに静的ファイルだけ載せる拡張も許す。"""
        ext_module.set_extensions([
            make_extension("habits", dashboard_static_dir=tmp_path)
        ])

        assert ext_module.get_dashboard_pages() == []
        assert len(ext_module.get_dashboard_static_mounts()) == 1

    def test_wrong_page_type_raises(self, make_extension) -> None:
        """`DashboardPage` でも `None` でもない戻り値は落とす。"""
        with pytest.raises(ValueError, match="must return a DashboardPage or None"):
            ext_module.set_extensions([
                make_extension("habits", dashboard_page={"label": "Habits"})
            ])

    def test_routes_are_concatenated_in_load_order(self, make_extension) -> None:
        """セッションルートはロード順に連結される。"""
        first = ext_module.DashboardRoute("GET", "/api/pack-a", AsyncMock())
        second = ext_module.DashboardRoute("POST", "/api/pack-a/items", AsyncMock())
        third = ext_module.DashboardRoute("GET", "/api/pack-b/list", AsyncMock())
        ext_module.set_extensions([
            make_extension("pack-a", dashboard_routes=[first, second]),
            make_extension("pack-b", dashboard_routes=[third]),
        ])

        assert ext_module.get_dashboard_routes() == [first, second, third]

    def test_public_routes_are_concatenated_in_load_order(self, make_extension) -> None:
        """公開ルートもロード順に連結される。"""
        first = ext_module.DashboardRoute("GET", "/oauth/pack-a/callback", AsyncMock())
        second = ext_module.DashboardRoute("GET", "/oauth/pack-b", AsyncMock())
        ext_module.set_extensions([
            make_extension("pack-a", dashboard_public_routes=[first]),
            make_extension("pack-b", dashboard_public_routes=[second]),
        ])

        assert ext_module.get_dashboard_public_routes() == [first, second]

    @pytest.mark.parametrize(
        "path",
        ["/api/other/items", "/api/packs", "/api", "/oauth/pack/callback", "/static/x"],
    )
    def test_route_outside_api_prefix_raises(self, make_extension, path: str) -> None:
        """`/api/{name}` の外を指すセッションルートは落とす。"""
        route = ext_module.DashboardRoute("GET", path, AsyncMock())
        with pytest.raises(ValueError, match="outside its allowed prefix"):
            ext_module.set_extensions([
                make_extension("pack", dashboard_routes=[route])
            ])

    @pytest.mark.parametrize(
        "path", ["/oauth/other/callback", "/oauth/packs", "/oauth", "/api/pack"]
    )
    def test_public_route_outside_oauth_prefix_raises(
        self, make_extension, path: str
    ) -> None:
        """`/oauth/{name}` の外を指す公開ルートは落とす。"""
        route = ext_module.DashboardRoute("GET", path, AsyncMock())
        with pytest.raises(ValueError, match="outside its allowed prefix"):
            ext_module.set_extensions([
                make_extension("pack", dashboard_public_routes=[route])
            ])

    def test_prefix_itself_is_allowed(self, make_extension) -> None:
        """接頭辞そのもの（`/api/{name}` / `/oauth/{name}`）は許す。"""
        api = ext_module.DashboardRoute("GET", "/api/pack", AsyncMock())
        public = ext_module.DashboardRoute("GET", "/oauth/pack", AsyncMock())
        ext_module.set_extensions([
            make_extension("pack", dashboard_routes=[api], dashboard_public_routes=[public])
        ])

        assert ext_module.get_dashboard_routes() == [api]
        assert ext_module.get_dashboard_public_routes() == [public]

    def test_non_route_element_raises(self, make_extension) -> None:
        """aiohttp のルートなど別の型を混ぜたら落とす。"""
        with pytest.raises(ValueError, match="must return DashboardRoute instances"):
            ext_module.set_extensions([
                make_extension("pack", dashboard_routes=[("GET", "/api/pack")])
            ])

    def test_non_list_routes_raise(self, make_extension) -> None:
        """リスト以外を返したら落とす。"""
        with pytest.raises(ValueError, match="must return a list"):
            ext_module.set_extensions([
                make_extension(
                    "pack",
                    dashboard_routes=ext_module.DashboardRoute(
                        "GET", "/api/pack", AsyncMock()
                    ),
                )
            ])

    def test_invalid_declaration_leaves_registration_untouched(
        self, make_extension, tmp_path: Path
    ) -> None:
        """検証はグローバルを書き換える前に行うので、失敗しても前の登録が残る。"""
        ext_module.set_extensions([
            make_extension(
                "good-pack",
                dashboard_page=ext_module.DashboardPage("Good", "main"),
                dashboard_static_dir=tmp_path,
            )
        ])

        bad = ext_module.DashboardRoute("GET", "/api/elsewhere", AsyncMock())
        with pytest.raises(ValueError):
            ext_module.set_extensions([make_extension("bad-pack", dashboard_routes=[bad])])

        assert [p.name for p in ext_module.get_dashboard_pages()] == ["good-pack"]

    def test_getters_return_copies(self, make_extension, tmp_path: Path) -> None:
        """戻り値を書き換えても登録内容には影響しない。"""
        ext_module.set_extensions([
            make_extension(
                "pack",
                dashboard_page=ext_module.DashboardPage("Pack", "main"),
                dashboard_static_dir=tmp_path,
            )
        ])

        ext_module.get_dashboard_pages().clear()
        ext_module.get_dashboard_static_mounts().clear()

        assert len(ext_module.get_dashboard_pages()) == 1
        assert len(ext_module.get_dashboard_static_mounts()) == 1

    def test_api_version_is_current(self) -> None:
        """ダッシュボードの申告はメソッドの追加だけで版を上げていない。

        版は #110（`config_models()` の廃止）で 2 へ上がった。
        """
        assert ext_module.EXTENSION_API_VERSION == 2


# ---------------------------------------------------------------------------
# TestHttpRoute
# ---------------------------------------------------------------------------


class TestHttpRoute:
    """`HttpRoute` の値の検査と正規化。"""

    def test_defaults_to_bearer_and_normalizes_method(self) -> None:
        """認証の既定は Bearer で、メソッドは大文字へ揃える。"""
        route = ext_module.HttpRoute("get", "/media/current", AsyncMock())
        assert route.method == "GET"
        assert route.auth == "bearer"

    @pytest.mark.parametrize("auth", ["bearer", "public", "deferred"])
    def test_accepts_known_auth_modes(self, auth: str) -> None:
        """`HTTP_ROUTE_AUTH_MODES` の値はそのまま受け付ける。"""
        assert ext_module.HttpRoute("GET", "/x", AsyncMock(), auth=auth).auth == auth

    def test_unknown_auth_raises(self) -> None:
        """未知の認証方式は落とす（綴り違いで黙って Bearer にも公開にもならないように）。"""
        with pytest.raises(ValueError, match="auth must be one of"):
            ext_module.HttpRoute("GET", "/x", AsyncMock(), auth="none")

    def test_relative_path_raises(self) -> None:
        """`/` 始まりでないパスは落とす。"""
        with pytest.raises(ValueError, match="must start with"):
            ext_module.HttpRoute("GET", "media", AsyncMock())

    def test_blank_method_raises(self) -> None:
        """空のメソッドは落とす。"""
        with pytest.raises(ValueError, match="method must be a non-empty string"):
            ext_module.HttpRoute(" ", "/x", AsyncMock())

    def test_non_callable_handler_raises(self) -> None:
        """ハンドラーが callable でなければ落とす。"""
        with pytest.raises(ValueError, match="handler must be callable"):
            ext_module.HttpRoute("GET", "/x", "not-a-handler")


# ---------------------------------------------------------------------------
# TestHttpRouteContributions
# ---------------------------------------------------------------------------


class TestHttpRouteContributions:
    """共有 HTTP サーバー向けルート申告の集約と衝突検査。"""

    def test_collects_routes_in_load_order(self, make_extension) -> None:
        """パスの接頭辞に制約は無く、ロード順・申告順に集まる。"""
        media = ext_module.HttpRoute("GET", "/media/current", AsyncMock(), auth="public")
        ws = ext_module.HttpRoute("GET", "/ws", AsyncMock(), auth="deferred")
        conv = ext_module.HttpRoute("GET", "/api/conversations", AsyncMock())
        ext_module.set_extensions([
            make_extension("first", http_routes=[media, ws]),
            make_extension("second", http_routes=[conv]),
        ])

        assert ext_module.get_http_routes() == [media, ws, conv]

    def test_same_path_with_different_methods_is_allowed(self, make_extension) -> None:
        """同じパスでもメソッドが違えば衝突しない。"""
        ext_module.set_extensions([
            make_extension("a", http_routes=[ext_module.HttpRoute("GET", "/items", AsyncMock())]),
            make_extension("b", http_routes=[ext_module.HttpRoute("POST", "/items", AsyncMock())]),
        ])

        assert len(ext_module.get_http_routes()) == 2

    def test_conflict_between_extensions_raises(self, make_extension) -> None:
        """拡張どうしで同じメソッド・パスを申告したらロード時に落ちる。"""
        with pytest.raises(ValueError, match="conflicts with GET /items of extension 'a'"):
            ext_module.set_extensions([
                make_extension("a", http_routes=[ext_module.HttpRoute("GET", "/items", AsyncMock())]),
                make_extension("b", http_routes=[ext_module.HttpRoute("GET", "/items", AsyncMock())]),
            ])

    def test_duplicate_within_one_extension_raises(self, make_extension) -> None:
        """1 つの拡張の中で同じルートを 2 回申告しても落ちる。"""
        route = ext_module.HttpRoute("GET", "/items", AsyncMock())
        with pytest.raises(ValueError, match="conflicts with"):
            ext_module.set_extensions([make_extension("a", http_routes=[route, route])])

    @pytest.mark.parametrize(
        ("method", "path"),
        [
            ("GET", "/"),
            ("HEAD", "/"),
            ("GET", "/api/selftest"),
            ("POST", "/api/tools/call"),
            ("*", "/api/runtask"),
        ],
    )
    def test_conflict_with_core_route_raises(self, make_extension, method: str, path: str) -> None:
        """コアのルートと重なる申告は落ちる（HEAD は GET、`*` は全メソッドと重なる）。"""
        route = ext_module.HttpRoute(method, path, AsyncMock())
        with pytest.raises(ValueError, match="of the core"):
            ext_module.set_extensions([make_extension("a", http_routes=[route])])

    def test_non_list_raises(self, make_extension) -> None:
        """リスト以外を返したら落ちる。"""
        route = ext_module.HttpRoute("GET", "/x", AsyncMock())
        with pytest.raises(ValueError, match="must return a list from http_routes"):
            ext_module.set_extensions([make_extension("a", http_routes=lambda: route)])

    def test_non_route_element_raises(self, make_extension) -> None:
        """`HttpRoute` 以外の要素は落ちる（ダッシュボード用の型を取り違えた場合など）。"""
        wrong = ext_module.DashboardRoute("GET", "/api/a", AsyncMock())
        with pytest.raises(ValueError, match="must return HttpRoute instances"):
            ext_module.set_extensions([make_extension("a", http_routes=[wrong])])

    def test_failed_registration_keeps_previous_routes(self, make_extension) -> None:
        """検証に失敗したら前の登録内容を壊さない。"""
        kept = ext_module.HttpRoute("GET", "/kept", AsyncMock())
        ext_module.set_extensions([make_extension("a", http_routes=[kept])])
        clash = ext_module.HttpRoute("GET", "/", AsyncMock())

        with pytest.raises(ValueError):
            ext_module.set_extensions([make_extension("b", http_routes=[clash])])

        assert ext_module.get_http_routes() == [kept]

    def test_core_route_table_matches_server(self) -> None:
        """衝突検査に使うコアのルート表が、サーバーが実際に載せるルートと一致する。"""
        from lilla_core.handlers import http_server

        served = {(route.method, route.path) for route in http_server._CORE_ROUTES}
        assert served == set(ext_module.CORE_HTTP_ROUTES)



# ---------------------------------------------------------------------------
# TestFileStorageContributions
# ---------------------------------------------------------------------------


class _MemoryStorage:
    """テスト用の `FileStorage` を作るためのファクトリ（クラスは都度作る）。"""

    @staticmethod
    def make():
        """何もしない `FileStorage` のインスタンスを返す。"""
        from lilla_core.core.file_storage import FileStorage, FileWriteResult

        class _Storage(FileStorage):
            async def read(self, path):
                return ""

            async def write(self, path, content, mode="overwrite"):
                return FileWriteResult(path=path, created=True)

            async def list(self, path=""):
                return []

            async def exists(self, path):
                return False

        return _Storage()


class TestFileStorageContributions:
    """`Extension.file_storages()` の集約と検証。"""

    def test_default_is_empty(self) -> None:
        """既定では何も申告しない。"""
        assert Extension().file_storages() == {}
        ext_module.set_extensions([])
        assert ext_module.list_file_storages() == {}
        assert ext_module.get_file_storage("notes") is None

    def test_storages_are_registered_in_load_order(self, make_extension) -> None:
        """申告した保存先を名前で引け、一覧はロード順になる。"""
        a = _MemoryStorage.make()
        b = _MemoryStorage.make()
        ext_module.set_extensions([
            make_extension("ext-b", file_storages={"storage-b": b}),
            make_extension("ext-a", file_storages={"storage-a": a}),
        ])

        assert ext_module.get_file_storage("storage-a") is a
        assert list(ext_module.list_file_storages()) == ["storage-b", "storage-a"]

    def test_duplicate_names_are_rejected(self, make_extension) -> None:
        """拡張どうしで名前が重なればロード時に落とす。"""
        with pytest.raises(ValueError, match="file storage"):
            ext_module.set_extensions([
                make_extension("ext-a", file_storages={"same": _MemoryStorage.make()}),
                make_extension("ext-b", file_storages={"same": _MemoryStorage.make()}),
            ])

    @pytest.mark.parametrize("name", ["Notes", "a/b", "", "notes_x"])
    def test_invalid_names_are_rejected(self, make_extension, name: str) -> None:
        """名前は拡張名と同じ形でなければならない。"""
        with pytest.raises(ValueError, match="must match"):
            ext_module.set_extensions([
                make_extension("ext-a", file_storages={name: _MemoryStorage.make()})
            ])

    def test_non_storage_values_are_rejected(self, make_extension) -> None:
        """`FileStorage` 以外の値は落とす。"""
        with pytest.raises(TypeError, match="FileStorage"):
            ext_module.set_extensions([
                make_extension("ext-a", file_storages={"notes": object()})
            ])

    def test_failed_registration_keeps_previous(self, make_extension) -> None:
        """検証に失敗したら前の登録を残す。"""
        storage = _MemoryStorage.make()
        ext_module.set_extensions([make_extension("ext-a", file_storages={"keep": storage})])
        with pytest.raises(TypeError):
            ext_module.set_extensions([make_extension("ext-b", file_storages={"x": 1})])

        assert ext_module.get_file_storage("keep") is storage


class TestNotesDirectoryContributions:
    """`Extension.notes_directories()` の集約と検証。"""

    _USAGE = {"ja": "用途", "en": "usage"}

    def test_default_is_empty(self) -> None:
        """既定では何も宣言しない。"""
        assert Extension().notes_directories() == {}
        ext_module.set_extensions([])
        assert ext_module.get_notes_directories() == {}

    def test_declarations_are_merged_in_load_order(self, make_extension) -> None:
        """宣言した名前と用途をロード順にまとめる（コピーを返す）。"""
        ext_module.set_extensions([
            make_extension("ext-b", notes_directories={"b": dict(self._USAGE)}),
            make_extension("ext-a", notes_directories={"a": {"ja": "あ", "en": "a"}}),
        ])
        dirs = ext_module.get_notes_directories()
        assert list(dirs) == ["b", "a"]
        assert dirs["a"] == {"ja": "あ", "en": "a"}
        dirs["a"]["ja"] = "changed"
        assert ext_module.get_notes_directories()["a"]["ja"] == "あ"

    def test_duplicate_names_name_both_extensions(self, make_extension) -> None:
        """拡張どうしで名前が重なれば、両方の拡張名を出して落とす。"""
        with pytest.raises(ValueError, match="'diary'.*'ext-a' and 'ext-b'"):
            ext_module.set_extensions([
                make_extension("ext-a", notes_directories={"diary": dict(self._USAGE)}),
                make_extension("ext-b", notes_directories={"diary": dict(self._USAGE)}),
            ])

    def test_duplicate_with_notes_user_is_rejected(self, make_extension) -> None:
        """notes 自身の `user` と重なっても落とす。"""
        from lilla_core.extensions import notes

        with pytest.raises(ValueError, match="'user'.*'notes' and 'ext-a'"):
            ext_module.set_extensions([
                notes.extension,
                make_extension("ext-a", notes_directories={"user": dict(self._USAGE)}),
            ])

    @pytest.mark.parametrize("name", ["", ".", "..", "a/b", "a\\b", " a", "a\nb", 1])
    def test_invalid_names_are_rejected(self, make_extension, name) -> None:
        """パスの 1 要素として正しくない名前は落とす。"""
        with pytest.raises(ValueError, match="invalid directory name"):
            ext_module.set_extensions([
                make_extension("ext-a", notes_directories={name: dict(self._USAGE)})
            ])

    @pytest.mark.parametrize(
        "usage",
        [
            "用途", {"ja": "用途"}, {"ja": "用途", "en": ""}, {"ja": "用途", "en": 1},
            {"ja": "用途", "en": "usage", "fr": "x"},
        ],
    )
    def test_invalid_usages_are_rejected(self, make_extension, usage) -> None:
        """用途は `ja` / `en` の空でない文字列の組だけ。"""
        with pytest.raises(ValueError, match="'ja' and 'en'"):
            ext_module.set_extensions([
                make_extension("ext-a", notes_directories={"diary": usage})
            ])

    def test_non_dict_is_rejected(self, make_extension) -> None:
        """戻り値が dict でなければ落とす。"""
        with pytest.raises(ValueError, match="must return a dict"):
            ext_module.set_extensions([make_extension("ext-a", notes_directories=["diary"])])

    def test_visible_while_collecting_default_prompts(self, make_extension) -> None:
        """`default_prompt()` の収集中は、同じ登録の宣言が見える（登録後は確定値、失敗時は前の値）。"""
        seen: list[dict] = []

        class _Prompting(Extension):
            name = "prompting"

            def default_prompt(self):
                seen.append(ext_module.get_notes_directories())
                return {"ja": "x"}

        ext_module.set_extensions([
            make_extension("ext-a", notes_directories={"diary": dict(self._USAGE)}),
            _Prompting(),
        ])
        assert list(seen[-1]) == ["diary"]

        with pytest.raises(TypeError):
            ext_module.set_extensions([
                make_extension("ext-b", notes_directories={"other": dict(self._USAGE)}),
                _Prompting(),
                make_extension("ext-c", file_storages={"x": 1}),
            ])
        assert list(seen[-1]) == ["other"]
        assert list(ext_module.get_notes_directories()) == ["diary"]


# ---------------------------------------------------------------------------
# TestExtensionToolSets
# ---------------------------------------------------------------------------


#: ツールを持つ公式拡張と、テンプレートのセットに並ぶツール（YAML の stem）。
_TEMPLATE_TOOL_SETS = {
    "diary": ["llm_diary_draft_get", "llm_diary_draft_set"],
    "files": ["llm_file_list", "llm_file_read", "llm_file_write", "llm_file_search"],
    "google-calendar": ["llm_google_calendar_get", "llm_google_calendar_create"],
    "google-drive": [
        "llm_google_drive_search_text",
        "llm_google_drive_get_text",
        "llm_google_drive_write_text",
        "llm_google_sheets_get_range",
    ],
}


def _tool_loader():
    """`llm_tool_loader` を返す。

    他のテストが `sys.modules` から設定モジュールを入れ替えることがあるため、呼び出し側で
    `get_config` を `load_extensions()` が `set_config()` した相手へ向け直してから使う。
    """
    import lilla_core.loaders.llm_tool_loader as loader

    return loader


def _llm_tools(*names: str) -> dict[str, dict]:
    """名前だけを持つロード済み LLM ツールの dict を作る。"""
    return {name: {"schema": {}, "config": {}} for name in names}


class TestExtensionToolSets:
    """`extension.yaml` の `tool_sets` を読み、`tools.sets` から `$` で参照できること。"""

    def test_tool_sets_key_is_allowed_and_registered(
        self, config_root: Path, register_module, make_extension
    ) -> None:
        """`tool_sets` は未知キーにならず、拡張名ごとに登録される。"""
        from lilla_core.testing import write_extension_yaml

        register_module("pack_a", extension=make_extension("a"))
        write_extension_yaml(
            config_root, "a", module="pack_a", tool_sets={"cal": ["tool_x", "$other"], "empty": None}
        )

        ext_module.load_extensions()

        assert ext_module.get_extension_tool_sets() == {
            "a": {"cal": ["tool_x", "$other"], "empty": []}
        }

    def test_main_is_not_changed(
        self, config_root: Path, register_module, make_extension
    ) -> None:
        """拡張のセットは `main` へ自動では足されない。"""
        from lilla_core.testing import write_extension_yaml

        register_module("pack_a", extension=make_extension("a"))
        write_extension_yaml(config_root, "a", module="pack_a", tool_sets={"cal": ["tool_x"]})

        ext_module.load_extensions()

        assert config_module().get_config().tools.sets == {"main": []}

    @pytest.mark.parametrize(
        ("tool_sets", "match"),
        [
            ("cal", "'tool_sets' must be a mapping"),
            ({"bad name": ["tool_x"]}, "invalid tool set name 'bad name'"),
            ({"$cal": ["tool_x"]}, "invalid tool set name"),
            ({"main": ["tool_x"]}, "tool set 'main' is reserved"),
            ({"cal": "tool_x"}, "tool set 'cal' must be a list"),
            ({"cal": [1]}, "entries must be non-empty strings"),
            ({"cal": [""]}, "entries must be non-empty strings"),
        ],
    )
    def test_invalid_tool_sets_fail(
        self, config_root: Path, register_module, make_extension, tool_sets, match
    ) -> None:
        """セット名は `tools.sets` と同じ規則で検査し、`main` は定義できない。"""
        from lilla_core.testing import write_extension_yaml

        register_module("pack_a", extension=make_extension("a"))
        write_extension_yaml(config_root, "a", module="pack_a", tool_sets=tool_sets)

        with pytest.raises(ValueError, match=match):
            ext_module.load_extensions()

    def test_collision_with_user_tool_sets_fails(
        self, config_root: Path, register_module, make_extension
    ) -> None:
        """`lilla.yaml` の `tools.sets` と同じ名前は起動時に落とす。"""
        from lilla_core.testing import write_extension_yaml, write_minimal_lilla_yaml

        write_minimal_lilla_yaml(config_root, extra={"tools": {"sets": {"cal": ["tool_y"]}}})
        register_module("pack_a", extension=make_extension("a"))
        write_extension_yaml(config_root, "a", module="pack_a", tool_sets={"cal": ["tool_x"]})

        with pytest.raises(ValueError, match="'cal' of extension 'a' conflicts with tools.sets"):
            ext_module.load_extensions()

    def test_collision_between_extensions_fails(
        self, config_root: Path, register_module, make_extension
    ) -> None:
        """他の拡張のセットと同じ名前は起動時に落とす。"""
        from lilla_core.testing import write_extension_yaml

        register_module("pack_a", extension=make_extension("a"))
        register_module("pack_b", extension=make_extension("b"))
        write_extension_yaml(config_root, "a", module="pack_a", tool_sets={"cal": ["tool_x"]})
        write_extension_yaml(config_root, "b", module="pack_b", tool_sets={"cal": ["tool_y"]})

        with pytest.raises(ValueError, match="'cal' is defined by both extension 'a' and 'b'"):
            ext_module.load_extensions()

    def test_disabled_extension_set_is_unknown(
        self, config_root: Path, register_module, make_extension, monkeypatch
    ) -> None:
        """`enabled: false` の拡張のセットは登録されず、参照すれば未知のセットとして落ちる。"""
        from lilla_core.testing import write_extension_yaml, write_minimal_lilla_yaml

        write_minimal_lilla_yaml(config_root, extra={"tools": {"sets": {"main": ["$cal"]}}})
        write_extension_yaml(
            config_root, "off", module="no_such_module", enabled=False,
            tool_sets={"cal": ["tool_x"]},
        )

        ext_module.load_extensions()

        assert ext_module.get_extension_tool_sets() == {}
        loader = _tool_loader()
        monkeypatch.setattr(loader, "get_config", config_module().get_config)
        with pytest.raises(ValueError, match=r"Invalid tool set 'main': Unknown tool set: \$cal"):
            loader.validate_tool_sets(_llm_tools("tool_x"))

    def test_extension_set_expands_from_main(
        self, config_root: Path, register_module, make_extension, monkeypatch
    ) -> None:
        """`main` から `$セット名` で拡張のセットを参照でき、その位置で展開される。"""
        from lilla_core.testing import write_extension_yaml, write_minimal_lilla_yaml

        write_minimal_lilla_yaml(
            config_root,
            extra={"tools": {"sets": {"main": ["tool_a", "$cal"], "shared": ["tool_s"]}}},
        )
        register_module("pack_a", extension=make_extension("a"))
        register_module("pack_b", extension=make_extension("b"))
        write_extension_yaml(
            config_root, "a", module="pack_a", tool_sets={"cal": ["tool_x", "$shared", "$b-set"]}
        )
        write_extension_yaml(config_root, "b", module="pack_b", tool_sets={"b-set": ["tool_b"]})

        ext_module.load_extensions()

        loader = _tool_loader()
        monkeypatch.setattr(loader, "get_config", config_module().get_config)
        llm_tools = _llm_tools("tool_a", "tool_x", "tool_s", "tool_b")
        loader.validate_tool_sets(llm_tools)
        assert loader.resolve_available_tools(["$main"], llm_tools) == [
            "tool_a", "tool_x", "tool_s", "tool_b",
        ]

    def test_builtin_without_directory_has_no_sets(self, config_root: Path) -> None:
        """ディレクトリを置かないビルトイン拡張はセットを持たない（置いたときだけ読む）。"""
        ext_module.load_extensions()

        assert ext_module.get_extension_tool_sets() == {}

    def test_use_extensions_registers_and_restores_tool_sets(
        self, config_root: Path, make_extension
    ) -> None:
        """`use_extensions()` も `tool_sets` を読んで登録し、抜けたら元へ戻す。"""
        from lilla_core.testing import write_extension_yaml

        write_extension_yaml(config_root, "a", tool_sets={"cal": ["tool_x"]})
        before = ext_module.get_extension_tool_sets()

        with use_extensions_cm(make_extension("a"), config_root=config_root):
            assert ext_module.get_extension_tool_sets() == {"a": {"cal": ["tool_x"]}}

        assert ext_module.get_extension_tool_sets() == before

    def test_set_extensions_clears_tool_sets(self, make_extension) -> None:
        """登録し直すと前の組のセットは残らない。"""
        ext_module.set_extensions([make_extension("a")])
        ext_module.set_extension_tool_sets({"a": {"cal": ["tool_x"]}}, ["main"])

        ext_module.set_extensions([make_extension("a")])

        assert ext_module.get_extension_tool_sets() == {}

    @pytest.mark.parametrize("name", _BUILTINS)
    def test_config_example_defines_builtin_set(self, name: str) -> None:
        """ビルトインのセットは雛形ではなく config.example の tools.sets にあり、同梱の LLM ツールと揃う。"""
        import yaml

        example = Path(__file__).resolve().parents[1] / "config.example" / "lilla.yaml"
        sets = yaml.safe_load(example.read_text(encoding="utf-8"))["tools"]["sets"]
        tool_configs = (
            Path(importlib.import_module(f"lilla_core.extensions.{name}").__file__).parent
            / "tool_configs"
        )
        stems = sorted(p.stem for p in tool_configs.glob("llm_*.yaml"))

        assert sorted(sets[name]) == stems

    @pytest.mark.parametrize("name", _OFFICIAL_EXTENSIONS)
    def test_official_template_defines_set_named_after_extension(self, name: str) -> None:
        """ツールを持つ公式拡張のテンプレートは、拡張名と同じ名前のセットを定義する。"""
        module = importlib.import_module(f"lilla_core.extensions.{name.replace('-', '_')}")
        template = module.extension.config_template_dir()
        entry = ext_module.read_extension_yaml(template)

        sets = ext_module.parse_extension_tool_sets(entry)

        if name in _TEMPLATE_TOOL_SETS:
            assert sets == {name: _TEMPLATE_TOOL_SETS[name]}
        else:
            assert sets == {}
