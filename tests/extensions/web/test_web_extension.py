"""`lilla_core.extensions.web` の `web` 拡張のテスト。"""
from __future__ import annotations

import importlib
import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
import yaml
from pydantic import ValidationError

from lilla_core.core.extension import get_extensions, load_extensions
from lilla_core.extensions import web
from lilla_core.testing import use_extensions, write_extension_yaml, write_minimal_lilla_yaml

_STEMS = {"llm_web_search", "llm_web_fetch", "llm_web_expert"}


@pytest.fixture
def config_root(tmp_path: Path) -> Path:
    """`main` で専門家だけを使う最小構成の設定ディレクトリを返す。"""
    write_minimal_lilla_yaml(tmp_path, extra={"tools": {"sets": {"main": ["llm_web_expert"]}}})
    return tmp_path


@pytest.fixture
def loader(monkeypatch: pytest.MonkeyPatch):
    """いまの設定モジュールに結び付いた `llm_tool_loader` を読み直して返す。

    ほかのテストが `lilla_core.core.config` や `llm_expert` を読み直していると、読み込み済みの
    モジュールが古い `get_config` やモックを掴んだままになるため、関係するものをまとめて読み直す。
    """
    names = (
        "lilla_core.loaders.tool_paths",
        "lilla_core.loaders.llm_tool_loader",
        "lilla_core.services.tool_loop",
        "lilla_core.builtin_tools.llm_expert",
    )
    with patch.dict(sys.modules):
        for name in names:
            package_name, _, attr = name.rpartition(".")
            package = importlib.import_module(package_name)
            # import が書き換える親パッケージの属性を、テスト後に元へ戻す
            monkeypatch.setattr(package, attr, getattr(package, attr, None), raising=False)
            sys.modules.pop(name, None)
        for name in names:
            importlib.import_module(name)
        yield sys.modules["lilla_core.loaders.llm_tool_loader"]


def _write_override(config_root: Path, stem: str, values: dict) -> None:
    """`extensions/web/tools/` に差分の YAML を書く。"""
    directory = config_root / "extensions" / "web" / "tools"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f"{stem}.yaml").write_text(yaml.safe_dump(values), encoding="utf-8")


class TestWebConfig:
    """`extensions.web` のモデルの検証。"""

    def test_defaults(self) -> None:
        """すべて既定値で動く。"""
        config = web.WebConfig()

        assert config.provider == "deepseek"
        assert config.deepseek.api_key_env == "DEEPSEEK_API_KEY"
        assert config.deepseek.base_url == "https://api.deepseek.com"
        assert config.deepseek.timeout == 60

    @pytest.mark.parametrize(
        "values",
        [
            {"provider": "other"},
            {"unknown": 1},
            {"deepseek": {"unknown": 1}},
            {"deepseek": {"api_key_env": "sk-abc-def"}},
            {"deepseek": {"api_key_env": ""}},
            {"deepseek": {"base_url": "ftp://example.com"}},
            {"deepseek": {"timeout": 0}},
        ],
    )
    def test_rejects_invalid_values(self, values) -> None:
        """対応していない provider・未知のキー・不正な値は設定エラーにする。"""
        with pytest.raises(ValidationError):
            web.WebConfig(**values)

    def test_strips_trailing_slash(self) -> None:
        """`base_url` の末尾の `/` は取り除く。"""
        config = web.WebConfig(deepseek={"base_url": "http://localhost:1/"})

        assert config.deepseek.base_url == "http://localhost:1"


class TestWebExtensionLoading:
    """読み込みと、同梱ツールのロード。"""

    def test_loaded_only_with_directory(self, config_root: Path) -> None:
        """`extensions/web/extension.yaml` を置いたときだけ読み込まれる。"""
        with use_extensions(config_root=config_root):
            load_extensions(config_root)
            assert "web" not in {e.name for e in get_extensions()}
            write_extension_yaml(config_root, "web")
            load_extensions(config_root)
            assert "web" in {e.name for e in get_extensions()}

    @pytest.mark.parametrize("config", [{"provider": "other"}, {"typo": 1}])
    def test_invalid_config_fails_on_load(self, config_root: Path, config) -> None:
        """不正な `config` は起動時に落ちる。"""
        with use_extensions(config_root=config_root):
            write_extension_yaml(config_root, "web", config)
            with pytest.raises(ValueError):
                load_extensions(config_root)

    def test_bundled_tools_are_loaded(self, config_root: Path, loader) -> None:
        """空の `extension.yaml` でも 3 つのツールがロードされ、`main` の検証も通る。"""
        write_extension_yaml(config_root, "web")
        with use_extensions(web.extension, config_root=config_root):
            tools = loader.load_llm_tools(config_root=config_root)
            loader.validate_tool_sets(tools)

        assert set(tools) == _STEMS
        assert {t["schema"]["function"]["name"] for t in tools.values()} == _STEMS

    def test_overrides(self, config_root: Path, loader) -> None:
        """差分の YAML で値を変えたり、ツールを止めたりできる。"""
        write_extension_yaml(config_root, "web")
        _write_override(config_root, "llm_web_search", {"enabled": False})
        _write_override(config_root, "llm_web_fetch", {"max_content_chars": 5})
        _write_override(config_root, "llm_web_expert", {"prompt": "file:/x.md", "llm_provider": "p"})
        with use_extensions(web.extension, config_root=config_root):
            tools = loader.load_llm_tools(config_root=config_root)

        assert set(tools) == {"llm_web_fetch", "llm_web_expert"}
        assert tools["llm_web_fetch"]["tool_config"]["max_content_chars"] == 5
        expert = tools["llm_web_expert"]["tool_config"]
        assert (expert["prompt"], expert["llm_provider"]) == ("file:/x.md", "p")
        assert expert["available_tools"] == ["llm_web_search", "llm_web_fetch"]

    def test_template_tool_set(self, config_root: Path, loader) -> None:
        """雛形のセット `web` は検索・取得に展開され、`main` へは足されない。"""
        template = yaml.safe_load(
            (web.extension.config_template_dir() / "extension.yaml").read_text(encoding="utf-8")
        )
        write_extension_yaml(
            config_root, "web", template["config"], tool_sets=template["tool_sets"]
        )
        with use_extensions(web.extension, config_root=config_root) as cfg:
            assert cfg.extensions.web == web.WebConfig()
            tools = loader.load_llm_tools(config_root=config_root)
            loader.validate_tool_sets(tools)
            assert loader.resolve_available_tools(["$web"], tools) == ["llm_web_search", "llm_web_fetch"]
            assert loader.resolve_available_tools(["$main"], tools) == ["llm_web_expert"]


class TestWebExpertEndToEnd:
    """ローダー経由で専門家を呼び、本物の `llm_expert` を通す。"""

    async def test_does_not_inherit_outer_expert_settings(
        self, config_root: Path, loader, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """空の `extension.yaml` でも動き、呼び出し元の専門家の設定は引き継がない。"""
        from lilla_core.builtin_tools import llm_expert
        from lilla_core.services.tool_loop import ToolLoopResult

        loop = AsyncMock(
            return_value=ToolLoopResult(
                content="回答",
                provider=None,
                limit_reached=False,
                stopped_on_needs_auth=False,
                needs_auth_list=[],
                called_tool_names=[],
                iterations=1,
            )
        )
        monkeypatch.setattr(llm_expert, "run_tool_loop", loop)
        write_extension_yaml(config_root, "web")
        with use_extensions(web.extension, config_root=config_root):
            tools = loader.load_llm_tools(config_root=config_root)
            outer = {
                "llm_tools": tools,
                "prompt": "file:/outer.md",
                "llm_provider": "outer",
                "available_tools": ["llm_web_expert", "llm_notes_read"],
            }
            result = await loader.execute_tool_call("llm_web_expert", {"prompt": "調べて"}, tools, outer)

        assert result["success"] is True, result["error"]
        assert "回答" in result["data"]
        kwargs = loop.await_args.kwargs
        assert {t["function"]["name"] for t in kwargs["tools"]} == {"llm_web_search", "llm_web_fetch"}
        assert kwargs["llm_name"] is None
        assert "ウェブ調査の専門家" in kwargs["system_prompt"]
        assert "{{" not in kwargs["system_prompt"]
