"""ウェブ検索・ページ取得と、それを使う Web 専門家の拡張（公式拡張パックの 1 つ）。

`${CONFIG_ROOT}/extensions/web/extension.yaml` を置いて読み込む。他の拡張には依存しない。

この拡張が持つもの:
- `extensions.web` セクションのモデル（`WebConfig`）とその申告
- ツール共通の処理（`web_tools.py`。API の呼び出し・エラーの変換・外部データの囲み）
- 検索・取得・Web 専門家の LLM ツール（`tools/`。`tool_roots()` で探索ルートへ足す）と、その
  既定のツール YAML（`tool_configs/`。`tool_config_roots()` で同梱する）
- Web 専門家の既定のプロンプト（`prompts/`。ja / en）

検索・取得に使うサービスは設定の `provider` で選ぶ（今は `deepseek` だけ）。拡張とツールの
名前にサービス名は入れない。

モジュールの import 時に `extension` インスタンスを生成するため、ここでは
サブモジュール（`web_tools`）を import しない。
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator

from lilla_core.core.extension import Extension

_PACKAGE_DIR = Path(__file__).resolve().parent

_ENV_NAME_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


class DeepSeekConfig(BaseModel):
    """DeepSeek の Search & Fetch API への接続の設定。"""

    model_config = ConfigDict(extra="forbid")

    #: API キーを入れた環境変数の名前（キーそのものは書かない）。
    api_key_env: str = "DEEPSEEK_API_KEY"
    #: API のベース URL。
    base_url: str = "https://api.deepseek.com"
    #: HTTP のタイムアウト（秒）。
    timeout: int = Field(default=60, gt=0)

    @field_validator("api_key_env")
    @classmethod
    def _validate_api_key_env(cls, value: str) -> str:
        """環境変数の名前の形でない値（キーそのものの書き間違いなど）を拒否する。"""
        if not _ENV_NAME_RE.fullmatch(value):
            raise ValueError("api_key_env must be the name of an environment variable")
        return value

    @field_validator("base_url")
    @classmethod
    def _validate_base_url(cls, value: str) -> str:
        """http / https の URL だけを受け付け、末尾の `/` を取り除く。"""
        parts = urlsplit(value)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ValueError("base_url must be an http or https URL")
        return value.rstrip("/")


class WebConfig(BaseModel):
    """extension.yaml の `config`（`cfg.extensions.web`）。"""

    model_config = ConfigDict(extra="forbid")

    #: 検索・取得に使うサービス。
    provider: Literal["deepseek"] = "deepseek"
    #: `provider: deepseek` のときの接続の設定。
    deepseek: DeepSeekConfig = Field(default_factory=DeepSeekConfig)


class WebExtension(Extension):
    """ウェブ検索・ページ取得の設定とツールを申告する拡張。"""

    name = "web"

    def display_name(self) -> str:
        """ダッシュボードの設定画面に出す表示名を返す（画面の文言に合わせて日本語の直書き）。"""
        return "ウェブ検索"

    def config_model(self) -> type[BaseModel]:
        """YAML セクションのモデルを返す（節名は `extensions.web`）。"""
        return WebConfig

    def tool_roots(self) -> list[Path]:
        """LLM ツール（このパッケージの `tools/`）の探索先を返す。"""
        return [_PACKAGE_DIR / "tools"]

    def tool_config_roots(self) -> list[Path]:
        """同梱する既定のツール YAML（このパッケージの `tool_configs/`）のディレクトリを返す。"""
        return [_PACKAGE_DIR / "tool_configs"]

    def config_template_dir(self) -> Path:
        """`${CONFIG_ROOT}/extensions/<拡張名>/` の雛形（このパッケージの `config_template/`）を返す。"""
        return _PACKAGE_DIR / "config_template"


extension = WebExtension()
