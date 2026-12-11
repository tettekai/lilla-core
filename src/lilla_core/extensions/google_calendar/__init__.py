"""Google Calendar の設定・クライアント・LLM ツールをまとめた拡張（公式拡張パックの 1 つ）。

`${CONFIG_ROOT}/extensions/google-calendar/extension.yaml` と
`${CONFIG_ROOT}/extensions/google-oauth/extension.yaml`（`GoogleOAuthClient` の提供元）を置いて読み込む
（コアが `requires` を見て `google-oauth` を先にロードする）。OAuth2 のトークン処理と `extensions.google_oauth` は `google-oauth` 拡張の
担当で、この拡張が申告するのはカレンダー固有の `extensions.google_calendar`
（取得・作成対象のカレンダー一覧。節名はコアが `name` から導く）だけになる。

この拡張が持つもの:
- `extensions.google_calendar` セクションのモデル（`GoogleCalendarConfig` /
  `CalendarEntryConfig`）とその申告
- Calendar API クライアント（`client.py`）
- 取得・作成の LLM ツール（`tools/`。`tool_roots()` でコアの探索ルートへ足す）

タイムゾーンはコア確定の `ui.timezone` をそのまま使い、この拡張は TZ 設定を
持たない。ツール YAML（`llm_google_calendar_get.yaml` / `llm_google_calendar_create.yaml`）は
利用者側の `${CONFIG_ROOT}/tools` にあるものをそのまま使うため、`tool_config_roots()`
での同梱はしない。

モジュールの import 時に `extension` インスタンスを生成するため、ここでは
サブモジュール（`client`）を import しない（`google-oauth` と同じ切り方）。
"""
from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel

from lilla_core.core.extension import Extension


class CalendarEntryConfig(BaseModel):
    """extension.yaml の `config.calendars` の各要素（`cfg.extensions.google_calendar.calendars`）（書き込み先カレンダーの申告）。"""

    id: str
    friendly_name: str


class GoogleCalendarConfig(BaseModel):
    """extension.yaml の `config`（`cfg.extensions.google_calendar`）。

    OAuth2 クライアントの設定（`extensions.google_oauth`）は `google_oauth` 拡張が申告するため、
    こちらは Calendar 固有の設定だけを持つ。
    """

    #: 予定の取得・作成対象カレンダーの正。イベント作成は id への書き込みをここに
    #: 登録済みのものに限定し、任意の calendar_id への書き込みを許可しない。
    calendars: list[CalendarEntryConfig] = []


class GoogleCalendarExtension(Extension):
    """Google Calendar の設定とツールを申告する拡張。"""

    name = "google-calendar"

    #: Calendar クライアント（`client.py`）は `google-oauth` 拡張の
    #: `GoogleOAuthClient` を継承し、その `from_config()` が
    #: `cfg.extensions.google_oauth` を読む。コアにその拡張を先にロードさせる
    #: （ロードされていなければ起動時に落ちる）
    #: （他の拡張の節を読む依存はコア契約上 `requires` で表す）。
    requires = ("google-oauth",)

    def display_name(self) -> str:
        """ダッシュボードの設定画面に出す表示名を返す（画面の文言に合わせて日本語の直書き）。"""
        return "Google カレンダー"

    def config_model(self) -> type[BaseModel]:
        """カレンダー用の YAML セクションのモデルを返す（節名は `extensions.google_calendar`）。"""
        return GoogleCalendarConfig

    def config_template_dir(self) -> Path:
        """`${CONFIG_ROOT}/extensions/<拡張名>/` の雛形（このパッケージの `config_template/`）を返す。"""
        return Path(__file__).resolve().parent / "config_template"

    def required_env_fields(self) -> list[str]:
        """自分では提供しないが、自分のコードが読む秘匿フィールド名を返す。

        クライアントの組み立て（`GoogleOAuthClient.from_config()`）で
        `cfg.env.google_client_secret` を経由するため申告する。
        """
        return ["google_client_secret"]

    def tool_roots(self) -> list[Path]:
        """カレンダーの LLM ツール（このパッケージの `tools/`）の探索先を返す。

        利用者の `paths.tool_root` 配下には置かないため、コアの探索ルートへ
        この拡張から足す（YAML の `type: llm_google_calendar_get` のようにファイル名で解決される）。ツール YAML そのものは利用者の `${CONFIG_ROOT}/tools`
        にあるものを使う（同梱しない）。
        """
        return [Path(__file__).resolve().parent / "tools"]


extension = GoogleCalendarExtension()
