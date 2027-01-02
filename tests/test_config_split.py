"""AppConfig のコア確定フィールドが YAML / 環境変数から正しく読み取れることを
固定する特性化テスト。

YAML 由来の項目は lilla.yaml と同じネスト（`cfg.discord.my_user_id`）で、
`.env` / OS 環境変数由来の項目は `cfg.env.*` に入る。

`lilla_core.core.config` は他テスト（test_bot など）が sys.modules へ MagicMock を
注入するため、実クラスを確実に得る目的でファイルから直接ロードする。
"""

import importlib.util
import os
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

_CONFIG_PATH = Path(
    importlib.util.find_spec("lilla_core.core.config").origin
)
_REAL_CONFIG_MODULE_NAME = "_lilla_real_config_for_split_test"


def _load_real_config_module():
    """`lilla_core/core/config.py` を実クラスとして独立ロードする。"""
    spec = importlib.util.spec_from_file_location(_REAL_CONFIG_MODULE_NAME, _CONFIG_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules[_REAL_CONFIG_MODULE_NAME] = module
    spec.loader.exec_module(module)
    return module


_config_module = _load_real_config_module()
AppConfig = _config_module.AppConfig
ProxyConfig = _config_module.ProxyConfig


# `.env` の実値で YAML 期待値や既定値が上書きされるのを防ぐため、テストで
# 検証する `env` セクションの変数は事前に削除する。
_CORE_ENV_NAMES = [
    "DISCORD_TOKEN",
    "MONGODB_URI",
    "HTTP_PROXY_USER",
    "HTTP_PROXY_PASS",
]

_DUMMY_LLM_YAML = """\
tools:
  sets:
    main: []
llm:
  default: dummy
  providers:
    dummy:
      type: ollama
      url: http://localhost:11434
      model: dummy
"""

_YAML_WITH_ALL_SECTIONS = """\
discord:
  my_user_id: "1234"
mongodb:
  db_name: my_db
memory:
  max_history_turns: 50
tools:
  sets:
    main:
      - llm_a
      - $health
    health:
      - llm_b
commands:
  mongodata:
    allowed_collections:
      - asken_daily
llm:
  default: prov-a
  providers:
    prov-a:
      type: ollama
      url: http://ollama
      model: some-model
"""


@pytest.fixture
def isolated_config_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """lilla.yaml も環境変数も汚染されていない config_root を用意する。

    後続のテストで tmp_path に lilla.yaml を書くための土台。テスト対象の
    env 変数は事前にすべて削除しておく（開発環境の `.env` 由来の値が
    混ざるのを防ぐ）。
    """
    monkeypatch.setenv("CONFIG_ROOT", str(tmp_path))
    for env_name in _CORE_ENV_NAMES:
        monkeypatch.delenv(env_name, raising=False)
    return tmp_path


def _write_yaml(config_root: Path, body: str = _YAML_WITH_ALL_SECTIONS) -> None:
    """テスト用の lilla.yaml を config_root へ書き出す。"""
    (config_root / "lilla.yaml").write_text(body, encoding="utf-8")


class TestCoreFieldsCharacterization:
    """コア確定フィールドが YAML / 環境変数から正しく読めることを固定する。"""

    def _build(self, isolated_config_root: Path) -> "AppConfig":
        _write_yaml(isolated_config_root)
        return AppConfig(env={"discord_token": "dummy"}, _env_file=None)

    def test_discord_my_user_id_from_yaml(self, isolated_config_root: Path) -> None:
        cfg = self._build(isolated_config_root)
        assert cfg.discord.my_user_id == "1234"

    def test_mongodb_db_name_from_yaml(self, isolated_config_root: Path) -> None:
        cfg = self._build(isolated_config_root)
        assert cfg.mongodb.db_name == "my_db"

    def test_memory_max_history_turns_from_yaml(self, isolated_config_root: Path) -> None:
        cfg = self._build(isolated_config_root)
        assert cfg.memory.max_history_turns == 50

    def test_tool_sets_from_yaml(self, isolated_config_root: Path) -> None:
        cfg = self._build(isolated_config_root)
        assert cfg.tools.sets == {"main": ["llm_a", "$health"], "health": ["llm_b"]}

    def test_mongodata_allowed_collections_from_yaml(
        self, isolated_config_root: Path
    ) -> None:
        cfg = self._build(isolated_config_root)
        assert cfg.commands.mongodata.allowed_collections == ["asken_daily"]

    def test_llm_default_and_providers_from_yaml(self, isolated_config_root: Path) -> None:
        """llm セクションの構造がそのまま読み取られる。"""
        cfg = self._build(isolated_config_root)
        assert cfg.llm.default == "prov-a"
        assert "prov-a" in cfg.llm.providers
        assert cfg.llm.providers["prov-a"].model == "some-model"

    def test_discord_token_from_env(
        self, isolated_config_root: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """OS 環境変数の DISCORD_TOKEN が `cfg.env.discord_token` に入る。"""
        monkeypatch.setenv("DISCORD_TOKEN", "env-token")
        _write_yaml(isolated_config_root)
        cfg = AppConfig(_env_file=None)
        assert cfg.env.discord_token == "env-token"

    def test_config_root_default_matches_settings_source_fallback(
        self, isolated_config_root: Path
    ) -> None:
        """`EnvConfig.config_root` の既定は settings source のフォールバックと同じ。"""
        assert _config_module.EnvConfig(discord_token="x").config_root == Path("/app/config")


class TestYamlEnvSectionIsIgnored:
    """YAML の `env:` セクションは読まず、警告だけ出す。"""

    def test_env_section_is_not_loaded_and_warns(
        self,
        isolated_config_root: Path,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        _write_yaml(
            isolated_config_root,
            _YAML_WITH_ALL_SECTIONS + 'env:\n  discord_token: yaml-token\n',
        )
        with caplog.at_level("WARNING"):
            with pytest.raises(Exception):
                AppConfig(_env_file=None)

        assert any("env:" in record.message for record in caplog.records)


class TestBotSectionLegacyKeysAreIgnored:
    """履歴系の正は `memory:` で、`bot:` の名残キーは無視する。"""

    def test_bot_max_history_turns_does_not_reach_memory(
        self, isolated_config_root: Path
    ) -> None:
        _write_yaml(
            isolated_config_root,
            'discord:\n  my_user_id: "1234"\nbot:\n  max_history_turns: 99\n' + _DUMMY_LLM_YAML,
        )
        cfg = AppConfig(env={"discord_token": "dummy"}, _env_file=None)
        assert cfg.memory.max_history_turns == 30


class TestToolsConfig:
    """`tools` セクション（名前付きツールセット）。"""

    @pytest.mark.parametrize(
        "raw", [{}, {"sets": None}, {"sets": {}}, {"sets": {"other": ["llm_a"]}}]
    )
    def test_requires_main_set(self, raw) -> None:
        """`main` セットが無ければ黙ってツール無しにせず落とす。"""
        with pytest.raises(ValidationError, match="tools.sets.main is required"):
            _config_module.ToolsConfig(**raw)

    def test_empty_main_is_allowed(self) -> None:
        """ツール無しで動かすなら `main: []`（`main:` の空も同じ）と書ける。"""
        assert _config_module.ToolsConfig(sets={"main": None}).sets == {"main": []}
        assert _config_module.ToolsConfig(sets={"main": []}).sets == {"main": []}

    def test_missing_tools_section_fails(self, isolated_config_root: Path) -> None:
        """`tools:` 節そのものが無い lilla.yaml は起動時に落とす。"""
        _write_yaml(
            isolated_config_root,
            'discord:\n  my_user_id: "1"\n'
            + _DUMMY_LLM_YAML.replace("tools:\n  sets:\n    main: []\n", ""),
        )
        with pytest.raises(ValidationError, match="tools"):
            AppConfig(env={"discord_token": "dummy"}, _env_file=None)

    def test_removed_main_available_tools_fails(self) -> None:
        """廃止した `main_available_tools` が残っていたら無視せず落とす。"""
        with pytest.raises(ValidationError, match="main_available_tools"):
            _config_module.ToolsConfig(main_available_tools=["llm_a"])

    def test_default_result_max_chars(self) -> None:
        """ツール結果の上限は既定で未設定（上限なし）で、正の整数を書ける。"""
        assert _config_module.ToolsConfig(sets={"main": []}).default_result_max_chars is None
        tools = _config_module.ToolsConfig(sets={"main": []}, default_result_max_chars=100)
        assert tools.default_result_max_chars == 100

    @pytest.mark.parametrize("value", [0, -1, "many"])
    def test_rejects_invalid_default_result_max_chars(self, value) -> None:
        """正の整数でない上限は起動時に落とす。"""
        with pytest.raises(ValidationError, match="default_result_max_chars"):
            _config_module.ToolsConfig(sets={"main": []}, default_result_max_chars=value)

    def test_default_execution_timeout_seconds(self) -> None:
        """ツールの実行時間の上限は既定で未設定（上限なし）で、正の整数を書ける。空も未設定。"""
        tools = _config_module.ToolsConfig(sets={"main": []})
        assert tools.default_execution_timeout_seconds is None
        tools = _config_module.ToolsConfig(
            sets={"main": []}, default_execution_timeout_seconds=None
        )
        assert tools.default_execution_timeout_seconds is None
        tools = _config_module.ToolsConfig(
            sets={"main": []}, default_execution_timeout_seconds=120
        )
        assert tools.default_execution_timeout_seconds == 120

    @pytest.mark.parametrize("value", [0, -1, 1.5, 30.0, True, "30", "many"])
    def test_rejects_invalid_default_execution_timeout_seconds(self, value) -> None:
        """正の整数でない上限は起動時に落とす。"""
        with pytest.raises(ValidationError, match="default_execution_timeout_seconds"):
            _config_module.ToolsConfig(
                sets={"main": []}, default_execution_timeout_seconds=value
            )

    @pytest.mark.parametrize("name", ["main", "Health", "a-b_c", "123"])
    def test_accepts_valid_set_names(self, name: str) -> None:
        """半角英数字と `-` `_` だけの名前は使える。"""
        assert name in _config_module.ToolsConfig(sets={"main": [], name: []}).sets

    @pytest.mark.parametrize("name", ["", "$main", "a b", "a.b", "日本語"])
    def test_rejects_invalid_set_names(self, name: str) -> None:
        """空文字や `$` などを含む名前は落とす。"""
        with pytest.raises(ValidationError, match="Invalid tool set name"):
            _config_module.ToolsConfig(sets={"main": [], name: []})


class TestProxyConfig:
    """プロキシ URL の解決規則。"""

    def test_prefers_https(self) -> None:
        proxy = ProxyConfig(http="http://h:1", https="http://s:2")
        assert proxy.resolve_url() == "http://s:2"

    def test_falls_back_to_http(self) -> None:
        assert ProxyConfig(http="http://h:1").resolve_url() == "http://h:1"

    def test_returns_none_when_unset(self) -> None:
        assert ProxyConfig().resolve_url() is None


class TestPathsConfig:
    """`paths` セクション。"""

    def test_legacy_allowed_tool_paths_is_ignored(self) -> None:
        """撤去済みの `allowed_tool_paths` が YAML に残っていても起動は落ちない（読みもしない）。"""
        paths = _config_module.PathsConfig(
            tool_root="/app/tools", allowed_tool_paths="/app/tools,/app/config/tools"
        )
        assert paths.tool_root == Path("/app/tools")
        assert not hasattr(paths, "allowed_tool_paths")


class TestDashboardConfig:
    """`dashboard` セクション（観測用ダッシュボードの HTTP サーバー）。"""

    def test_defaults_when_section_absent(self, isolated_config_root: Path) -> None:
        """`dashboard:` を書かなくても既定値で起動できる（節そのものが省略可）。"""
        _write_yaml(isolated_config_root)
        cfg = AppConfig(env={"discord_token": "dummy"}, _env_file=None)

        assert cfg.dashboard.host == "0.0.0.0"
        assert cfg.dashboard.port == 8765
        assert cfg.dashboard.cookie_secure is True

    def test_values_from_yaml(self, isolated_config_root: Path) -> None:
        """`host` / `port` / `cookie_secure` を YAML から読み取る。"""
        _write_yaml(
            isolated_config_root,
            'discord:\n  my_user_id: "1"\n'
            "dashboard:\n  host: 127.0.0.1\n  port: 9000\n  cookie_secure: false\n"
            + _DUMMY_LLM_YAML,
        )
        cfg = AppConfig(env={"discord_token": "dummy"}, _env_file=None)

        assert cfg.dashboard.host == "127.0.0.1"
        assert cfg.dashboard.port == 9000
        assert cfg.dashboard.cookie_secure is False

    def test_is_a_core_section_name(self) -> None:
        """コア確定のセクションなので、拡張が同名を申告するとロード時に落ちる。"""
        assert "dashboard" in _config_module.core_config_section_names()


class TestHttpConfig:
    """`http` セクション（機械向けクライアントの共有 HTTP サーバー）。"""

    def test_defaults_when_section_absent(self, isolated_config_root: Path) -> None:
        """`http:` を書かなくても既定値で起動できる（節そのものが省略可・CORS は無効）。"""
        _write_yaml(isolated_config_root)
        cfg = AppConfig(env={"discord_token": "dummy"}, _env_file=None)

        assert cfg.http.host == "0.0.0.0"
        assert cfg.http.port == 8080
        assert cfg.http.cors_allowed_origins == []

    def test_values_from_yaml(self, isolated_config_root: Path) -> None:
        """`host` / `port` / `cors_allowed_origins` を YAML から読み取る。"""
        _write_yaml(
            isolated_config_root,
            'discord:\n  my_user_id: "1"\n'
            "http:\n  host: 127.0.0.1\n  port: 80\n"
            '  cors_allowed_origins:\n    - "http://localhost:3000"\n'
            + _DUMMY_LLM_YAML,
        )
        cfg = AppConfig(env={"discord_token": "dummy"}, _env_file=None)

        assert cfg.http.host == "127.0.0.1"
        assert cfg.http.port == 80
        assert cfg.http.cors_allowed_origins == ["http://localhost:3000"]

    def test_is_a_core_section_name(self) -> None:
        """コア確定のセクション名として扱われる。"""
        assert "http" in _config_module.core_config_section_names()


class TestUiConfig:
    """`ui` セクション（Discord 向け文言のロケール）。"""

    def test_locale_defaults_to_ja(self, isolated_config_root: Path) -> None:
        """`ui:` を書かなければ既定の `ja` になる。"""
        _write_yaml(isolated_config_root)
        cfg = AppConfig(env={"discord_token": "dummy"}, _env_file=None)
        assert cfg.ui.locale == "ja"

    def test_locale_from_yaml(self, isolated_config_root: Path) -> None:
        """`ui.locale` を YAML から読み取る。"""
        _write_yaml(
            isolated_config_root,
            'discord:\n  my_user_id: "1"\nui:\n  locale: en\n' + _DUMMY_LLM_YAML,
        )
        cfg = AppConfig(env={"discord_token": "dummy"}, _env_file=None)
        assert cfg.ui.locale == "en"

    def test_unknown_locale_does_not_fail_startup(self, isolated_config_root: Path) -> None:
        """未知のロケール名でも設定の読み込み自体は成功する（文言側でフォールバックする）。"""
        _write_yaml(
            isolated_config_root,
            'discord:\n  my_user_id: "1"\nui:\n  locale: fr\n' + _DUMMY_LLM_YAML,
        )
        cfg = AppConfig(env={"discord_token": "dummy"}, _env_file=None)
        assert cfg.ui.locale == "fr"

    def test_timezone_defaults_to_none(self, isolated_config_root: Path) -> None:
        """`ui.timezone` を書かなければ `None`（OS のローカルに従う）になる。"""
        _write_yaml(isolated_config_root)
        cfg = AppConfig(env={"discord_token": "dummy"}, _env_file=None)
        assert cfg.ui.timezone is None

    def test_timezone_from_yaml(self, isolated_config_root: Path) -> None:
        """`ui.timezone` を YAML から読み取る。"""
        _write_yaml(
            isolated_config_root,
            'discord:\n  my_user_id: "1"\nui:\n  timezone: Asia/Tokyo\n' + _DUMMY_LLM_YAML,
        )
        cfg = AppConfig(env={"discord_token": "dummy"}, _env_file=None)
        assert cfg.ui.timezone == "Asia/Tokyo"

    def test_explicit_null_timezone_is_none(self, isolated_config_root: Path) -> None:
        """YAML の `timezone:`（null）も未指定と同じ扱いになる。"""
        _write_yaml(
            isolated_config_root,
            'discord:\n  my_user_id: "1"\nui:\n  timezone:\n' + _DUMMY_LLM_YAML,
        )
        cfg = AppConfig(env={"discord_token": "dummy"}, _env_file=None)
        assert cfg.ui.timezone is None

    def test_unknown_timezone_fails_startup(self, isolated_config_root: Path) -> None:
        """`ZoneInfo` が受け付けない名前は起動時に失敗する（ロケールと異なり落とす）。"""
        _write_yaml(
            isolated_config_root,
            'discord:\n  my_user_id: "1"\nui:\n  timezone: Nowhere/Nothing\n' + _DUMMY_LLM_YAML,
        )
        with pytest.raises(ValidationError):
            AppConfig(env={"discord_token": "dummy"}, _env_file=None)

    def test_empty_timezone_fails_startup(self, isolated_config_root: Path) -> None:
        """空文字はフォールバックせず起動時に失敗する。"""
        _write_yaml(
            isolated_config_root,
            'discord:\n  my_user_id: "1"\nui:\n  timezone: ""\n' + _DUMMY_LLM_YAML,
        )
        with pytest.raises(ValidationError):
            AppConfig(env={"discord_token": "dummy"}, _env_file=None)


class TestYamlSearchUsesEnvConfigRoot:
    """`lilla.yaml` の探索先が `.env` の `CONFIG_ROOT` にも従うことを固定する。

    `EnvConfigSettingsSource` と同じ優先順位（OS 環境変数 > `.env` > 既定値）で
    `CONFIG_ROOT` を解決し、その結果のディレクトリの `lilla.yaml` を読む。
    """

    def test_config_root_from_dotenv_only(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """OS に `CONFIG_ROOT` が無く `.env` にだけあるとき、`.env` 側のディレクトリを見る。

        `settings_customise_sources` は `cls.model_config["env_file"]`（既定 `.env`）を
        読むため、`.env` を検証する際はカレントディレクトリを切り替えて配置する。
        """
        for env_name in [*_CORE_ENV_NAMES, "CONFIG_ROOT"]:
            monkeypatch.delenv(env_name, raising=False)
        monkeypatch.chdir(tmp_path)

        yaml_dir = tmp_path / "from_dotenv"
        yaml_dir.mkdir()
        _write_yaml(yaml_dir, 'discord:\n  my_user_id: "from-dotenv"\n' + _DUMMY_LLM_YAML)

        (tmp_path / ".env").write_text(
            f"DISCORD_TOKEN=dummy\nCONFIG_ROOT={yaml_dir}\n", encoding="utf-8"
        )

        cfg = AppConfig()
        assert cfg.discord.my_user_id == "from-dotenv"
        assert cfg.env.config_root == yaml_dir

    def test_os_config_root_wins_over_dotenv(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """OS 環境変数と `.env` の両方に `CONFIG_ROOT` があるとき、OS 側が優先される。"""
        for env_name in _CORE_ENV_NAMES:
            monkeypatch.delenv(env_name, raising=False)
        monkeypatch.chdir(tmp_path)

        os_dir = tmp_path / "from_os"
        os_dir.mkdir()
        _write_yaml(os_dir, 'discord:\n  my_user_id: "from-os"\n' + _DUMMY_LLM_YAML)

        dotenv_dir = tmp_path / "from_dotenv"
        dotenv_dir.mkdir()
        _write_yaml(dotenv_dir, 'discord:\n  my_user_id: "from-dotenv"\n' + _DUMMY_LLM_YAML)

        (tmp_path / ".env").write_text(
            f"DISCORD_TOKEN=dummy\nCONFIG_ROOT={dotenv_dir}\n", encoding="utf-8"
        )
        monkeypatch.setenv("CONFIG_ROOT", str(os_dir))

        cfg = AppConfig()
        assert cfg.discord.my_user_id == "from-os"
        assert cfg.env.config_root == os_dir


class TestDotenvAppliedToOsEnviron:
    """`.env` の値を `os.environ` へ反映する（プロバイダ依存の LLM API キー向け）。"""

    def test_dotenv_only_value_is_applied(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """OS に無く `.env` にだけある変数は `os.environ` から読めるようになる。"""
        monkeypatch.delenv("GROK_API_KEY", raising=False)
        monkeypatch.chdir(tmp_path)
        (tmp_path / ".env").write_text("GROK_API_KEY=from-dotenv\n", encoding="utf-8")

        try:
            _config_module._apply_dotenv_to_os_environ()
            assert os.environ["GROK_API_KEY"] == "from-dotenv"
        finally:
            os.environ.pop("GROK_API_KEY", None)

    def test_os_environ_value_wins_over_dotenv(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """同じ名前が OS にも `.env` にもあるとき、OS 側の値が優先される。"""
        monkeypatch.setenv("GROK_API_KEY", "from-os")
        monkeypatch.chdir(tmp_path)
        (tmp_path / ".env").write_text("GROK_API_KEY=from-dotenv\n", encoding="utf-8")

        _config_module._apply_dotenv_to_os_environ()

        assert os.environ["GROK_API_KEY"] == "from-os"


class TestLlmConfigValidation:
    """`llm.default` が `llm.providers` に存在することを起動時に検証する。"""

    def test_missing_llm_section_fails(self, isolated_config_root: Path) -> None:
        """`llm:` を書かないと、クラスデフォルト（`providers={}`）に対して検証が走り落ちる。"""
        _write_yaml(isolated_config_root, 'discord:\n  my_user_id: "1"\n')
        with pytest.raises(ValidationError):
            AppConfig(env={"discord_token": "dummy"}, _env_file=None)

    def test_default_with_empty_providers_fails(self, isolated_config_root: Path) -> None:
        _write_yaml(
            isolated_config_root,
            'discord:\n  my_user_id: "1"\nllm:\n  default: dummy\n  providers: {}\n',
        )
        with pytest.raises(ValidationError):
            AppConfig(env={"discord_token": "dummy"}, _env_file=None)

    def test_default_not_in_providers_fails(self, isolated_config_root: Path) -> None:
        _write_yaml(
            isolated_config_root,
            'discord:\n  my_user_id: "1"\n'
            "llm:\n"
            "  default: missing\n"
            "  providers:\n"
            "    other:\n"
            "      type: ollama\n"
            "      url: http://localhost:11434\n"
            "      model: dummy\n",
        )
        with pytest.raises(ValidationError):
            AppConfig(env={"discord_token": "dummy"}, _env_file=None)

    def test_default_matching_provider_succeeds(self, isolated_config_root: Path) -> None:
        _write_yaml(isolated_config_root, 'discord:\n  my_user_id: "1"\n' + _DUMMY_LLM_YAML)
        cfg = AppConfig(env={"discord_token": "dummy"}, _env_file=None)
        assert cfg.llm.default == "dummy"

    def test_reserved_provider_name_fails(self, isolated_config_root: Path) -> None:
        """`!model reset` と衝突する `reset` をプロバイダー名に使うと起動時に落ちる。"""
        _write_yaml(
            isolated_config_root,
            'discord:\n  my_user_id: "1"\n'
            "llm:\n"
            "  default: reset\n"
            "  providers:\n"
            "    reset:\n"
            "      type: ollama\n"
            "      url: http://localhost:11434\n"
            "      model: dummy\n",
        )
        with pytest.raises(ValidationError, match="reserved name"):
            AppConfig(env={"discord_token": "dummy"}, _env_file=None)

    def test_provider_type_typo_fails(self, isolated_config_root: Path) -> None:
        _write_yaml(
            isolated_config_root,
            'discord:\n  my_user_id: "1"\n'
            "llm:\n"
            "  default: dummy\n"
            "  providers:\n"
            "    dummy:\n"
            "      type: ollmaa\n"
            "      url: http://localhost:11434\n"
            "      model: dummy\n",
        )
        with pytest.raises(ValidationError):
            AppConfig(env={"discord_token": "dummy"}, _env_file=None)

    @pytest.mark.parametrize("provider_type", ["ollama", "openai_compat"])
    def test_provider_type_valid_values_succeed(
        self, isolated_config_root: Path, provider_type: str
    ) -> None:
        _write_yaml(
            isolated_config_root,
            'discord:\n  my_user_id: "1"\n'
            "tools:\n  sets:\n    main: []\n"
            "llm:\n"
            "  default: dummy\n"
            "  providers:\n"
            "    dummy:\n"
            f"      type: {provider_type}\n"
            "      url: http://localhost:11434\n"
            "      model: dummy\n",
        )
        cfg = AppConfig(env={"discord_token": "dummy"}, _env_file=None)
        assert cfg.llm.providers["dummy"].type == provider_type


class TestNoFlattenApiRemains:
    """flatten 方式の名残がコアに残っていないことを保証する。"""

    @pytest.mark.parametrize(
        "name",
        ["_flatten_yaml_config", "register_yaml_flatten_extension", "_yaml_flatten_extensions"],
    )
    def test_flatten_symbols_are_gone(self, name: str) -> None:
        assert not hasattr(_config_module, name)

    def test_no_public_name_contains_flatten(self) -> None:
        assert [n for n in dir(_config_module) if "flatten" in n.lower()] == []


class TestDiscordChannels:
    """`discord.channels` の読み込み・検証・ヘルパーの挙動を固定する。"""

    def _build(self, config_root: Path, discord_body: str) -> "AppConfig":
        """`discord:` セクションの本文を差し替えた AppConfig を組み立てる。"""
        _write_yaml(config_root, discord_body + _DUMMY_LLM_YAML)
        return AppConfig(env={"discord_token": "dummy"}, _env_file=None)

    def test_channels_default_to_empty_list(self, isolated_config_root: Path) -> None:
        """`channels` 未設定でも起動でき、空リストになる。"""
        cfg = self._build(isolated_config_root, 'discord:\n  my_user_id: "1"\n')
        assert cfg.discord.channels == []

    def test_channels_are_loaded_from_yaml(self, isolated_config_root: Path) -> None:
        cfg = self._build(
            isolated_config_root,
            'discord:\n'
            '  my_user_id: "1"\n'
            "  channels:\n"
            "    - name: dev\n"
            '      channel_id: "123456789012345678"\n'
            "      mention_optional: true\n"
            "    - name: lounge\n"
            '      channel_id: "234567890123456789"\n',
        )
        assert [entry.name for entry in cfg.discord.channels] == ["dev", "lounge"]
        assert cfg.discord.channels[0].mention_optional is True

    def test_mention_optional_defaults_to_false(self, isolated_config_root: Path) -> None:
        """`mention_optional` 省略時は False になる。"""
        cfg = self._build(
            isolated_config_root,
            'discord:\n  my_user_id: "1"\n  channels:\n    - name: lounge\n'
            '      channel_id: "234567890123456789"\n',
        )
        assert cfg.discord.channels[0].mention_optional is False

    @pytest.mark.parametrize(
        "channels_body",
        [
            # name の重複
            "    - name: dev\n"
            '      channel_id: "111"\n'
            "    - name: dev\n"
            '      channel_id: "222"\n',
            # channel_id の重複
            "    - name: dev\n"
            '      channel_id: "111"\n'
            "    - name: lounge\n"
            '      channel_id: "111"\n',
        ],
    )
    def test_duplicate_entries_fail_fast(
        self, isolated_config_root: Path, channels_body: str
    ) -> None:
        """`name` / `channel_id` の重複は起動時に落とす。"""
        with pytest.raises(ValidationError):
            self._build(
                isolated_config_root,
                'discord:\n  my_user_id: "1"\n  channels:\n' + channels_body,
            )

    def test_blank_name_fails_fast(self, isolated_config_root: Path) -> None:
        """空白のみの `name` は起動時に落とす。"""
        with pytest.raises(ValidationError):
            self._build(
                isolated_config_root,
                'discord:\n  my_user_id: "1"\n  channels:\n'
                '    - name: "   "\n      channel_id: "111"\n',
            )

    def test_surrounding_whitespace_is_stripped(self, isolated_config_root: Path) -> None:
        """`name` / `channel_id` は前後の空白を除いて保持する。"""
        cfg = self._build(
            isolated_config_root,
            'discord:\n  my_user_id: "1"\n  channels:\n'
            '    - name: "  dev  "\n      channel_id: "  111  "\n',
        )
        assert cfg.discord.channels[0].name == "dev"
        assert cfg.discord.channels[0].channel_id == "111"

    def _lookup_config(self, config_root: Path) -> "AppConfig":
        """ヘルパー検証用に 2 件登録した AppConfig を返す。"""
        return self._build(
            config_root,
            'discord:\n'
            '  my_user_id: "1"\n'
            "  channels:\n"
            "    - name: dev\n"
            '      channel_id: "111"\n'
            "      mention_optional: true\n"
            "    - name: Lounge\n"
            '      channel_id: "222"\n',
        )

    def test_find_channel_by_id_accepts_int_and_str(self, isolated_config_root: Path) -> None:
        """Discord 側の int ID でも設定側の文字列でも同じエントリを引ける。"""
        cfg = self._lookup_config(isolated_config_root)
        assert cfg.discord.find_channel_by_id(111).name == "dev"
        assert cfg.discord.find_channel_by_id("111").name == "dev"

    def test_find_channel_by_id_returns_none_for_unregistered(
        self, isolated_config_root: Path
    ) -> None:
        cfg = self._lookup_config(isolated_config_root)
        assert cfg.discord.find_channel_by_id(999) is None

    def test_find_channel_by_name_ignores_surrounding_whitespace(
        self, isolated_config_root: Path
    ) -> None:
        cfg = self._lookup_config(isolated_config_root)
        assert cfg.discord.find_channel_by_name("  dev  ").channel_id == "111"

    def test_find_channel_by_name_is_case_sensitive(self, isolated_config_root: Path) -> None:
        """名前解決は完全一致で、大文字小文字は区別する。"""
        cfg = self._lookup_config(isolated_config_root)
        assert cfg.discord.find_channel_by_name("Lounge").channel_id == "222"
        assert cfg.discord.find_channel_by_name("lounge") is None

    def test_find_channel_by_name_returns_none_for_unregistered(
        self, isolated_config_root: Path
    ) -> None:
        cfg = self._lookup_config(isolated_config_root)
        assert cfg.discord.find_channel_by_name("nope") is None


class TestLlmSendBlocklistPath:
    """`llm.send_blocklist_path` の検証。"""

    def _llm(self, path):
        from lilla_core.core.config import LlmConfig
        return LlmConfig(
            default="d",
            providers={"d": {"type": "ollama", "url": "http://x", "model": "m"}},
            send_blocklist_path=path,
        )

    def test_default_is_none(self) -> None:
        assert self._llm(None).send_blocklist_path is None

    def test_accepts_absolute_path(self, tmp_path: Path) -> None:
        path = str(tmp_path / "list.json")
        assert self._llm(path).send_blocklist_path == path

    @pytest.mark.parametrize(
        "path",
        ["list.json", "./list.json", "", "file:/abs/list.json", "dir:/abs", "${config_root}/list.json"],
    )
    def test_rejects_non_absolute_specs(self, path: str) -> None:
        from pydantic import ValidationError
        with pytest.raises(ValidationError):
            self._llm(path)


class TestLlmResponsePrefixStripPatterns:
    """`llm.response_prefix_strip_patterns` の検証。"""

    def _llm(self, **kwargs):
        from lilla_core.core.config import LlmConfig
        return LlmConfig(
            default="d",
            providers={"d": {"type": "ollama", "url": "http://x", "model": "m"}},
            **kwargs,
        )

    def test_default_when_omitted(self) -> None:
        from lilla_core.core.config import DEFAULT_RESPONSE_PREFIX_STRIP_PATTERNS
        patterns = self._llm().response_prefix_strip_patterns
        assert patterns == list(DEFAULT_RESPONSE_PREFIX_STRIP_PATTERNS)

    def test_null_means_default(self) -> None:
        from lilla_core.core.config import DEFAULT_RESPONSE_PREFIX_STRIP_PATTERNS
        patterns = self._llm(response_prefix_strip_patterns=None).response_prefix_strip_patterns
        assert patterns == list(DEFAULT_RESPONSE_PREFIX_STRIP_PATTERNS)

    def test_empty_list_is_kept(self) -> None:
        assert self._llm(response_prefix_strip_patterns=[]).response_prefix_strip_patterns == []

    def test_accepts_custom_patterns(self) -> None:
        patterns = [r"\(\d+\)\s*"]
        assert self._llm(response_prefix_strip_patterns=patterns).response_prefix_strip_patterns == patterns

    def test_rejects_invalid_regex(self) -> None:
        from pydantic import ValidationError
        with pytest.raises(ValidationError, match=r"response_prefix_strip_patterns\[1\]"):
            self._llm(response_prefix_strip_patterns=[r"\[\d+\]", "[unclosed"])

    def test_invalid_regex_in_yaml_fails_at_startup(self, isolated_config_root: Path) -> None:
        """不正な正規表現を lilla.yaml に書くと設定の読み込み（起動時）で落ちる。"""
        from pydantic import ValidationError
        body = _YAML_WITH_ALL_SECTIONS + "  response_prefix_strip_patterns:\n    - '[unclosed'\n"
        _write_yaml(isolated_config_root, body)
        with pytest.raises(ValidationError):
            AppConfig(env={"discord_token": "dummy"}, _env_file=None)

    def test_loads_single_quoted_patterns_from_yaml(self, isolated_config_root: Path) -> None:
        """YAML のシングルクォート内のバックスラッシュは 1 つのまま正規表現に届く。"""
        body = _YAML_WITH_ALL_SECTIONS + "  response_prefix_strip_patterns:\n    - '\\[\\d{1,2}:\\d{2}\\]\\s*'\n"
        _write_yaml(isolated_config_root, body)
        cfg = AppConfig(env={"discord_token": "dummy"}, _env_file=None)
        assert cfg.llm.response_prefix_strip_patterns == [r"\[\d{1,2}:\d{2}\]\s*"]
