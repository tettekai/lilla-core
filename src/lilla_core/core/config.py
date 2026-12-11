from __future__ import annotations

import logging
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, TypeVar
from zoneinfo import ZoneInfo

import yaml
from dotenv import dotenv_values, load_dotenv
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StrictStr,
    create_model,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource, SettingsConfigDict

from lilla_core.utils.resource_loader import SourceSpec, load_text_resources, notes_logical_path

logger = logging.getLogger(__name__)


def _apply_dotenv_to_os_environ() -> None:
    """`.env` の値を `os.environ` へ反映する（起動時に 1 度だけ呼ぶ）。

    LLM プロバイダーの API キー（`GROK_API_KEY` など、`api_key_env` で指定した
    名前）はプロバイダごとに変数名が異なるため `EnvConfig` のフィールドにせず、
    `api/llm_client.py` が `os.environ.get(provider.api_key_env)` で直接読む。
    そのままでは `.env` に書いても反映されないため、ここで `.env` の内容を
    `os.environ` へ書き戻す。既に `os.environ` にある値は上書きしない
    （python-dotenv の既定動作）。`EnvConfig` の各フィールド（`DISCORD_TOKEN` など）は
    引き続き `EnvConfigSettingsSource` が個別に解決するため、ここでの反映と
    重複しても副作用はない。
    """
    load_dotenv(".env", override=False)


_apply_dotenv_to_os_environ()


#: `LlmProviderConfig.type` のうち、実際に LLM へ HTTP を出す具体プロバイダーの種別。
CONCRETE_LLM_PROVIDER_TYPES = ("ollama", "openai_compat")

#: 具体プロバイダーの `timeout_seconds` の既定値（LLM の応答を待つ上限の秒数）
LLM_REQUEST_TIMEOUT_SECONDS = 300.0

#: resolver の `timeout_seconds` の既定値（`async def resolve` を待つ上限の秒数）
RESOLVER_TIMEOUT_SECONDS = 10.0

#: 具体プロバイダーの `max_retries` の既定値（一時的な失敗で送り直す回数）
LLM_MAX_RETRIES = 2

#: 具体プロバイダーの `retry_backoff_seconds` の既定値（1 回目の再試行の前に待つ基準の秒数）
LLM_RETRY_BACKOFF_SECONDS = 1.0

#: 具体プロバイダーの `retry_max_wait_seconds` の既定値（1 回の再試行の前に待つ上限の秒数）
LLM_RETRY_MAX_WAIT_SECONDS = 30.0

#: 具体プロバイダーの `cooldown_seconds` の既定値（失敗したプロバイダーを記憶する秒数）
LLM_COOLDOWN_SECONDS = 300.0

#: resolver の `max_reselections` の既定値（1 回の LLM 呼び出しで別プロバイダーへ選び直す上限）
LLM_MAX_RESELECTIONS = 2

#: 再試行の設定項目（具体プロバイダーだけが持つ）
_LLM_RETRY_FIELDS = (
    "max_retries",
    "retry_backoff_seconds",
    "retry_max_wait_seconds",
    "retry_on_timeout",
)


class LlmProviderConfig(BaseModel):
    """LLMプロバイダーの設定モデル。

    `type` が `ollama` / `openai_compat` のエントリは具体プロバイダーで、`url` /
    `model` が必須。`resolver` のエントリは回しごとに具体プロバイダー名を選ぶ
    スクリプト（`script`）と、選べなかったときの落とし先（`fallback`）を持ち、
    自身は HTTP を出さない（`url` / `model` などは書かない）。
    """

    type: Literal["ollama", "openai_compat", "resolver"]
    url: str | None = None
    model: str | None = None
    # openai_compat タイプのみ
    api_key_env: str | None = None
    # プロバイダー固有の追加パラメータ（POSTボディのトップレベルに展開される）
    extra_params: dict[str, Any] = {}
    # 具体プロバイダーのみ。このプロバイダーへ送る回だけシステムプロンプトの末尾へ
    # 空行区切りで足す追記の source spec（`file:` / `dir:`、`${config_root}` 展開、
    # 相対パスは `CONFIG_ROOT` 基準）。resolver 型に書かれていても使わない（起動も落とさない）
    prompt: SourceSpec | None = None
    # resolver タイプのみ
    # `resolve(ctx)` を定義した Python ファイルのパス（`${config_root}` 展開・
    # `file:` 接頭は任意。相対パスは `CONFIG_ROOT` 基準。`CONFIG_ROOT` 配下のみ）
    script: str | None = None
    # `resolve` が具体名を返せなかったときに使う具体プロバイダー名
    fallback: str | None = None
    # 待ち時間の上限（秒）。具体プロバイダーでは LLM の応答待ち（既定 300 秒）、
    # resolver では `async def resolve` の待ち時間（既定 10 秒。超えたら `fallback` へ落とす）。
    # 未指定なら `type` に応じた既定値をバリデータが入れる
    timeout_seconds: float | None = None
    # 具体プロバイダーのみ。概算コストの表示に使う単価（100 万トークンあたり。通貨は
    # 利用者が決める）。未指定ならコストを出さない
    input_price_per_million_tokens: float | None = None
    output_price_per_million_tokens: float | None = None
    # 具体プロバイダーのみ。`run_conversation` のツールループでこのプロバイダーが最終応答
    # （tool_calls なし）を返したとき、その本文を捨てて以降の応答を任せる具体プロバイダー名。
    # 書き直し先には同じツールを渡し、ツールを呼べばそのままツールループを続ける。
    # 書き直し先の `final_reply_provider` は見ない（連鎖しない）。未指定なら書き直さない
    final_reply_provider: str | None = None
    # ollama タイプのみ。モデルをメモリに載せておく時間（`"30m"` などの文字列か秒数の整数。
    # `-1` は無期限、`0` は即時アンロード）。リクエストのトップレベルに付ける。
    # 書式は検証しない（不正な書式は Ollama 側のエラー）。未指定なら送らない
    keep_alive: StrictStr | StrictInt | None = None
    # 具体プロバイダーのみ。一時的な失敗（HTTP 429 / 500 / 502 / 503 / 504・接続エラー）の
    # とき、同じプロバイダーへ同じリクエストを送り直す回数（0 以上。既定 2。0 で再試行しない）
    max_retries: StrictInt | None = None
    # 具体プロバイダーのみ。再試行の前に待つ基準の秒数（正の数。既定 1 秒）。n 回目の再試行の
    # 前は基準 × 2^(n-1) にジッターを足して待つ（応答に `Retry-After` があればそちらを使う）
    retry_backoff_seconds: float | None = None
    # 具体プロバイダーのみ。1 回の再試行の前に待つ上限の秒数（正の数。既定 30 秒）。
    # `Retry-After` がこれを超える回は再試行せずに失敗させる
    retry_max_wait_seconds: float | None = None
    # 具体プロバイダーのみ。`timeout_seconds` を超えた回も再試行するか（既定 false。
    # 上流で最初のリクエストも処理されて料金が二重にかかりうるため）
    retry_on_timeout: StrictBool | None = None
    # 具体プロバイダーのみ。別プロバイダーへ回す対象の失敗（HTTP 404 / 408 / 429 / 5xx・
    # 接続エラー・タイムアウト）のあと、このプロバイダーを失敗したものとして記憶する秒数
    # （0 以上。既定 300 秒。0 で記憶しない）。応答に `Retry-After` があればそちらを使う
    cooldown_seconds: float | None = None
    # resolver のみ。1 回の LLM 呼び出しが失敗したあと、`resolve` を呼び直して別の具体
    # プロバイダーへ同じリクエストを送る回数の上限（0 以上の整数。既定 2。0 で選び直さない）
    max_reselections: StrictInt | None = None

    @model_validator(mode="before")
    @classmethod
    def _drop_resolver_prompt(cls, data: Any) -> Any:
        """resolver エントリの `prompt` を型の検証より前に捨てる。

        resolver は送信しないため追記の持ち主にせず、書かれていても起動を落とさない。
        `SourceSpec` の型検証より前に取り除くことで、文字列・文字列の列以外
        （`prompt: 123` やマッピングなど）が書かれていても無視できるようにする。
        """
        if isinstance(data, dict) and data.get("type") == "resolver" and "prompt" in data:
            data = {key: value for key, value in data.items() if key != "prompt"}
        return data

    @model_validator(mode="after")
    def _validate_fields_for_type(self) -> "LlmProviderConfig":
        """`type` ごとに必須・不可の項目が揃っていることを検証する。

        具体プロバイダーは `url` / `model` が必須で `script` / `fallback` を持たない。
        resolver は `script` / `fallback` が必須で、HTTP を出さないため `url` /
        `model` / `api_key_env` / `extra_params` を持たない。
        `prompt` は具体プロバイダーでのみ source spec の形を検証し、resolver では
        書かれていても検証せず無視する（resolver は送信しないため追記の持ち主にしない）。
        `timeout_seconds` は正の数に限り、未指定なら `type` に応じた既定値
        （具体プロバイダー 300 秒・resolver 10 秒）を入れる。
        単価（`input_price_per_million_tokens` / `output_price_per_million_tokens`）は
        具体プロバイダーだけが持ち、0 以上に限る。
        `final_reply_provider` も具体プロバイダーだけが持つ（指す先の検証は `LlmConfig`）。
        `keep_alive` は `ollama` だけが持つ（`openai_compat` / `resolver` に書けば落とす）。
        再試行の設定（`max_retries` / `retry_backoff_seconds` / `retry_max_wait_seconds` /
        `retry_on_timeout`）も具体プロバイダーだけが持ち、未指定なら既定値（2 回・1 秒・
        30 秒・false）を入れる。`max_retries` は 0 以上、秒数は正の数に限る。
        `cooldown_seconds` は具体プロバイダーだけ（0 以上・既定 300 秒）、`max_reselections` は
        resolver だけ（0 以上の整数・既定 2）が持つ。
        """
        if self.keep_alive is not None and self.type != "ollama":
            raise ValueError(
                f"llm provider of type '{self.type}' must not set: keep_alive"
            )
        if self.type == "resolver":
            missing = [name for name in ("script", "fallback") if not getattr(self, name)]
            if missing:
                raise ValueError(
                    f"llm provider of type 'resolver' requires: {', '.join(missing)}"
                )
            unexpected = [
                name
                for name in (
                    "url",
                    "model",
                    "api_key_env",
                    "input_price_per_million_tokens",
                    "output_price_per_million_tokens",
                    "final_reply_provider",
                    "cooldown_seconds",
                    *_LLM_RETRY_FIELDS,
                )
                if getattr(self, name) is not None
            ]
            if self.extra_params:
                unexpected.append("extra_params")
            if unexpected:
                raise ValueError(
                    "llm provider of type 'resolver' must not set: " + ", ".join(unexpected)
                )
            if self.max_reselections is None:
                self.max_reselections = LLM_MAX_RESELECTIONS
            elif self.max_reselections < 0:
                raise ValueError("llm provider max_reselections must not be negative")
        else:
            missing = [name for name in ("url", "model") if not getattr(self, name)]
            if missing:
                raise ValueError(
                    f"llm provider of type '{self.type}' requires: {', '.join(missing)}"
                )
            unexpected = [
                name
                for name in ("script", "fallback", "max_reselections")
                if getattr(self, name) is not None
            ]
            if unexpected:
                raise ValueError(
                    f"llm provider of type '{self.type}' must not set: {', '.join(unexpected)}"
                )
            if self.prompt is not None:
                _validate_provider_prompt_spec(self.prompt)
            for name in ("input_price_per_million_tokens", "output_price_per_million_tokens"):
                price = getattr(self, name)
                if price is not None and price < 0:
                    raise ValueError(f"llm provider {name} must not be negative")
            self._apply_retry_defaults()
            if self.cooldown_seconds is None:
                self.cooldown_seconds = LLM_COOLDOWN_SECONDS
            elif self.cooldown_seconds < 0:
                raise ValueError("llm provider cooldown_seconds must not be negative")
        if self.timeout_seconds is None:
            self.timeout_seconds = (
                RESOLVER_TIMEOUT_SECONDS if self.type == "resolver" else LLM_REQUEST_TIMEOUT_SECONDS
            )
        elif self.timeout_seconds <= 0:
            raise ValueError("llm provider timeout_seconds must be positive")
        return self

    def _apply_retry_defaults(self) -> None:
        """具体プロバイダーの再試行の設定を検証し、未指定の項目へ既定値を入れる。

        Raises:
            ValueError: `max_retries` が負、または秒数が正でない場合。
        """
        if self.max_retries is None:
            self.max_retries = LLM_MAX_RETRIES
        elif self.max_retries < 0:
            raise ValueError("llm provider max_retries must not be negative")
        for name, default in (
            ("retry_backoff_seconds", LLM_RETRY_BACKOFF_SECONDS),
            ("retry_max_wait_seconds", LLM_RETRY_MAX_WAIT_SECONDS),
        ):
            value = getattr(self, name)
            if value is None:
                setattr(self, name, default)
            elif value <= 0:
                raise ValueError(f"llm provider {name} must be positive")
        if self.retry_on_timeout is None:
            self.retry_on_timeout = False


def _validate_provider_prompt_spec(spec: SourceSpec) -> None:
    """具体プロバイダーの `prompt` が `file:` / `dir:` 付きの source spec か検証する。

    本文の直書きや接頭辞の無いパスは、読み込み時ではなく起動時に落とす。

    Raises:
        ValueError: 空の指定、または `file:` / `dir:` で始まらない要素がある場合。
    """
    specs = [spec] if isinstance(spec, str) else list(spec)
    if not specs:
        raise ValueError("llm provider prompt must not be empty")
    for item in specs:
        stripped = item.strip()
        for prefix in ("file:", "dir:"):
            if stripped.startswith(prefix) and stripped[len(prefix):].strip():
                break
        else:
            raise ValueError(
                f"llm provider prompt must be a source spec starting with file: or dir: : {item!r}"
            )


def resolve_llm_provider_prompt_spec(spec: SourceSpec, config_root: str | Path) -> list[str]:
    """具体プロバイダーの `prompt` を、相対パスを `config_root` 基準にした spec 列へ直す。

    `${config_root}` を展開したうえで、`file:` / `dir:` の後ろが相対パスなら
    `config_root` を前に付ける（`load_text_resources` は相対パスをカレントディレクトリ
    基準で読むため、ここで揃えてから渡す）。`$notes` で始まるものはディスクのパスでは
    ないため、そのまま渡す。

    Args:
        spec: `lilla.yaml` に書かれた `prompt` の値（文字列かその列）。
        config_root: `${config_root}` 展開と相対パスの基準に使うディレクトリ。

    Returns:
        `load_text_resources` にそのまま渡せる spec のリスト。
    """
    specs = [spec] if isinstance(spec, str) else list(spec)
    resolved: list[str] = []
    for item in specs:
        expanded = item.replace("${config_root}", str(config_root)).strip()
        prefix = "file:" if expanded.startswith("file:") else "dir:"
        rest = expanded[len(prefix):].strip()
        if notes_logical_path(rest) is not None:
            # `$notes` は保存先 notes の論理パスで、ディスクの相対パスではない
            resolved.append(f"{prefix}{rest}")
            continue
        path = Path(rest)
        if not path.is_absolute():
            path = Path(config_root) / path
        resolved.append(f"{prefix}{path}")
    return resolved


class DiscordChannelConfig(BaseModel):
    """lilla.yaml の `discord.channels:` に並べる 1 チャンネル分の登録エントリ。

    `name` は設定上の別名で、Discord 側の現在のチャンネル名と一致していなくてよい
    （リネームされても設定を追随させずに済む）。`channel_id` は既存の
    `approval_channel_id` などと同じ snowflake 文字列で、YAML では引用符で囲むこと。
    """

    model_config = ConfigDict(extra="ignore")

    name: str
    channel_id: str
    # メンションなしでも会話を始めてよいチャンネルかどうか。既定は `False` で、
    # 登録しただけでは受信条件は現行（メンション or DM）のまま変わらない。
    mention_optional: bool = False

    @field_validator("name", "channel_id")
    @classmethod
    def _strip_required_text(cls, value: str) -> str:
        """前後の空白を除いた値を返し、空になるものは起動時に落とす。

        名前解決は「前後空白を除いた完全一致（大文字小文字は区別する）」で行うため、
        突き合わせの基準を揃えるべく保持する値の側を正規化しておく。
        """
        stripped = value.strip()
        if not stripped:
            raise ValueError("discord.channels entries must have a non-empty name and channel_id")
        return stripped


class DiscordConfig(BaseModel):
    """lilla.yaml の `discord:` セクション（コア確定分）。"""

    # コア確定のセクション名は予約済みで、拡張がここへ型付きのフィールドを足すことは
    # できない（`compose_config()` が重複として落とす）。`extra="ignore"` は、利用側が
    # YAML に書いた未知のキーで起動が落ちないようにするためのもの。
    model_config = ConfigDict(extra="ignore")

    # リラはオーナー専用の個人アシスタントという前提であり、オーナー判定ができない
    # 状態（未設定）のまま動き続けること自体が思想と矛盾するため、デフォルト値を
    # 持たせず起動時に fail-fast させる。
    my_user_id: str
    # ERROR（`notify_error`）の送信先。未設定なら Discord へは送らない。
    error_channel_id: str | None = None
    # INFO / WARNING（`notify_info` / `notify_warning`）の送信先。未設定なら Discord へは
    # 送らず、`error_channel_id` へもフォールバックしない。
    info_channel_id: str | None = None
    approval_channel_id: str | None = None
    # 入口の作法を変えたいチャンネルの登録リスト。未設定・空リストなら受信動作は
    # 現行のまま（メンション or DM）で、会話履歴は登録の有無によらず全チャンネル
    # 横断のままにする。
    channels: list[DiscordChannelConfig] = []

    @model_validator(mode="after")
    def _validate_unique_channels(self) -> "DiscordConfig":
        """`discord.channels` の `name` / `channel_id` の重複を起動時に落とす。

        重複を許すと「どちらのエントリが効いているか」が並び順に依存して見えなく
        なるため、静かな先勝ちにせず fail-fast させる。
        """
        for label, values in (
            ("name", [entry.name for entry in self.channels]),
            ("channel_id", [entry.channel_id for entry in self.channels]),
        ):
            duplicates = sorted({value for value in values if values.count(value) > 1})
            if duplicates:
                raise ValueError(
                    f"discord.channels has duplicate {label}: {', '.join(duplicates)}"
                )
        return self

    def find_channel_by_id(self, channel_id: str | int) -> DiscordChannelConfig | None:
        """`channel_id` に一致する登録チャンネルを返す（無ければ `None`）。

        Discord 側の ID は int、設定側は snowflake 文字列で持つため、文字列へ
        揃えたうえで比較する。

        Args:
            channel_id: 探す Discord チャンネル ID（int / str のどちらでもよい）。

        Returns:
            一致した登録エントリ。登録が無ければ `None`。
        """
        key = str(channel_id).strip()
        for entry in self.channels:
            if entry.channel_id == key:
                return entry
        return None

    def find_channel_by_name(self, name: str) -> DiscordChannelConfig | None:
        """設定上の別名に一致する登録チャンネルを返す（無ければ `None`）。

        突き合わせは前後空白を除いた完全一致で、大文字小文字は区別する。

        Args:
            name: 探す登録チャンネルの `name`。

        Returns:
            一致した登録エントリ。登録が無ければ `None`。
        """
        key = name.strip()
        for entry in self.channels:
            if entry.name == key:
                return entry
        return None


class PathsConfig(BaseModel):
    """lilla.yaml の `paths:` セクション。"""

    # ツールの `.py` を探すルート。ロードを許す範囲は「このルート + 拡張の `tool_roots()`
    # + `config_root/tools`」から `loaders/tool_paths.py` が導き、別途のホワイトリスト設定
    # は持たない（旧 `allowed_tool_paths` は読まず、YAML にあっても無視する）。
    tool_root: Path = Path("/app/tools")


class MongodbConfig(BaseModel):
    """lilla.yaml の `mongodb:` セクション（接続 URI は `env` 側）。"""

    db_name: str = "lilla"


class ProxyConfig(BaseModel):
    """lilla.yaml の `proxy:` セクション。"""

    http: str | None = None
    https: str | None = None
    no_proxy: str | None = None

    def resolve_url(self) -> str | None:
        """実際に使うプロキシ URL を返す（https を優先し、無ければ http）。"""
        return self.https or self.http


class PromptConfig(BaseModel):
    """lilla.yaml の `prompt:` セクション（コア確定分）。"""

    # コア確定のセクション名は予約済みで、拡張がここへ型付きのフィールドを足すことは
    # できない（`compose_config()` が重複として落とす）。`extra="ignore"` は、利用側が
    # YAML に書いた未知のキーで起動が落ちないようにするためのもの。
    model_config = ConfigDict(extra="ignore")

    system: SourceSpec | None = None
    conversation: SourceSpec | None = None
    discord: SourceSpec | None = None


class BotConfig(BaseModel):
    """lilla.yaml の `bot:` セクション。"""

    # 履歴系（max_history_turns / conversation_ttl_hours）の正は `memory:` のため、
    # `bot:` に残っている名残キーは読まずに無視する。
    model_config = ConfigDict(extra="ignore")

    log_ttl_hours: dict[str, int] = {"debug": 72, "info": 240, "warning": 720, "error": 720}
    # Discord の画像添付として受け付ける最大サイズ（MB）。一般的なスマートフォンの
    # 撮影写真（2〜8MB 程度）は通らせつつ、巨大画像によるメモリ圧迫と LLM
    # リクエストの失敗を防ぐための既定値。
    max_image_attachment_size_mb: int = 8


class MemoryConfig(BaseModel):
    """lilla.yaml の `memory:` セクション。"""

    # LLM へ渡す会話履歴をさかのぼる件数の目安。件数制限が効くときは最も古い候補が
    # 属する時の開始（HH:00）以降をすべて含めるため、この件数を超えることがある。
    max_history_turns: int = 30
    conversation_ttl_hours: int = 72
    history_days: int = 2
    session_memory_ttl_hours: int = 3


#: 名前付きツールセットの名前に使える文字（半角英数字と `-` `_`。大文字小文字は区別する）。
TOOL_SET_NAME_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")


class ToolsConfig(BaseModel):
    """lilla.yaml の `tools:` セクション。

    `sets` は名前付きツールセット（セット名 → 要素の並び）。要素はツール YAML の stem か、
    別セットへの `$` + セット名の参照。予約名は `main` だけで、通常会話はこのセットを使う。
    `main` は必須で（ツール無しで動かすなら `main: []` と書く）、書かれていなければ起動時に
    落とす（黙ってツール無しにしない）。セット名の形式と `main` の有無だけをここで検証し、参照の展開・
    循環や未知のセット名・未ロードのツール名の検出は `loaders/llm_tool_loader.py` の
    `resolve_available_tools()` / `validate_tool_sets()` が行う。
    """

    sets: dict[str, list[str]] = {}

    @model_validator(mode="before")
    @classmethod
    def _reject_removed_keys(cls, data: Any) -> Any:
        """廃止した `main_available_tools` が残っていたら起動時に落とす。

        Parameters
        ----------
        data : Any
            `tools:` セクションの生の値

        Returns
        -------
        Any
            そのままの値

        Raises
        ------
        ValueError
            `main_available_tools` が書かれている場合
        """
        if isinstance(data, dict) and "main_available_tools" in data:
            raise ValueError(
                "tools.main_available_tools has been removed; "
                "move its entries to tools.sets.main"
            )
        return data

    @field_validator("sets", mode="before")
    @classmethod
    def _normalize_sets(cls, value: Any) -> Any:
        """`sets:` や各セットの値が空（None）のときを空として扱う。

        Parameters
        ----------
        value : Any
            `tools.sets` の生の値

        Returns
        -------
        Any
            None を空の dict / list に置き換えた値
        """
        if value is None:
            return {}
        if isinstance(value, dict):
            return {name: ([] if items is None else items) for name, items in value.items()}
        return value

    @field_validator("sets")
    @classmethod
    def _validate_set_names(cls, value: dict[str, list[str]]) -> dict[str, list[str]]:
        """セット名が半角英数字と `-` `_` だけでできていることを確かめる。

        Parameters
        ----------
        value : dict[str, list[str]]
            `tools.sets`

        Returns
        -------
        dict[str, list[str]]
            そのままの値

        Raises
        ------
        ValueError
            空文字や使えない文字（`$` など）を含むセット名がある場合
        """
        for name in value:
            if not TOOL_SET_NAME_PATTERN.fullmatch(name):
                raise ValueError(
                    f"Invalid tool set name {name!r}: use only ASCII letters, digits, '-' and '_'"
                )
        return value

    @model_validator(mode="after")
    def _require_main_set(self) -> "ToolsConfig":
        """`main` セットが書かれていることを確かめる（空のリストは許す）。

        Returns
        -------
        ToolsConfig
            そのままの値

        Raises
        ------
        ValueError
            `tools.sets.main` が無い場合
        """
        if "main" not in self.sets:
            raise ValueError(
                "tools.sets.main is required; list the tools for normal conversation, "
                "or write 'main: []' to run without tools"
            )
        return self


class MongodataCommandConfig(BaseModel):
    """lilla.yaml の `commands.mongodata:` セクション。"""

    allowed_collections: list[str] = []


class CommandsConfig(BaseModel):
    """lilla.yaml の `commands:` セクション。"""

    mongodata: MongodataCommandConfig = MongodataCommandConfig()


class DashboardConfig(BaseModel):
    """lilla.yaml の `dashboard:` セクション（観測用ダッシュボードの HTTP サーバー）。

    全フィールドに既定があるため、`lilla.yaml` に節そのものが無くてもよい
    （既定のまま `0.0.0.0:8765` で起動する）。
    """

    #: listen するアドレス。既定は全インターフェース（コンテナ運用が前提）。
    #: **このポートはパスワード認証つきの管理画面を開く。** パスワード未登録の
    #: 間は `POST /api/setup` に先に到達した者が管理者パスワードを決められる
    #: ブートストラップなので、公開ネットワークへ晒さないこと。同一ホストからしか
    #: 使わない運用では `127.0.0.1` に絞れる（`SECURITY.md` 参照）。
    host: str = "0.0.0.0"
    #: listen するポート。
    port: int = 8765
    #: ログインセッション Cookie に `Secure` 属性を付けるか。HTTPS / 前段の
    #: アクセス制御を前提とした安全側の既定。LAN 内で `http://<host>:8765` へ
    #: 直接アクセスする運用では `false` にしないと、ログインはできても Cookie が
    #: ブラウザから送信されずログイン状態を維持できない。
    cookie_secure: bool = True


class HttpConfig(BaseModel):
    """lilla.yaml の `http:` セクション（機械向けクライアントの共有 HTTP サーバー）。

    `handlers/http_server.py` が使う。全フィールドに既定があるため、`lilla.yaml` に
    節そのものが無くてもよい（既定のまま `0.0.0.0:8080` で起動する）。
    ダッシュボード（`dashboard:`）とは別のポート・別の認証（Bearer トークン）。
    """

    #: listen するアドレス。既定は全インターフェース（コンテナ運用が前提）。
    #: 公開ルート（`GET /` の生存確認と、拡張が `public` で申告したもの）以外は
    #: Bearer トークン必須だが、同一ホストからしか使わない運用では `127.0.0.1` に絞れる。
    host: str = "0.0.0.0"
    #: listen するポート。
    port: int = 8080
    #: CORS を許可するオリジン。空なら CORS ヘッダーを一切付けない。`"*"` を含めると
    #: 全オリジンを許可する。
    cors_allowed_origins: list[str] = []


class SchedulerConfig(BaseModel):
    """lilla.yaml の `scheduler:` セクション（内部の定期スケジューラ全体のスイッチ）。

    `enabled: false` にすると APScheduler による定期起動だけを始めない。タスクのロード・
    共有 HTTP サーバー（`GET /api/tasks` と `POST /api/runtask`）・`!runtask` は
    止めないため、時刻の管理を外部のスケジューラへ任せられる。起動時にだけ読み、
    変更は再起動後に効く。節ごと省略でき、既定は `true`（従来どおり）。
    """

    #: 内部の定期スケジューラを起動するか。`"false"` のような文字列や数値は受け付けない。
    enabled: StrictBool = True


class ExtensionsConfig(BaseModel):
    """lilla.yaml の `extensions:` セクション（拡張が申告した節の置き場）。

    コア単体ではフィールドを 1 つも持たず、`compose_config()` が拡張の
    `config_model()` の申告をこのモデルのサブクラスへ足す（キーは各拡張の `name` から
    導いた節名。`extension_section_name()`）。拡張の節をコア確定の
    トップレベル節と別の名前空間に置くことで、コアが後から節を確定しても拡張側の
    名前と衝突しない。読み出しは `get_config().extensions.<節名>`（型付きなら
    `get_section()`）。

    コア確定の他の節と違い、未知のキーは無視せず起動時に落とす。ロードしていない
    拡張の節（拡張を外したあとの払い残し）を黙って残さないため。
    """

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="before")
    @classmethod
    def _treat_null_as_empty(cls, data: Any) -> Any:
        """`extensions:` だけ書いて中身が空（YAML の `null`）の場合を空の節として扱う。"""
        return {} if data is None else data

    @model_validator(mode="before")
    @classmethod
    def _reject_dashboard_managed_keys(cls, data: Any) -> Any:
        """画面管理の設定（`Extension.settings_model()`）の項目が YAML に書かれていたら落とす。

        1 つの項目の担当は YAML か画面のどちらか一方だけで、YAML に残った旧い値を
        黙って捨てたり優先したりしない。移行先（ダッシュボードの Extensions 画面）を
        示して起動時に落とす。拡張の登録内容は `core/extension.py` が持つため、
        循環 import を避けて遅延 import する。
        """
        if not isinstance(data, dict):
            return data
        from lilla_core.core.extension import get_settings_models

        found: list[str] = []
        for ext_name, model in get_settings_models().items():
            section = extension_section_name(ext_name)
            values = data.get(section)
            if not isinstance(values, dict):
                continue
            found.extend(
                f"extensions.{section}.{key}" for key in values if key in model.model_fields
            )
        if found:
            raise ValueError(
                "These settings are managed in the dashboard (Extensions page, stored in "
                "'extension_settings') and must be removed from lilla.yaml: "
                + ", ".join(sorted(found))
            )
        return data


class UiConfig(BaseModel):
    """lilla.yaml の `ui:` セクション。

    Discord に見せる文言のロケールと、アプリが「人間側の今日 / いま」として
    扱うタイムゾーンを決める。

    ロケールはカタログ（`lilla_core/locales/{locale}.yaml`）に無い名前を指定しても
    起動は落とさず、`lilla_core.ui.messages.t()` が既定ロケールへフォールバックする。

    タイムゾーンは IANA 名（`Asia/Tokyo` など）の文字列、または未指定。未指定なら
    実行環境の OS のローカルタイムゾーンに従う。ロケールと異なり、受け付けられない
    名前や空文字はフォールバックせず起動時に失敗する（気付かないまま日付が
    ずれた状態で動き続けるのを防ぐため）。
    """

    locale: str = "ja"
    timezone: str | None = None

    @field_validator("timezone")
    @classmethod
    def _validate_timezone(cls, value: str | None) -> str | None:
        """`ui.timezone` が IANA タイムゾーン名として解決できることを検証する。

        `None`（キーなし / YAML の `null`）はそのまま通し、OS のローカル
        タイムゾーンを使う意味になる。空文字や `ZoneInfo` が受け付けない名前は
        `ValueError` を送出して起動時に失敗させる。
        """
        if value is None:
            return None
        if not value.strip():
            raise ValueError("ui.timezone must not be empty; omit the key to follow the OS timezone")
        try:
            ZoneInfo(value)
        except Exception as e:
            raise ValueError(f"ui.timezone is not a valid IANA timezone name: {value!r}") from e
        return value


# `llm.providers` のキーに使えない名前。`!model reset` が上書きの解除に使うため、
# 同名のプロバイダーがあると切り替えと解除の区別が付かなくなる。
RESERVED_LLM_PROVIDER_NAMES: frozenset[str] = frozenset({"reset"})

# `llm.response_prefix_strip_patterns` を省略（または null）したときの既定。
# 履歴読み込み時にシステムが付ける `[Apr 28 11:22] ` 形式と、モデルが自発的に付けがちな
# `[19:14] ` 形式。先頭限定でマッチさせるのはコード側（`services/message_splitter.py`）。
DEFAULT_RESPONSE_PREFIX_STRIP_PATTERNS: tuple[str, ...] = (
    r"\[(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) \d{1,2} \d{2}:\d{2}\]\s*",
    r"\[\d{1,2}:\d{2}\]\s*",
)


#: `llm.usage_log.retention_days` の既定値（日）
DEFAULT_LLM_USAGE_RETENTION_DAYS = 90


class LlmUsageLogConfig(BaseModel):
    """lilla.yaml の `llm.usage_log:` セクション（LLM のトークン使用量の記録）。

    全項目に既定があり、節そのものを省略すると記録は有効・保持 90 日になる。
    """

    # 使用量を `llm_usage` コレクションへ記録するか
    enabled: bool = True
    # 記録の保持日数。各記録の `expire_at` に反映し、TTL インデックスが消す
    retention_days: int = Field(default=DEFAULT_LLM_USAGE_RETENTION_DAYS, ge=1)


class LlmConfig(BaseModel):
    """lilla.yaml の `llm:` セクション。"""

    default: str = "ollama-gemma3"
    providers: dict[str, LlmProviderConfig] = {}
    max_tool_call_iterations: int = 10
    # ツール呼び出しの往復が上限に達したときの扱い（`services/tool_loop.py`）。
    # `summarize` はツールなしで 1 回だけ LLM を呼んでここまでの結果をまとめさせ、
    # `message` は固定文言（`conversation.tool_call_limit` など）だけを返す
    on_tool_call_limit: Literal["summarize", "message"] = "summarize"
    # トークン使用量の記録（`services/llm_usage.py`）
    usage_log: LlmUsageLogConfig = Field(default_factory=LlmUsageLogConfig)
    # LLM へ送る直前の拒否リスト（JSON の文字列配列）の絶対パス。未指定なら検査しない。
    # 実体は `core/llm_send_guard.py` が読む。
    send_blocklist_path: str | None = None
    # LLM 応答を分割した各ブロックの先頭から順に除去する正規表現。空リストなら除去しない。
    response_prefix_strip_patterns: list[str] = Field(
        default_factory=lambda: list(DEFAULT_RESPONSE_PREFIX_STRIP_PATTERNS)
    )

    @field_validator("usage_log", mode="before")
    @classmethod
    def _default_usage_log(cls, value: Any) -> Any:
        """`usage_log:` とキーだけ書いて値が空（null）の場合も、省略と同じく既定にする。"""
        if value is None:
            return {}
        return value

    @field_validator("response_prefix_strip_patterns", mode="before")
    @classmethod
    def _default_response_prefix_strip_patterns(cls, value: Any) -> Any:
        """キーだけ書いて値が空（null）の場合も、省略と同じく既定のパターンにする。"""
        if value is None:
            return list(DEFAULT_RESPONSE_PREFIX_STRIP_PATTERNS)
        return value

    @field_validator("response_prefix_strip_patterns")
    @classmethod
    def _validate_response_prefix_strip_patterns(cls, value: list[str]) -> list[str]:
        """各パターンが正規表現としてコンパイルできることを起動時に検証する。"""
        for index, pattern in enumerate(value):
            try:
                re.compile(pattern)
            except re.error as exc:
                raise ValueError(
                    f"llm.response_prefix_strip_patterns[{index}] is not a valid regular expression: {exc}"
                ) from exc
        return value

    @field_validator("send_blocklist_path")
    @classmethod
    def _validate_send_blocklist_path(cls, value: str | None) -> str | None:
        """`send_blocklist_path` が絶対パスであることを検証する。

        リストは `CONFIG_ROOT` の外に置く前提のため、資源パスの書き方
        （`file:` / `dir:` 接頭・`${config_root}` 展開・相対パス）は流用せず拒否する。
        """
        if value is None:
            return None
        if value.startswith(("file:", "dir:")) or "${" in value:
            raise ValueError(
                "llm.send_blocklist_path must be a plain absolute path "
                "(file:, dir: and ${...} expansion are not supported)"
            )
        if not Path(value).is_absolute():
            raise ValueError("llm.send_blocklist_path must be an absolute path")
        return value

    @model_validator(mode="after")
    def _validate_default_provider_exists(self) -> "LlmConfig":
        """`default` が `providers` のキーに存在すること、resolver の `fallback` と
        具体プロバイダーの `final_reply_provider` が台帳にある具体プロバイダー
        （resolver 以外）を指すことを検証する。

        `llm:` セクション自体を省略した場合もクラスデフォルト
        （`default="ollama-gemma3"`, `providers={}`）に対してこの検証が走り、
        意図どおり起動時に `ValidationError` となる。
        `!model` のサブコマンドと衝突する予約名（`RESERVED_LLM_PROVIDER_NAMES`）を
        `providers` のキーに使った場合も、コマンド実行時ではなく起動時に落とす。
        """
        reserved = sorted(RESERVED_LLM_PROVIDER_NAMES.intersection(self.providers))
        if reserved:
            raise ValueError(
                f"llm.providers must not use reserved name(s): {', '.join(reserved)} "
                "(reserved by the !model command)"
            )
        if self.default not in self.providers:
            available = ", ".join(sorted(self.providers)) or "(none)"
            raise ValueError(
                f"llm.default '{self.default}' is not defined in llm.providers. "
                f"Available providers: {available}"
            )
        for name, provider in self.providers.items():
            if provider.type != "resolver":
                if provider.final_reply_provider is None:
                    continue
                target = self.providers.get(provider.final_reply_provider)
                if target is None:
                    raise ValueError(
                        f"llm.providers.{name}.final_reply_provider "
                        f"'{provider.final_reply_provider}' is not defined in llm.providers"
                    )
                if target.type == "resolver":
                    raise ValueError(
                        f"llm.providers.{name}.final_reply_provider "
                        f"'{provider.final_reply_provider}' must be a concrete provider, not a resolver"
                    )
                continue
            target = self.providers.get(provider.fallback)
            if target is None:
                raise ValueError(
                    f"llm.providers.{name}.fallback '{provider.fallback}' is not defined in llm.providers"
                )
            if target.type == "resolver":
                raise ValueError(
                    f"llm.providers.{name}.fallback '{provider.fallback}' must be a concrete provider, "
                    "not a resolver"
                )
        return self


def resolve_llm_resolver_script_path(spec: str, config_root: str | Path) -> Path:
    """resolver 型プロバイダーの `script` を実ファイルパスへ解決する。

    書き方は資源パスの解決（`utils/resource_loader.py`）に合わせ、`${config_root}` を
    展開し、`file:` 接頭は付けても付けなくてもよい。スクリプトは単一ファイルなので
    `dir:` は受け付けない。相対パスは `config_root` 基準で解決する。

    `CONFIG_ROOT` は拡張モジュールと同じ信頼レベル（`SECURITY.md`）のため、解決後の
    パスが `config_root` の外を指す場合（`..` や外を指すシンボリックリンク）は落とす。

    Args:
        spec: `lilla.yaml` に書かれた `script` の値。
        config_root: `${config_root}` 展開と相対パスの基準に使うディレクトリ。

    Returns:
        シンボリックリンクを解決した絶対パス（存在確認はしない）。

    Raises:
        ValueError: `dir:` 指定、または `config_root` の外を指す場合。
    """
    root = Path(config_root).resolve()
    expanded = spec.replace("${config_root}", str(config_root)).strip()
    if expanded.startswith("dir:"):
        raise ValueError(f"llm resolver script must be a single file, not dir: {spec!r}")
    if expanded.startswith("file:"):
        expanded = expanded[len("file:"):]
    path = Path(expanded)
    if not path.is_absolute():
        path = root / path
    resolved = path.resolve()
    if not resolved.is_relative_to(root):
        raise ValueError(
            f"llm resolver script must be under CONFIG_ROOT ({root}): {spec!r}"
        )
    return resolved


class EnvConfig(BaseModel):
    """`.env` / OS 環境変数から読み込むコア設定（`cfg.env`）。"""

    discord_token: str
    mongodb_uri: str = "mongodb://localhost:27017"
    config_root: Path = Path("/app/config")
    http_proxy_user: str | None = None
    http_proxy_pass: str | None = None


class YamlConfigSettingsSource(PydanticBaseSettingsSource):
    """lilla.yaml をネスト構造のまま読み込むカスタム設定ソース。"""

    def __init__(self, settings_cls: type[BaseSettings], yaml_file: Path) -> None:
        super().__init__(settings_cls)
        self._yaml_file = yaml_file
        self._data: dict[str, Any] = self._load()

    def _load(self) -> dict[str, Any]:
        """YAML ファイルを読み込み、セクション名をキーとした辞書をそのまま返す。"""
        if not self._yaml_file.exists():
            return {}
        with open(self._yaml_file, "r", encoding="utf-8") as f:
            raw = yaml.safe_load(f) or {}
        # `env:` は `.env` / OS 環境変数専用のセクションであり、YAML からは
        # 読み込まない（秘匿情報が構造設定側へ紛れ込むのを防ぐ）。
        if "env" in raw:
            logger.warning(
                "Not loading the `env:` section from lilla.yaml (use .env / environment variables instead): %s",
                self._yaml_file,
            )
            raw = {k: v for k, v in raw.items() if k != "env"}
        return raw

    def get_field_value(self, field: Any, field_name: str) -> tuple[Any, str, bool]:
        """指定フィールドの値を返す。"""
        return self._data.get(field_name), field_name, False

    def __call__(self) -> dict[str, Any]:
        """YAML から読み込んだ設定値をすべて返す。"""
        return self._data


#: 拡張が `env_fields()` で申告した秘匿フィールドの「フィールド名 -> OS 環境変数名」。
#: `compose_config()` が起動時に書き換え、`EnvConfigSettingsSource` がコア確定の
#: `_VAR_NAMES` へ重ねて読む。合成した `AppConfig` のクラス属性として持たせない
#: のは、pydantic のモデル本体に置いたアンダースコア始まりの属性がプライベート属性
#: として扱われ、`settings_customise_sources()` から素直に読めないため。
_extra_env_var_names: dict[str, str] = {}


class EnvConfigSettingsSource(PydanticBaseSettingsSource):
    """`.env` / OS 環境変数から `env` セクションを組み立てるカスタム設定ソース。

    OS 変数名は従来のまま（`DISCORD_TOKEN` など）で、`ENV__` プレフィックスは
    使わない。ここに列挙した変数と、拡張が `env_fields()` で申告した変数だけが
    `cfg.env` に流れ、YAML 由来の項目を環境変数で上書きする経路は持たない。
    """

    _VAR_NAMES = {
        "discord_token": "DISCORD_TOKEN",
        "mongodb_uri": "MONGODB_URI",
        "config_root": "CONFIG_ROOT",
        "http_proxy_user": "HTTP_PROXY_USER",
        "http_proxy_pass": "HTTP_PROXY_PASS",
    }

    def __init__(self, settings_cls: type[BaseSettings], env_file: Any) -> None:
        super().__init__(settings_cls)
        self._data: dict[str, Any] = self._load(env_file)

    def _resolve_var_names(self) -> dict[str, str]:
        """このソースが読む「フィールド名 -> OS 環境変数名」を返す。

        コア確定の `_VAR_NAMES` に、拡張が申告して `compose_config()` が登録した
        分（`_extra_env_var_names`）を重ねる。名前の衝突はロード時に fail-fast
        済みのため、ここでの上書きは起きない。
        """
        return {**self._VAR_NAMES, **_extra_env_var_names}

    def _load(self, env_file: Any) -> dict[str, Any]:
        """OS 環境変数（優先）と `.env` から `{"env": {...}}` を組み立てる。"""
        file_values: dict[str, str | None] = {}
        if env_file and Path(env_file).is_file():
            file_values = dotenv_values(env_file, encoding="utf-8")

        values: dict[str, Any] = {}
        for field_name, var_name in self._resolve_var_names().items():
            raw = os.environ.get(var_name, file_values.get(var_name))
            if raw is not None:
                values[field_name] = raw
        return {"env": values} if values else {}

    def get_field_value(self, field: Any, field_name: str) -> tuple[Any, str, bool]:
        """指定フィールドの値を返す。"""
        return self._data.get(field_name), field_name, False

    def __call__(self) -> dict[str, Any]:
        """環境変数から読み込んだ `env` セクションを返す。"""
        return self._data


class AppConfig(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- `.env` / OS 環境変数から読み込む設定 ---
    env: EnvConfig

    # --- lilla.yaml から読み込む構造設定 ---
    # 読み込む拡張モジュールの import パス（短縮名も可）。実際の読み込みは合成より前に
    # `core/extension.py` の `load_extensions()` が lilla.yaml から直接読んで行い、
    # ここでは型の検証と、合成後の設定から一覧を読めるようにするために持つ。
    extension_modules: list[str] = Field(default_factory=list)
    discord: DiscordConfig
    paths: PathsConfig = PathsConfig()
    mongodb: MongodbConfig = MongodbConfig()
    proxy: ProxyConfig = ProxyConfig()
    prompt: PromptConfig = PromptConfig()
    bot: BotConfig = BotConfig()
    memory: MemoryConfig = MemoryConfig()
    tools: ToolsConfig
    commands: CommandsConfig = CommandsConfig()
    dashboard: DashboardConfig = DashboardConfig()
    http: HttpConfig = HttpConfig()
    scheduler: SchedulerConfig = SchedulerConfig()
    # `LlmConfig()` を直接デフォルト値にすると、クラス定義（モジュール import）の
    # 時点で即座にインスタンス化・検証されてしまい、YAML の内容に関わらず
    # import だけで落ちる。`default_factory` で AppConfig 構築時まで遅延させる。
    llm: LlmConfig = Field(default_factory=LlmConfig)
    ui: UiConfig = UiConfig()
    # 拡張が申告した節の置き場。中身は `compose_config()` が合成する（拡張 0 個なら空）。
    extensions: ExtensionsConfig = Field(default_factory=ExtensionsConfig)

    @field_validator("extension_modules")
    @classmethod
    def _check_extension_modules(cls, value: list[str]) -> list[str]:
        """空・空白だけの import パスを落とし、前後の空白を取り除く。"""
        if any(not item.strip() for item in value):
            raise ValueError("extension_modules must not contain empty strings")
        return [item.strip() for item in value]

    @model_validator(mode="before")
    @classmethod
    def _reject_extension_sections_at_top_level(cls, data: Any) -> Any:
        """拡張が申告した節がトップレベルに書かれていたら起動時に落とす。

        トップレベルの未知キーは `extra="ignore"` で黙って捨てられるため、
        `extensions:` の下へ移し忘れた節は、全フィールドに既定値があるモデルだと
        既定値のまま気付かれずに起動してしまう。合成済みモデル（`cls`）が持つ
        拡張の節名と突き合わせて検出する。コア確定の節と同名の拡張節は
        トップレベル側がコアのものなので対象外。
        """
        if not isinstance(data, dict):
            return data
        extension_sections = cls.model_fields["extensions"].annotation.model_fields
        misplaced = sorted(
            key
            for key in data
            if key in extension_sections and key not in AppConfig.model_fields
        )
        if misplaced:
            raise ValueError(
                "Extension config sections must be placed under 'extensions:' in lilla.yaml, "
                f"but found at the top level: {', '.join(misplaced)}"
            )
        return data

    @model_validator(mode="after")
    def _validate_llm_resolver_scripts(self) -> "AppConfig":
        """resolver 型プロバイダーの `script` が `CONFIG_ROOT` 配下の実在ファイルか検証する。

        `resolve` 関数の有無（モジュールの import が要る）はここでは見ず、起動時に
        `services/llm_resolver.py` の `validate_llm_resolvers()` が確かめる。
        """
        for name, provider in self.llm.providers.items():
            if provider.type != "resolver":
                continue
            try:
                path = resolve_llm_resolver_script_path(provider.script, self.env.config_root)
            except ValueError as e:
                raise ValueError(f"llm.providers.{name}.script: {e}") from e
            if not path.is_file():
                raise ValueError(f"llm.providers.{name}.script does not exist: {path}")
        return self

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        """設定ソースの優先順位を定義する（高い順）: init > env > yaml > file_secret。

        YAML ファイルの場所（`CONFIG_ROOT`）は `EnvConfigSettingsSource` が
        OS 環境変数 / `.env` から解決した結果（`env.config_root`）と揃える。
        ここで `AppConfig()` や `get_config()` を呼び出すと循環するため、
        `EnvConfigSettingsSource` を先に 1 つ組み立て、その結果だけを使って
        YAML パスを決めたうえで、同じインスタンスをソース列に載せる。
        """
        env_settings_source = EnvConfigSettingsSource(settings_cls, cls.model_config.get("env_file"))
        config_root = Path(env_settings_source().get("env", {}).get("config_root", "/app/config"))
        yaml_file = config_root / "lilla.yaml"
        return (
            init_settings,
            env_settings_source,
            YamlConfigSettingsSource(settings_cls, yaml_file),
            file_secret_settings,
        )

    async def _load_prompt(self, override: SourceSpec | None, subdir: str) -> str:
        """プロンプトを読み込む共通処理。

        override（各 prompt 設定）が指定されていればそのパスを使用し、未設定の
        場合は {config_root}/prompt/{subdir} を既定パスとして使用する。いずれも
        load_text_resources に委譲するため、${config_root} の置換・`$notes` の読み込み、
        ディレクトリ・ファイルが存在しない場合に空文字列を返す挙動は同ユーティリティに従う。
        読み込んだ本文は Jinja2 テンプレートとして展開する（`current_hour` などの共通の
        変数。失敗したら WARNING を出して読み込んだままの本文を返す）。
        """
        from lilla_core.services.prompt_template import render_or_raw

        src = override or f"dir:{self.env.config_root}/prompt/{subdir}"
        return await render_or_raw(await load_text_resources(src), f"prompt.{subdir}")

    async def load_system_prompt(self) -> str:
        """システムプロンプトを読み込んで返す（呼ぶたびに読み直す）。

        prompt.system が設定されている場合はそのパスを使用し、${config_root} を
        env.config_root の値で置換する。未設定の場合は {config_root}/prompt/system を使用する。
        """
        return await self._load_prompt(self.prompt.system, "system")

    async def load_conversation_prompt(self) -> str:
        """会話プロンプトを読み込んで返す（呼ぶたびに読み直す）。

        prompt.conversation が設定されている場合はそのパスを使用し、${config_root} を
        env.config_root の値で置換する。未設定の場合は {config_root}/prompt/conversation を使用する。
        ディレクトリが存在しない・ファイルが存在しない場合は空文字列を返す（load_text_resources の既存動作）。
        """
        return await self._load_prompt(self.prompt.conversation, "conversation")

    async def load_discord_client_prompt(self) -> str:
        """Discord クライアント固有のプロンプトを読み込んで返す（呼ぶたびに読み直す）。

        prompt.discord が設定されている場合はそのパスを使用し、${config_root} を
        env.config_root の値で置換する。未設定の場合は {config_root}/prompt/discord を使用する。
        ディレクトリが存在しない・ファイルが存在しない場合は空文字列を返す。
        """
        return await self._load_prompt(self.prompt.discord, "discord")

    def get_llm_provider(self, name: str | None = None) -> LlmProviderConfig:
        """LLMプロバイダー設定を取得する。

        name=None の場合は llm.default で指定したプロバイダーを返す。
        存在しない名前の場合は ValueError を raise する。
        """
        provider_name = name or self.llm.default
        if provider_name not in self.llm.providers:
            raise ValueError(f"LLM provider '{provider_name}' does not exist in the configuration")
        return self.llm.providers[provider_name]


_config_instance: AppConfig | None = None


def set_config(instance: AppConfig) -> None:
    """アプリ全体で共有する設定インスタンスを差し込む。

    通常は `load_extensions()` が `compose_config()` の結果をこの関数で据える。
    拡張モジュールが import 副作用として自前のサブクラスを差し込んでも、
    そのあとの合成結果で上書きされるため、設定の差分は `Extension.config_model()`
    / `Extension.env_fields()` から出すこと。テスト用途では上書き可
    （`_config_instance` の直接リセットも可）。
    """
    global _config_instance
    _config_instance = instance


class _UncomposedExtensionsConfig(ExtensionsConfig):
    """合成を経ずに組んだ設定（`_default_config()`）の `extensions:` 節。

    どの拡張が載るかを知らないまま組むため、`extensions:` の下の中身は検証せずに
    捨てる（`ExtensionsConfig` の未知キー検査は、申告を突き合わせる合成時だけ）。
    """

    model_config = ConfigDict(extra="ignore")


class _UncomposedAppConfig(AppConfig):
    """`load_extensions()` を経ずに `get_config()` が組む設定。

    運用スクリプトなど拡張をロードしないプロセスでも、`extensions:` を書いた
    `lilla.yaml` からコア確定の節を読めるようにする。拡張の節は読めない。
    """

    extensions: _UncomposedExtensionsConfig = Field(
        default_factory=_UncomposedExtensionsConfig
    )


@lru_cache(maxsize=1)
def _default_config() -> AppConfig:
    """`set_config()` が一度も呼ばれなかった場合、合成前の設定を組み立てて返す。

    `load_extensions()` を経ていない（＝どの拡張が載るか分からない）ため、
    `extensions:` の下の中身は検証せず空として扱う。起動時の検証（未知キーで
    落とす）は `compose_config()` の結果にだけ掛かる。
    """
    return _UncomposedAppConfig()


def get_config() -> AppConfig:
    """アプリ全体で共有する設定インスタンスを返す。

    NOTE: この関数はモジュールレベル（import 時に実行される場所）ではなく、
    必ず呼び出されるタイミング（関数内）で呼ぶこと。モジュールレベルで
    `cfg = get_config()` のように書くと、その時点のインスタンスを固定して
    しまい、後から `set_config()` されても反映されなくなる。

    型ヒント上は `AppConfig` を返すが、実体は `compose_config()` が組んだ
    サブクラスのインスタンスで、拡張が申告したセクションは `extensions` の下に
    属性として持つ（`get_config().extensions.<節名>`。ダックタイピング）。
    拡張のセクションを静的な型付きで読みたい場合は `get_section()` を使う。
    """
    if _config_instance is not None:
        return _config_instance
    return _default_config()


_SectionT = TypeVar("_SectionT", bound=BaseModel)


def extension_section_name(extension_name: str) -> str:
    """拡張の `name` から、その拡張の `extensions:` 下の節名を導く。

    ハイフンをアンダースコアに置き換えるだけ（`google-oauth` → `google_oauth`。
    ハイフンを含まない名前はそのまま）。拡張は節名を自分では申告しない。
    すでに節名の形（アンダースコア区切り）の文字列を渡しても同じ値を返す。
    """
    return extension_name.replace("-", "_")


def get_section(name: str, model: type[_SectionT], config: AppConfig | None = None) -> _SectionT:
    """合成済み設定の `extensions:` から拡張のセクションを取り出し、申告したモデルの型で返す。

    拡張が `Extension.config_model()` で申告したセクションは
    `get_config().extensions.<節名>` で読めるが、`get_config()` の戻り値の型は
    `AppConfig` のため静的には見えない。本関数は拡張の `name`（または節名）と
    モデルを受け取り、実際の値がそのモデルのインスタンスであることを検証したうえで
    型付きで返す（`get_section("google-oauth", GoogleConfig).client_id`）。

    探すのは `extensions:` の下だけで、コア確定のトップレベル節（`ui` など）は
    対象外。コアの節は `AppConfig` に型付きで定義済みのため `get_config().ui` で読む
    （拡張がコアと同名の節を申告できるため、両方を探すと名前が 2 か所を指しうる）。

    Args:
        name: 拡張の `name`（`google-oauth`）。`extension_section_name()` で節名へ
            直すので、節名（`google_oauth`）をそのまま渡してもよい。
        model: そのセクションのモデルクラス。
        config: 読み出す設定。`None` なら `get_config()`。

    Returns:
        `model` のインスタンス。

    Raises:
        ValueError: セクションが `extensions:` に存在しない（申告漏れ・名前違い）、
            または実際の値が `model` のインスタンスでない場合。
    """
    cfg = config if config is not None else get_config()
    section = extension_section_name(name)
    extensions = cfg.extensions
    if section not in type(extensions).model_fields:
        raise ValueError(
            f"Config section 'extensions.{section}' is not declared "
            "(declare it via Extension.config_model() or check the name)"
        )
    value = getattr(extensions, section)
    if not isinstance(value, model):
        raise ValueError(
            f"Config section 'extensions.{section}' is a {type(value).__name__}, "
            f"not {model.__name__}"
        )
    return value


def core_config_section_names() -> frozenset[str]:
    """コアが確定済みの YAML トップレベル節名（`AppConfig` のフィールド名）を返す。

    `env` と `extensions` も含む。拡張の節は `extensions:` の下に置かれるため、
    拡張が同じ名前の節を申告しても衝突しない。
    """
    return frozenset(AppConfig.model_fields)


def core_env_field_names() -> frozenset[str]:
    """コアが確定済みの `EnvConfig` フィールド名を返す。

    拡張が提供する秘匿フィールド名の検査に使う。
    """
    return frozenset(EnvConfig.model_fields)


def _validate_identifier(name: str, label: str) -> None:
    """合成に使う名前が Python の識別子として妥当であることを検証する。

    アンダースコア始まりを弾くのは、pydantic がモデル本体のアンダースコア始まりの
    属性をプライベート属性として扱い、フィールドにならないため。

    Raises:
        ValueError: 識別子でない、またはアンダースコアで始まる場合。
    """
    if not name.isidentifier() or name.startswith("_"):
        raise ValueError(
            f"Invalid {label} name: {name!r} "
            "(must be a valid Python identifier not starting with '_')"
        )


def _section_field(model: type[BaseModel]) -> tuple[type[BaseModel], Any]:
    """YAML セクション 1 つ分のフィールド定義（型, デフォルト）を組み立てる。

    セクションモデルの全フィールドにデフォルトがあれば、そのセクションは
    `lilla.yaml` に無くてもよい（`default_factory` で空のモデルを組む）。必須
    フィールドを 1 つでも持つ場合はセクション自体を必須にして、YAML に無ければ
    起動時に落とす。「必須項目のあるセクションを書き忘れたまま起動する」ことを
    防ぐための既定で、必須かどうかを拡張が個別に申告する経路は持たない。
    """
    if any(field.is_required() for field in model.model_fields.values()):
        return (model, ...)
    return (model, Field(default_factory=model))


def compose_config(
    config_models: dict[str, type[BaseModel]],
    env_fields: dict[str, str],
) -> AppConfig:
    """拡張が申告した差分を `AppConfig` へ合成し、組み立てたインスタンスを返す。

    `core/extension.py` の `load_extensions()` が、拡張の貢献をマージして
    衝突を検証したあとに一度だけ呼ぶ。`extension.py` が pydantic の組み立て
    詳細を知らずに済むよう、合成そのものはこのモジュールに閉じている。

    合成されるのは次の 2 つ。

    - YAML セクション: `ExtensionsConfig` を基盤に `pydantic.create_model` で追加し、
      それを `AppConfig` の `extensions` フィールドの型に据える（トップレベルには
      足さない）。セクションが必須かどうかは `_section_field()` がモデルから導出し、
      必須のセクションが 1 つでもあれば `extensions:` 自体も必須になる
    - 秘匿フィールド: `EnvConfig` へ同様に追加し、OS 変数名のマッピング
      （`_extra_env_var_names`）も合わせて延ばす。型は常に `str | None`
      （既定値 `None`）で、必須フィールドや非文字列は表現できない

    Args:
        config_models: `extensions:` 下の節名 -> セクションモデル（`load_extensions()` は
            `extension.get_config_models()` の、各拡張の `name` から導いた節名を渡す）。
        env_fields: `EnvConfig` に足すフィールド名 -> OS 環境変数名。

    Returns:
        合成済みモデルのインスタンス。どちらの申告も空なら素の `AppConfig`。

    Raises:
        ValueError: セクション名・フィールド名が識別子として妥当でない場合。
        pydantic.ValidationError: 合成後のモデルで設定の検証に失敗した場合。
    """
    for name in config_models:
        _validate_identifier(name, "config section")
    for name in env_fields:
        _validate_identifier(name, "env field")

    # モデルの構築より先に登録する。`EnvConfigSettingsSource` はインスタンス化
    # （＝設定ソースが走るタイミング）にこのレジストリを読むため。
    _extra_env_var_names.clear()
    _extra_env_var_names.update(env_fields)
    # 拡張の import 中に `get_config()` が踏まれていると、合成前の素の
    # `AppConfig` がキャッシュに残り続けるため捨てる。
    _default_config.cache_clear()

    if not config_models and not env_fields:
        return AppConfig()

    env_model: type[EnvConfig] = EnvConfig
    if env_fields:
        env_model = create_model(
            "ComposedEnvConfig",
            __base__=EnvConfig,
            **{name: (str | None, None) for name in env_fields},
        )

    field_definitions: dict[str, Any] = {"env": (env_model, ...)}
    if config_models:
        extensions_model = create_model(
            "ComposedExtensionsConfig",
            __base__=ExtensionsConfig,
            **{section: _section_field(model) for section, model in config_models.items()},
        )
        field_definitions["extensions"] = _section_field(extensions_model)

    composed = create_model("ComposedAppConfig", __base__=AppConfig, **field_definitions)
    return composed()
