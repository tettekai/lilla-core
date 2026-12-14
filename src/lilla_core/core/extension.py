"""拡張（`Extension`）の基底クラスと、そのロード・参照 API。

コア（`lilla_core`）は拡張モジュールを直接 import せず、`${CONFIG_ROOT}/extensions/`
直下の拡張ごとのディレクトリ（`<拡張名>/extension.yaml`）を `load_extensions()` が
見て読み込む。`extension.yaml` の `module` が import パスで、省略すると公式拡張パックの
`lilla_core.extensions.<ディレクトリ名のハイフンをアンダースコアにしたもの>` を使う。
各モジュールは `Extension` のインスタンスを `extension` 属性として 1 つだけ export する。
ビルトイン拡張（`BUILTIN_EXTENSIONS`）だけは例外で、ディレクトリが無くても常に読み込む。
ディレクトリが 1 つも無ければ、コアとビルトイン拡張だけで起動する。
以前の環境変数 `LILLA_EXTENSIONS` と、`lilla.yaml` の `extension_modules` /
トップレベルの `extensions:` は廃止し、残っていたら起動時に落とす。

`Extension` は Adapter 型で、全メソッドに「何もしない」デフォルトがある。
拡張は使うものだけをオーバーライドする。

貢献キーの衝突（`name` / ツール実行 context のキー / 結果配送の `client_type`）は
**拡張どうし** のときロード時に fail-fast する。静かな後勝ちはしない。
一方、クライアント固有プロンプトと会話開始フックは「同じ `client_type` に複数の
拡張が足す」のが自然なため排他にせず、ロード順に連結する（加算式）。
コアが持つ内蔵デフォルト（`client_type="discord"` のプロンプトなど）との
重複は衝突とみなさず、拡張側が優先される。

拡張どうしの依存は宣言的に書く。`requires` に依存する拡張の `name` を並べると、
`load_extensions()` が依存先を先にロードするよう並べ替える（依存関係で前後が
決まらない拡張どうしは名前の昇順）。依存先がロードされていない・循環している
場合はロード時に落とす。他の拡張が提供する秘匿フィールド・
ツール実行 context キーを読むだけなら、`required_env_fields()` /
`required_tool_context_keys()` で「誰かが提供していること」を検証させる（他の拡張の
YAML セクションを読む依存は `requires` で表す）。汎用の `validate()` フックは持たず、
実行時の検査は `setup()` で行う。

設定の差分は `config_model()` / `env_fields()` で申告する。`load_extensions()`
が全拡張の申告をマージし、`core/config.py` の `compose_config()` で 1 つの
`AppConfig` へ組んでプロセスの設定に据える。値は各拡張の `extension.yaml` の
`config:` に書く。1 拡張が足す YAML セクションは
`config_model()` が返すモデル 1 つだけで、節名は申告させず `name` から導く
（ハイフンをアンダースコアに置き換えたもの。`google-oauth` → `extensions.google_oauth`）。
節はコア確定のトップレベル節とは別の `extensions:` の下に置かれ
（`get_config().extensions.<節名>`）、コアが後から節を確定しても衝突しない。ホストが `AppConfig` のサブクラスを
書いて import 副作用で `set_config()` する仕組みは使わない（呼んでも合成結果で
上書きされる）。そのためロード順は設定の合成に影響しない。

観測用ダッシュボードへの差し込みは `dashboard_*()` の 4 メソッドで申告する。
経路の識別子は `name` ただ 1 つで、ハッシュ・API 接頭辞・公開コールバック・
静的 URL はすべてコアが `name` から導出する（`DashboardPageEntry`）。そのため
`name` は URL に埋まる文字列でもあり、形（`_EXTENSION_NAME_RE`）と予約語
（`RESERVED_EXTENSION_NAMES`）をロード時に検査する。ダッシュボードの HTTP
サーバー本体はコアにはまだ無く、申告を集めて配るところまでがコアの役目。

共有 HTTP サーバー（`handlers/http_server.py`。機械向けクライアントの入口）への
ルート追加は `http_routes()` で申告する。ダッシュボードとは別ポート・別認証
（Bearer）で、パスに接頭辞の制約は無い。コアのルートや他の拡張と同じメソッド・
パスを申告したらロード時に落とす。

`extension.yaml` で読み込むモジュールは同一プロセスで動く **信頼コード**
であり、サンドボックスではない。
"""
from __future__ import annotations

import importlib
import inspect
import logging
import os
import re
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Literal

if TYPE_CHECKING:
    from pydantic import BaseModel

    from lilla_core.core.file_storage import FileStorage
    from lilla_core.repository.conversation_repository import SavedConversation

logger = logging.getLogger(__name__)

#: 拡張ごとのディレクトリを置く `${CONFIG_ROOT}` 直下のディレクトリ名。
EXTENSIONS_DIR = "extensions"

#: 拡張ごとのディレクトリに置く設定ファイル名。
EXTENSION_YAML = "extension.yaml"

#: `extension.yaml` のトップレベルに書けるキー。
EXTENSION_YAML_KEYS = frozenset({"config", "module", "enabled", "tool_sets"})

#: `tools.sets` の予約名。拡張の `tool_sets` では定義できない。
RESERVED_TOOL_SET_NAME = "main"

#: ビルトイン拡張（公式拡張パックのうち、常に読み込み無効化できないもの）の名前。
#: `${CONFIG_ROOT}/extensions/<名前>/` や `extension.yaml` が無くても既定値で読み込み、
#: 置いてあればほかの拡張と同じように `config` を読む。`extension.yaml` に `module` か
#: `enabled: false` を書くと起動時に落とす。
BUILTIN_EXTENSIONS = ("notes", "memory")

#: 廃止した `lilla.yaml` のトップレベルのキー。残っていたら起動時に落とす。
REMOVED_LILLA_YAML_KEYS = ("extension_modules", "extensions")

#: 廃止した環境変数名。OS 環境変数か `.env` に残っていたら `load_extensions()` が落とす。
_REMOVED_EXTENSIONS_ENV_VAR = "LILLA_EXTENSIONS"

#: 拡張の事前読み込みで `.env` を探す場所と、`CONFIG_ROOT` の既定値。
#: `core/config.py`（`AppConfig.model_config.env_file` / `EnvConfig.config_root`）と揃える。
_DOTENV_FILE = ".env"
_DEFAULT_CONFIG_ROOT = "/app/config"

#: 各拡張モジュールが `Extension` インスタンスを export する属性名。
EXTENSION_ATTR = "extension"

#: `extension.yaml` の `module` を省略したときに補う接頭辞（公式拡張パック）。
_OFFICIAL_EXTENSION_PACKAGE_PREFIX = "lilla_core.extensions."

#: このコアが提供する `Extension` 契約のバージョン。契約を破壊的に変えたとき
#: （メソッドのシグネチャ・戻り値の形・context のフィールドの削除や改名）に上げる。
#: メソッドや context フィールドの追加は非破壊なので上げない。
#: 2: `config_models()` / `required_config_sections()` を廃止し、節名を `name` から導く
#: `config_model()` に置き換えた。
EXTENSION_API_VERSION = 2

#: このコアがロードを受け付ける契約バージョンの集合。旧バージョンとの互換層を
#: 持つときはここへ足す。
SUPPORTED_EXTENSION_API_VERSIONS = frozenset({EXTENSION_API_VERSION})

#: コア自身が配送を持つ `client_type`。拡張の `result_deliveries()` では使えない。
_RESERVED_DELIVERY_CLIENT_TYPES = frozenset({"discord"})

#: コアが task ツールの実行 context へ必ず注入するキー（`handlers/task_handler.py` /
#: `commands/runtask.py`）。LLM ツール側の共通キーは `loaders/llm_tool_loader.py` の
#: `_CORE_RUNTIME_CONTEXT_KEYS` が正で、両方をまとめたものが `_core_tool_context_keys()`。
CORE_TASK_CONTEXT_KEYS = frozenset({"discord_client", "now", "llm_tools", "params"})

#: 観測用ダッシュボードの経路を `Extension.name` から導出するときの接頭辞。
#: 拡張は経路そのものを申告せず、`name` を 1 つ決めるだけでよい。
DASHBOARD_API_PREFIX = "/api"
DASHBOARD_PUBLIC_PREFIX = "/oauth"
DASHBOARD_STATIC_PREFIX = "/static/ext"

#: 拡張ページのフロントエンドモジュールのファイル名。`dashboard_static_dir()` が
#: 返すディレクトリ直下に置く。
DASHBOARD_PAGE_MODULE = "page.js"

#: `DashboardPage.group` に指定できる値。常用ナビか、管理メニューか。
DASHBOARD_GROUPS = frozenset({"main", "admin"})

#: `HttpRoute.auth` に指定できる値。
#: - `bearer`: `Authorization: Bearer <token>` 必須（既定）
#: - `public`: 認証なしで誰でも叩ける
#: - `deferred`: 認証ミドルウェアは素通しし、ハンドラ側が別方式で保護する
#:   （WebSocket の接続後認証など。「認証不要」ではない）
HTTP_ROUTE_AUTH_MODES = frozenset({"bearer", "public", "deferred"})

#: 共有 HTTP サーバーでコア自身が持つルート（`handlers/http_server.py`）。
#: 拡張の `http_routes()` は同じメソッド・パスを申告できない。
CORE_HTTP_ROUTES = frozenset(
    {
        ("GET", "/"),
        ("GET", "/api/selftest"),
        ("POST", "/api/tools/call"),
        ("POST", "/api/runtask"),
        ("GET", "/api/tasks"),
    }
)

#: `Extension.name` に使える形（先頭は英小文字か数字、以降は英小文字・数字・ハイフン）。
#: `name` はダッシュボードの URL パス・ハッシュ・静的ディレクトリ名へそのまま埋まるため、
#: パスを壊す文字（`/` や `..`、空白、`%` など）を弾く。
_EXTENSION_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")

#: 契約から外したメソッド名と、その代わり。旧契約のまま上書きしている拡張を、
#: 黙って無視せずロード時に落とすために使う（基底クラスにはもう無いので、
#: 属性があれば拡張側の上書きと分かる）。
_REMOVED_EXTENSION_METHODS = {
    "config_models": "config_model() (the section name is derived from Extension.name)",
    "required_config_sections": "requires (depend on the providing extension by name)",
}

#: 拡張が `name` に使えない名前。ダッシュボードの URL 構造（`/api` `/oauth` `/static`）と、
#: 組み込み画面・認証エンドポイントの第 1 セグメントを押さえる。`name` はそのまま
#: `/api/{name}` や `#/{name}` になるため、ここを空けておかないと拡張が正当な申告を
#: しただけで組み込みの経路を食う。ダッシュボード本体は将来コアへ移す想定で、
#: 予約はその移設先を先に確保しておくもの。
RESERVED_EXTENSION_NAMES = frozenset(
    {
        # URL 構造
        "api",
        "oauth",
        "static",
        "admin",
        "dashboard",
        # 認証エンドポイント
        "auth",
        "login",
        "logout",
        "setup",
        # 組み込み画面
        "home",
        "conversations",
        "memos",
        "skills",
        "usage",
        "logs",
        "extensions",
        "settings",
    }
)

# 型エイリアス（可読性向上目的のためだけ）
StartupRepoFactory = Callable[[], Any]
DeliveryFn = Callable[[str, "SavedConversation"], Awaitable[None]]
PromptProvider = Callable[[], str | Awaitable[str]]
ConversationStartHook = Callable[["ConversationContext"], Awaitable[None]]
ContextValueProvider = Callable[[], Any]


@dataclass(frozen=True)
class SetupContext:
    """`Extension.setup()` に渡す起動時の文脈。

    位置引数を並べる代わりに 1 つのオブジェクトで渡すことで、後からフィールドを
    足しても既存の拡張の `setup()` シグネチャを壊さない（フィールド追加は非破壊、
    既存フィールドの削除・改名は破壊的変更として扱う）。
    """

    #: task ツールのレジストリ（`load_all_tools()` の戻り値）。
    tools: Any
    #: LLM ツールのレジストリ（`get_llm_tools()` の戻り値）。
    llm_tools: Any
    #: Discord クライアント。
    bot: Any
    #: プロセス全体で共有する設定（`get_config()` と同じインスタンス）。
    config: Any


@dataclass(frozen=True)
class ConversationContext:
    """会話開始フック（`Extension.conversation_start_hooks()`）に渡す会話 1 回分の文脈。

    `SetupContext` と同じく、位置引数ではなく 1 つのオブジェクトで渡す。フィールドの
    追加は非破壊、既存フィールドの削除・改名は破壊的変更として扱う。
    """

    #: 会話の送信元クライアント種別（`"discord"` や拡張が増やす種別）。
    client_type: str
    #: クライアント拡張が `run_conversation(client_state=...)` で渡した任意の状態
    #: （接続中クライアントの集合など）。コアは中身を解釈しない。
    client_state: Any = None
    #: Discord からの会話ならそのチャンネル ID。
    discord_channel_id: int | None = None
    #: 使用する LLM プロバイダー名。`None` なら既定。`type: resolver` のキーは
    #: フックの後で具体プロバイダーへ展開されるため、ここには展開前の名前が載る。
    llm_name: str | None = None


@dataclass(frozen=True)
class DashboardPage:
    """拡張が観測用ダッシュボードへ足すタブ 1 つ分の申告。

    識別子は持たない。ハッシュ・API 接頭辞・静的 URL はすべて拡張の `name` から
    導出する（`DashboardPageEntry` 参照）ので、経路を申告する欄は作らない。
    """

    #: ナビに表示する文字列。多言語化したい拡張は `dashboard_page()` の中で
    #: `lilla_core.ui.messages.t()` の戻り値を入れる（メソッドなので呼ばれるたびに
    #: 評価され、ロケール切り替えに追随する）。
    label: str
    #: 常用ナビ（`"main"`）か、管理メニュー（`"admin"`）か。
    group: Literal["main", "admin"]

    def __post_init__(self) -> None:
        """`label` が非空文字列で、`group` が既知の値であることを検証する。

        `Literal` は型注釈でしかなく実行時には効かないため、ここで明示的に見る。

        Raises:
            ValueError: `label` が空、または `group` が `DASHBOARD_GROUPS` にない場合。
        """
        if not isinstance(self.label, str) or not self.label.strip():
            raise ValueError("DashboardPage.label must be a non-empty string")
        if self.group not in DASHBOARD_GROUPS:
            groups = ", ".join(sorted(DASHBOARD_GROUPS))
            raise ValueError(
                f"DashboardPage.group must be one of {groups}, got {self.group!r}"
            )


@dataclass(frozen=True)
class DashboardRoute:
    """拡張が観測用ダッシュボードへ足す HTTP ルート 1 本分の申告。

    コアはダッシュボードの HTTP サーバー本体を持たないため、ここでは aiohttp の
    型を使わずコア独自の形で受け取る。ホストが自分のフレームワークのルートへ
    変換して載せる（`Extension` の契約を特定の HTTP ライブラリのバージョンに
    縛らないため）。
    """

    #: HTTP メソッド。小文字で書いても大文字へ正規化される。
    method: str
    #: 完全なパス。`/api/{name}` 配下（セッション認証の内側）または
    #: `/oauth/{name}` 配下（認証の外側）でなければロード時に落ちる。
    path: str
    #: リクエストを処理する非同期ハンドラー。型はホストのフレームワーク次第。
    handler: Callable[..., Any]

    def __post_init__(self) -> None:
        """メソッド・パス・ハンドラーの形を検証し、メソッドを大文字へ正規化する。

        Raises:
            ValueError: `method` が空、`path` が `/` 始まりでない、または
                `handler` が callable でない場合。
        """
        if not isinstance(self.method, str) or not self.method.strip():
            raise ValueError("DashboardRoute.method must be a non-empty string")
        if not isinstance(self.path, str) or not self.path.startswith("/"):
            raise ValueError(
                f"DashboardRoute.path must start with '/', got {self.path!r}"
            )
        if not callable(self.handler):
            raise ValueError("DashboardRoute.handler must be callable")
        object.__setattr__(self, "method", self.method.strip().upper())


@dataclass(frozen=True)
class HttpRoute:
    """拡張が共有 HTTP サーバー（`handlers/http_server.py`）へ足すルート 1 本分の申告。

    ハンドラは aiohttp のハンドラ（`request` 1 つを受け取る非同期関数）。コアの
    task ツールレジストリや Discord クライアントは渡さないので、必要なものは拡張が
    自分で解決する。LLM ツールのレジストリだけは例外で、`handlers/http_server.py` の
    `LLM_TOOLS_KEY` を import すれば `request.app[LLM_TOOLS_KEY]` で読める。
    """

    #: HTTP メソッド。小文字で書いても大文字へ正規化される。`*` は全メソッド。
    method: str
    #: 完全なパス。aiohttp のパステンプレート（`/media/files/{filename}` など）を書ける。
    path: str
    #: リクエストを処理する非同期ハンドラー。
    handler: Callable[..., Any]
    #: 認証方式。`HTTP_ROUTE_AUTH_MODES` のいずれか（既定は `bearer`）。
    auth: str = "bearer"

    def __post_init__(self) -> None:
        """メソッド・パス・ハンドラー・認証方式の形を検証し、メソッドを大文字へ正規化する。

        Raises:
            ValueError: `method` が空、`path` が `/` 始まりでない、`handler` が
                callable でない、または `auth` が `HTTP_ROUTE_AUTH_MODES` にない場合。
        """
        if not isinstance(self.method, str) or not self.method.strip():
            raise ValueError("HttpRoute.method must be a non-empty string")
        if not isinstance(self.path, str) or not self.path.startswith("/"):
            raise ValueError(f"HttpRoute.path must start with '/', got {self.path!r}")
        if not callable(self.handler):
            raise ValueError("HttpRoute.handler must be callable")
        if self.auth not in HTTP_ROUTE_AUTH_MODES:
            modes = ", ".join(sorted(HTTP_ROUTE_AUTH_MODES))
            raise ValueError(f"HttpRoute.auth must be one of {modes}, got {self.auth!r}")
        object.__setattr__(self, "method", self.method.strip().upper())


@dataclass(frozen=True)
class DashboardPageEntry:
    """`DashboardPage` に `name` からの導出値を添えた、ホストが読む形。

    導出の規則はここ 1 か所だけに持ち、ホスト側で組み立て直さない。
    `name = "google-oauth"` なら次のようになる::

        hash             #/google-oauth      （group="admin" なら #/admin/google-oauth）
        api_prefix       /api/google-oauth
        callback_prefix  /oauth/google-oauth
        static_url       /static/ext/google-oauth/
        module_url       /static/ext/google-oauth/page.js
    """

    #: 申告した拡張の `name`。
    name: str
    #: ナビに表示する文字列。
    label: str
    #: `"main"`（常用ナビ）か `"admin"`（管理メニュー）。
    group: str
    #: SPA のハッシュ。
    hash: str
    #: セッション認証の内側に載るこの拡張の API 接頭辞。
    api_prefix: str
    #: 認証の外側に載るこの拡張の公開エンドポイントの接頭辞。
    callback_prefix: str
    #: 静的ファイルの配信 URL（末尾はスラッシュ）。
    static_url: str
    #: フロントエンドが `import()` する JS モジュールの URL。
    module_url: str

    @classmethod
    def from_page(cls, name: str, page: DashboardPage) -> DashboardPageEntry:
        """拡張の `name` とページ申告から、経路を導出したエントリを組み立てる。

        Args:
            name: 申告した拡張の `name`。
            page: `Extension.dashboard_page()` の戻り値。

        Returns:
            導出済みの `DashboardPageEntry`。
        """
        static_url = _dashboard_static_url(name)
        return cls(
            name=name,
            label=page.label,
            group=page.group,
            hash=f"#/admin/{name}" if page.group == "admin" else f"#/{name}",
            api_prefix=_dashboard_api_prefix(name),
            callback_prefix=_dashboard_public_prefix(name),
            static_url=static_url,
            module_url=f"{static_url}{DASHBOARD_PAGE_MODULE}",
        )


@dataclass(frozen=True)
class DashboardStaticMount:
    """拡張が同梱する静的ファイルの配信先（URL 接頭辞とディレクトリ）。"""

    #: 申告した拡張の `name`。
    name: str
    #: 配信 URL の接頭辞（末尾はスラッシュ）。認証の外側に載る。
    url_prefix: str
    #: 配信するローカルディレクトリ。
    directory: Path


def _dashboard_api_prefix(name: str) -> str:
    """`name` からセッション API の接頭辞を導出する。"""
    return f"{DASHBOARD_API_PREFIX}/{name}"


def _dashboard_public_prefix(name: str) -> str:
    """`name` から公開エンドポイント（認証の外側）の接頭辞を導出する。"""
    return f"{DASHBOARD_PUBLIC_PREFIX}/{name}"


def _dashboard_static_url(name: str) -> str:
    """`name` から静的ファイルの配信 URL 接頭辞を導出する（末尾スラッシュ付き）。"""
    return f"{DASHBOARD_STATIC_PREFIX}/{name}/"


class Extension:
    """コアへ機能を差し込むための拡張の基底クラス。

    拡張は本クラスを継承し、`name` に一意な名前を与えたうえで、必要な
    メソッドだけをオーバーライドする。オーバーライドしなかったメソッドは
    「貢献なし・何もしない」として扱われる。

    インスタンスはモジュールの import 時に生成されるため、コンストラクタで
    拡張固有のモジュールを import しないこと（設定の差し込みより先に走って
    しまう）。依存は各メソッドの中で遅延 import する。
    """

    #: 拡張の一意な名前。ログと衝突検査に使う。空文字・未設定はロード時に落とす。
    name: str = ""

    #: この拡張が書かれた `Extension` 契約のバージョン。既定は現在のコアの
    #: `EXTENSION_API_VERSION`。`SUPPORTED_EXTENSION_API_VERSIONS` に無い値を宣言した
    #: 拡張はロード時に fail-fast する（古い契約のまま動いて起動後に壊れるのを防ぐ）。
    api_version: int = EXTENSION_API_VERSION

    #: 依存する拡張の `name` のタプル。`load_extensions()` はここに並べた拡張を自分より
    #: 先にロードするよう並べ替える。ロードされていない、または循環している場合は
    #: ロード時に fail-fast する。
    requires: tuple[str, ...] = ()

    def display_name(self) -> str | None:
        """ダッシュボードの設定画面に出す、この拡張の表示名を返す（`None` なら `name`）。

        設定画面の一覧と見出しに使う。拡張の画面のタブは `dashboard_page()` の
        `DashboardPage.label` のままで、ここでは変わらない。メソッドなので呼ばれる
        たびに評価され、`lilla_core.ui.messages.t()` の戻り値を返してもよい。
        空文字・文字列以外を返すとロード時に落とす。
        """
        return None

    def config_model(self) -> type[BaseModel] | None:
        """この拡張が足す YAML セクションのモデルを返す（足さないなら `None`）。

        1 拡張が足せるモデルは 1 つだけで、節名は申告せず `name` から導く
        （ハイフンをアンダースコアに置き換えたもの。`google-oauth` なら
        `google_oauth`）。コアが起動時に `AppConfig` の `extensions` の下へ合成し、
        `get_config().extensions.<節名>`（型付きなら `core/config.py` の
        `get_section()`）で読めるようにする。YAML でも `extensions:` の下に書き、
        トップレベルに書くと起動時に落ちる。複数の設定を持ちたいときは、1 つの
        モデルの子として並べる。

        セクションが必須かどうかはモデルから導出され、全フィールドにデフォルトが
        あれば `lilla.yaml` に節が無くてもよく、必須フィールドを 1 つでも持つなら
        節そのものが必須になる。
        """
        return None

    def settings_model(self) -> type[BaseModel] | None:
        """ダッシュボードで編集する設定（画面管理の設定本体）のモデルを返す（持たないなら `None`）。

        `config_model()`（`lilla.yaml` の `extensions:` 下・起動時に確定）とは別の
        設定で、MongoDB の `extension_settings` に拡張ごとに 1 ドキュメントで保存し、
        観測用ダッシュボードの Extensions 画面で編集する。読み出しは
        `services/extension_settings.py` の `load_settings(name, model)`（非同期・
        呼ぶたびに DB を読む）で、保存の直後に始まる処理から新しい値を使える。

        - 全フィールドに既定値が必要で、それが「保存していないときの初期値」になる
          （未設定を表すなら `str | None = None` のように書く）。既定値がモデルの検証を
          通らない・既定値の無いフィールドがある場合はロード時に落とす
        - 1 つの項目の担当は YAML か画面のどちらか一方だけ。`config_model()` と同じ
          名前のフィールドを持つとロード時に落とし、ここで宣言した項目を `lilla.yaml` の
          `extensions.<節名>` に書くと、画面へ移った旨を示して起動時に落とす
        - 複数行の入力欄にしたい文字列は `Field(json_schema_extra={"multiline": True})`
          と書く（画面の表示だけに使う）
        """
        return None

    def env_fields(self) -> dict[str, str]:
        """この拡張が足す秘匿フィールドを「フィールド名 -> OS 環境変数名」で返す。

        コアが起動時に `EnvConfig` へ合成し、`get_config().env.<フィールド名>` で
        読めるようにする。合成されるフィールドの型は常に `str | None`（既定値
        `None`）で、必須フィールドや文字列以外の型は表現できない。
        """
        return {}

    def required_env_fields(self) -> list[str]:
        """自分では提供しないが `get_config().env` で読む秘匿フィールド名を返す。

        どの拡張も `env_fields()` で提供しておらず、コア確定の `EnvConfig` フィールドでも
        ない名前を書いた場合はロード時に fail-fast する。
        """
        return []

    def required_tool_context_keys(self) -> list[str]:
        """自分では提供しないが、自分のツールが実行 context から読むキー名を返す。

        どの拡張も `tool_context_providers()` で提供しておらず、コアが実行時に注入する
        共通キー（`client_type` / `call_tool` など）でもない名前を書いた場合はロード時に
        fail-fast する。
        """
        return []

    def tool_roots(self) -> list[Path]:
        """`paths.tool_root` に足す LLM/task ツールの探索ディレクトリを返す。"""
        return []

    def tool_config_roots(self) -> list[Path]:
        """この拡張が同梱する既定のツール YAML（`llm_*.yaml` / `task_*.yaml`）のディレクトリを返す。

        利用者は `${CONFIG_ROOT}/extensions/<拡張名>/tools/` に同じ stem の YAML を置くと、
        同梱分へトップレベルのキー単位で差分を重ねられる（無効化するなら `enabled: false`。
        `type` は省略できる）。`${CONFIG_ROOT}/tools` に同梱分と同じ stem を置く・同梱して
        いない stem の差分を置く・拡張どうしで同じ stem を同梱する、はいずれもロード時に
        fail-fast する。
        """
        return []

    def locale_dirs(self) -> list[Path]:
        """この拡張が同梱する UI 文言カタログ（`{locale}.yaml`）のディレクトリを返す。

        ファイル名はコアと同じ `ja.yaml` / `en.yaml` などで、カタログの
        **トップレベルのキーはこの拡張の `name` ただ 1 つ** でなければならない
        （例: `name = "lilla-habits"` なら YAML は `lilla-habits:` の 1 ノードだけを
        持ち、呼び出しは `t("lilla-habits.notify.title")` になる）。コアが自動で
        prefix を付けることはしない。規約に反するカタログはカタログの読み込み時に
        `ValueError` で落ちる。存在しないディレクトリは WARNING を出して読み飛ばす。
        """
        return []

    def config_template_dir(self) -> Path | None:
        """この拡張の設定テンプレートのディレクトリを返す（無ければ `None`）。

        中身は `${CONFIG_ROOT}/extensions/<拡張名>/` の雛形で、`extension.yaml` と、
        必要なら `tools/` の雛形を含める。導入する人がこのディレクトリをコピーして
        編集する。コアはこのメソッドを読み込みには使わない。
        """
        return None

    def command_packages(self) -> list[str]:
        """`load_all_commands()` が追加で走査するパッケージの import パスを返す。"""
        return []

    def dashboard_page(self) -> DashboardPage | None:
        """観測用ダッシュボードへ足すタブを返す。タブを出さないなら `None`。

        1 拡張あたりページは高々 1 つ。ハッシュ・API 接頭辞・静的 URL はこの拡張の
        `name` から導出されるため、経路を指定する引数は持たない（導出結果は
        `DashboardPageEntry` を参照）。

        ページを出す拡張は `dashboard_static_dir()` も返し、そのディレクトリ直下に
        `page.js` を置くこと（返さない場合はロード時に落ちる）。ページを出さずに
        `dashboard_public_routes()` だけを申告してもよい。
        """
        return None

    def dashboard_static_dir(self) -> Path | None:
        """ホストが `/static/ext/{name}/` に載せる静的ファイルのディレクトリを返す。

        認証の外側で配信されるため、機密を含むファイルを置かないこと。
        `dashboard_page()` を返すなら、このディレクトリ直下に `page.js` を置く。
        `page.js` は ES モジュールで、ホストが `import()` したあと `mount(el, ctx)` /
        `unmount()` を呼ぶ（`ctx` の中身はホストの契約）。
        """
        return None

    def dashboard_routes(self) -> list[DashboardRoute]:
        """ホストがセッション認証の内側へ足す HTTP ルートを返す。

        パスは `/api/{name}` 配下（`/api/{name}` 自身を含む）のみ許可し、外れた
        パスはロード時に fail-fast する。
        """
        return []

    def dashboard_public_routes(self) -> list[DashboardRoute]:
        """ホストが認証ミドルウェアの **外側** へ載せる HTTP ルートを返す。

        OAuth の戻り先のように、ブラウザがセッションなしで打つ公開エンドポイント用。
        パスは `/oauth/{name}` 配下（`/oauth/{name}` 自身を含む）のみ許可し、外れた
        パスはロード時に fail-fast する。

        **ここに載せたルートは誰でも叩ける。** ホスト前段のアクセス制御で公開
        コールバックだけを通す構成でも、`state` の検証など「その要求が自分の
        始めたフローのものか」の確認は拡張側の責任とする。認証が要る処理は
        `dashboard_routes()` へ置くこと。
        """
        return []

    def http_routes(self) -> list[HttpRoute]:
        """共有 HTTP サーバー（`handlers/http_server.py`）へ足すルートを返す。

        パスの接頭辞に制約は無いが、コアのルート（`CORE_HTTP_ROUTES`）や他の拡張と
        同じメソッド・パスを申告するとロード時に落ちる。認証は `HttpRoute.auth` で
        ルートごとに決める（既定は Bearer 必須）。`public` にしたルートは誰でも
        叩けるため、公開してよいかは申告する拡張の責任とする。
        """
        return []

    def file_storages(self) -> dict[str, FileStorage]:
        """この拡張が提供する保存先（`core/file_storage.py` の `FileStorage`）を名前で返す。

        名前は `^[a-z0-9][a-z0-9-]*$` の形で、拡張どうしで重なるとロード時に落ちる。
        値は `FileStorage` のインスタンスで、拡張の登録時にこのメソッドが呼ばれるため、
        コンストラクタで外部へ接続しないこと。利用側は `get_file_storage(name)` で引く。
        """
        return {}

    def notes_directories(self) -> dict[str, dict[str, str]]:
        """ノート置き場（`notes`）で書き込むトップレベルディレクトリと、その用途を返す。

        戻り値は「ディレクトリ名 → `{"ja": 用途, "en": 用途}`」の形（`ja` / `en` の両方が必須で、
        ほかの言語のキーは持てない）。notes の書き込みは、ロード済みの拡張が宣言した
        ディレクトリ（notes 自身の `user/` を含む）の配下だけに許される。用途は notes の
        デフォルトのプロンプトへそのまま載るため、具体的なファイルのパスやパスの形には
        触れず、何に使うディレクトリかだけを書く（パスの形を伝えたいなら自分の
        `default_prompt()` に書く）。用途の文は notes の `default_prompt()` の一部として
        Jinja2 で展開されるため、`{{` / `{%` / `{#` を書かない（コアは検査もエスケープもしない）。

        名前はノートのパスの 1 要素として正しい形（空・`.` / `..`・`/` / `\\`・制御文字・
        前後の空白・NFC でない文字列・255 文字超を含まない）でなければならず、違反と、
        ほかの拡張（notes を含む）との重複はロード時に `ValueError` で落とす。
        """
        return {}

    async def notes_watched_paths(self) -> list[str]:
        """ノート置き場（`notes`）で、変わったら差分を知らせてほしいファイルのパスを返す。

        notes は書き込み（LLM ツール・ダッシュボード・`/notes.git` への push など、どの経路でも）で
        コミットするたびに、ロード済みのすべての拡張のこのメソッドを await し、返ったパスの
        ファイルが変わっていれば差分を `notify_info`（INFO ログとお知らせチャンネル）で知らせる。
        通知の本文と添付は notes が組み立てる。

        パスは notes の論理パス（`memory/core.md` のような `/` 区切りの相対パス。ディレクトリは
        指せない）。コミットのたびに呼ぶため、設定を読んで返すパスを変えてよい（通知を切るなら
        空のリストを返す）。例外・形の正しくないパスは WARNING ログを出して無視し、書き込みの
        結果は変えない。
        """
        return []

    def startup_repos(self) -> list[StartupRepoFactory]:
        """`on_ready` で `init_collection()` を呼ぶリポジトリファクトリを返す。"""
        return []

    def tool_context_providers(self) -> dict[str, ContextValueProvider]:
        """ツール実行 context へ注入する値のプロバイダを、context キー名で返す。"""
        return {}

    def result_deliveries(self) -> dict[str, DeliveryFn]:
        """`!toolresult` の結果配送関数を `client_type` ごとに返す。

        配送関数は `async def deliver(text, saved)` の形で、`text` は配送する返信本文、
        `saved` はその返信を会話履歴へ保存した結果の `SavedConversation`（`id` と `time`。
        `list_for_client` が返す同じエントリの `_id` / `time` と一致する）。コアは
        保存してから配送関数を呼ぶため、呼ばれた時点で履歴にはすでに載っている。
        配送関数が例外を投げても保存済みの履歴は消さない（クライアントは差分取得で拾える）。
        `(text, saved)` の 2 引数で呼べない形の配送関数は、ロード時に `ValueError` で落とす。
        `"discord"` はコアが配送を持つ予約キーで、ここでは使えない。
        """
        return {}

    def client_prompt_providers(self) -> dict[str, list[PromptProvider]]:
        """システムプロンプトへ追記する文字列のプロバイダを `client_type` ごとにリストで返す。

        同じ `client_type` に複数の拡張が足せる（加算式）。コアは全拡張分を
        ロード順に連結し、各プロバイダの戻り値を空行区切りで追記する。プロバイダは
        同期関数でも非同期関数（コルーチンを返すもの）でもよく、非同期なら await する
        （中で `load_text_resources` を await できる）。
        """
        return {}

    def default_prompt(self) -> dict[str, str] | None:
        """この拡張のデフォルトのプロンプトを言語ごとに返す（持たないなら `None`）。

        戻り値は `{"ja": "...", "en": "..."}` の形で、特定の言語は必須にしない
        （英語だけの拡張も書ける）。1 拡張が持てるプロンプトは 1 つだけ。コアは
        システムプロンプトの組み立てのたびに、MongoDB の `extension_overrides` に
        この拡張（`name`）の `prompt` の上書きがあればそれを、無ければ
        `ui.locale` → `ja` → `en` → 定義の先頭の順に最初に見つかった言語の本文を
        選び、ロード順に連結して注入する（`client_type` が `"task"` のときは注入しない）。
        `client_prompt_providers()` と違い、`client_type` によらず全会話に入る。

        選んだ本文（デフォルトでも上書きでも）は注入の前に Jinja2 テンプレートとして
        展開する（`services/prompt_template.py`）。テンプレートに渡す変数は `settings`
        だけで、中身はこの拡張の `settings_model()` の値（秘匿値の型は除く）を呼ぶたびに
        読み直したもの。未定義の名前は失敗にし、展開に失敗したら展開前の本文をそのまま
        注入する（WARNING ログ）。`{{` / `{%` / `{#` を文字として書きたいときは
        `{% raw %}…{% endraw %}` で囲む。

        形（空でない `dict` であること・キーと値が文字列であること）は
        ロード時に検証し、違反は fail-fast する。
        """
        return None

    def conversation_start_hooks(self) -> dict[str, list[ConversationStartHook]]:
        """`run_conversation` の冒頭で呼ばれるフックを `client_type` ごとにリストで返す。

        同じ `client_type` に複数の拡張が足せる（加算式）。コアは全拡張分を
        ロード順に連結し、`ConversationContext` を渡して順に await する。
        """
        return {}

    async def on_message(self, message: Any) -> bool:
        """`on_message` の冒頭で呼ばれる。自身で処理したなら `True` を返す。

        `True` を返すと後続の拡張も通常の会話フローも動かない。
        """
        return False

    async def setup(self, ctx: SetupContext) -> None:
        """`bot.start()` の前に await される起動処理。例外は fail-fast。

        Args:
            ctx: ツールレジストリ・Discord クライアント・設定をまとめた起動時の文脈。
        """
        return None


_extensions: list[Extension] = []
_config_models: dict[str, Any] = {}
_settings_models: dict[str, Any] = {}
#: 拡張が `extension.yaml` の `tool_sets` で定義したツールセット（拡張名 → セット名 → 要素）。
#: `set_extensions()` で空に戻し、`load_extensions()` が `set_extension_tool_sets()` で据える。
_extension_tool_sets: dict[str, dict[str, list[str]]] = {}
#: `extension.yaml` の `enabled: false` で止めた拡張の名前（`log_loaded_extensions()` 用）。
#: `set_extensions()` で空に戻し、`load_extensions()` が据える。
_disabled_extension_names: set[str] = set()
_env_fields: dict[str, str] = {}
_tool_context_providers: dict[str, ContextValueProvider] = {}
_result_deliveries: dict[str, DeliveryFn] = {}
_client_prompt_providers: dict[str, list[PromptProvider]] = {}
_conversation_start_hooks: dict[str, list[ConversationStartHook]] = {}
_default_prompts: list[tuple[str, dict[str, str]]] = []
_dashboard_pages: list[DashboardPageEntry] = []
_dashboard_static_mounts: list[DashboardStaticMount] = []
_dashboard_routes: list[DashboardRoute] = []
_dashboard_public_routes: list[DashboardRoute] = []
_http_routes: list[HttpRoute] = []
_file_storages: dict[str, Any] = {}
_notes_directories: dict[str, dict[str, str]] = {}
#: `set_extensions()` の検証中だけ、これから登録する宣言を `get_notes_directories()` へ見せる。
#: notes の `default_prompt()` は宣言から本文を組み立てるが、`default_prompt()` は登録前の
#: 検証で呼ばれるため、確定前の（検証済みの）宣言を参照させる必要がある。
_pending_notes_directories: dict[str, dict[str, str]] | None = None

#: `notes_directories()` の用途に必須の言語キー。
_NOTES_DIRECTORY_LANGUAGES = frozenset({"ja", "en"})
#: notes のパスの要素 1 つの最大の文字数（`extensions/notes/paths.py` の `MAX_SEGMENT_CHARS` と同じ）。
_NOTES_MAX_SEGMENT_CHARS = 255
_NOTES_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f-\x9f]")


def _merge_unique(
    extensions: list[Extension],
    method_name: str,
    label: str,
    reserved: frozenset[str] = frozenset(),
) -> dict[str, Any]:
    """各拡張の dict 貢献を 1 つへまとめる。キーが重複したら fail-fast する。

    Args:
        extensions: ロード順に並んだ拡張のリスト。
        method_name: 貢献を返すメソッド名（例: `"result_deliveries"`）。
        label: 例外メッセージに出す貢献の種類名。
        reserved: コアが押さえていて拡張が使えないキー。

    Returns:
        キーから値へのマージ済み dict。

    Raises:
        ValueError: 予約キーを使った場合、または拡張どうしでキーが重複した場合。
    """
    merged: dict[str, Any] = {}
    owners: dict[str, str] = {}
    for ext in extensions:
        for key, value in getattr(ext, method_name)().items():
            if key in reserved:
                raise ValueError(
                    f"Extension '{ext.name}' cannot provide {label} for reserved key "
                    f"'{key}' (handled by the core)"
                )
            if key in owners:
                raise ValueError(
                    f"Duplicate {label} key '{key}' provided by extensions "
                    f"'{owners[key]}' and '{ext.name}'"
                )
            owners[key] = ext.name
            merged[key] = value
    return merged


def _merge_lists(
    extensions: list[Extension], method_name: str, label: str
) -> dict[str, list[Any]]:
    """各拡張の「キー -> リスト」貢献を、キーごとにロード順で連結する（加算式）。

    Args:
        extensions: ロード順に並んだ拡張のリスト。
        method_name: 貢献を返すメソッド名（例: `"conversation_start_hooks"`）。
        label: 例外メッセージに出す貢献の種類名。

    Returns:
        キーから連結済みリストへの dict。

    Raises:
        ValueError: 値がリスト（またはタプル）でない場合。旧契約の
            「キー -> 関数 1 つ」の形をそのまま返した拡張をここで検出する。
    """
    merged: dict[str, list[Any]] = {}
    for ext in extensions:
        for key, values in getattr(ext, method_name)().items():
            if not isinstance(values, (list, tuple)):
                raise ValueError(
                    f"Extension '{ext.name}' must return a list for {label} "
                    f"'{key}', got {type(values).__name__}"
                )
            merged.setdefault(key, []).extend(values)
    return merged


def _validate_delivery_signatures(extensions: list[Extension]) -> None:
    """`result_deliveries()` の配送関数がコアの呼び方 `delivery(text, saved)` で呼べるか検証する。

    `inspect.signature(fn).bind()` に本文と `SavedConversation` の代わりのダミーを渡し、
    `TypeError` になる（確実に呼べない）ものだけをロード時に落とす。`*args` で受ける関数や
    2 つ目の引数に既定値がある関数は `bind` を通るので読み込む。シグネチャを取れない
    呼び出し可能オブジェクト（`inspect.signature` が `ValueError` / `TypeError`）は検査しない。

    Raises:
        ValueError: 配送関数が 2 つの位置引数で呼べない形の場合。
    """
    for ext in extensions:
        for client_type, fn in ext.result_deliveries().items():
            try:
                signature = inspect.signature(fn)
            except (ValueError, TypeError):
                continue
            try:
                signature.bind("", object())
            except TypeError as exc:
                raise ValueError(
                    f"Extension '{ext.name}' provides a result delivery for client_type "
                    f"'{client_type}' that cannot be called as delivery(text, saved); "
                    f"a delivery function must accept two arguments (text, saved): {exc}"
                ) from exc


def _validate_api_versions(extensions: list[Extension]) -> None:
    """各拡張の `api_version` がこのコアの受け付ける契約バージョンであることを検証する。

    Raises:
        ValueError: `api_version` が整数でない、または
            `SUPPORTED_EXTENSION_API_VERSIONS` に含まれない場合。
    """
    supported = ", ".join(str(v) for v in sorted(SUPPORTED_EXTENSION_API_VERSIONS))
    for ext in extensions:
        version = getattr(ext, "api_version", None)
        if isinstance(version, bool) or not isinstance(version, int):
            raise ValueError(
                f"Extension '{ext.name}' must define 'api_version' as an int, "
                f"got {version!r}"
            )
        if version not in SUPPORTED_EXTENSION_API_VERSIONS:
            raise ValueError(
                f"Extension '{ext.name}' declares api_version {version}, but this "
                f"lilla-core supports only api_version {supported} "
                f"(current: {EXTENSION_API_VERSION})"
            )


def _validate_removed_methods(extensions: list[Extension]) -> None:
    """契約から外したメソッドを上書きしている拡張をロード時に落とす。

    `api_version` の既定は現在の契約バージョンなので、宣言していない古い拡張も
    バージョン検査を通ってしまう。外したメソッドはコアから呼ばれなくなり、その
    申告が黙って無視されるため、ここで名前と代わりの経路を示して止める。

    Raises:
        ValueError: `_REMOVED_EXTENSION_METHODS` の名前を属性として持つ場合。
    """
    for ext in extensions:
        for method_name, replacement in _REMOVED_EXTENSION_METHODS.items():
            if hasattr(ext, method_name):
                raise ValueError(
                    f"Extension '{ext.name}' defines '{method_name}()', which was removed "
                    f"from the Extension contract (api_version {EXTENSION_API_VERSION}); "
                    f"use {replacement} instead"
                )


def _collect_config_models(extensions: list[Extension]) -> dict[str, Any]:
    """各拡張の `config_model()` を「`name` から導いた節名 -> モデル」へまとめる。

    `name` は一意で、形の規約（`_EXTENSION_NAME_RE`）によりアンダースコアを
    含まないため、ハイフンの置き換えで節名どうしが衝突することはない。

    Args:
        extensions: ロード順に並んだ拡張のリスト（`name` は検証済み）。

    Returns:
        節名からモデルクラスへの dict。`config_model()` が `None` の拡張は含めない。

    Raises:
        ValueError: `config_model()` が pydantic の `BaseModel` サブクラス以外を
            返した場合、または導いた節名が Python の識別子にならない
            （`name` が数字で始まる）場合。
    """
    from pydantic import BaseModel

    from lilla_core.core.config import extension_section_name

    models: dict[str, Any] = {}
    for ext in extensions:
        model = ext.config_model()
        if model is None:
            continue
        if not (isinstance(model, type) and issubclass(model, BaseModel)):
            raise ValueError(
                f"Extension '{ext.name}' config_model() must return a pydantic "
                f"BaseModel subclass or None, got {model!r}"
            )
        section = extension_section_name(ext.name)
        if not section.isidentifier():
            raise ValueError(
                f"Extension '{ext.name}' cannot declare config_model(): its section "
                f"name '{section}' is not a valid identifier (the name must not "
                "start with a digit)"
            )
        models[section] = model
    return models


def _collect_settings_models(extensions: list[Extension]) -> dict[str, Any]:
    """各拡張の `settings_model()` を検証し、「拡張名 -> モデル」へまとめる。

    Args:
        extensions: ロード順に並んだ拡張のリスト（`name` は検証済み）。

    Returns:
        拡張名からモデルクラスへの dict。`settings_model()` が `None` の拡張は含めない。

    Raises:
        ValueError: `BaseModel` サブクラス以外を返した場合、既定値の無いフィールドが
            ある場合、既定値（初期値）がモデルの検証を通らない場合、または
            `config_model()` と同じ名前のフィールドを持つ（担当の二重宣言）場合、
            または `json_schema_extra` の `widget` の宣言が不正な場合。
    """
    from pydantic import BaseModel, ValidationError

    models: dict[str, Any] = {}
    for ext in extensions:
        model = ext.settings_model()
        if model is None:
            continue
        if not (isinstance(model, type) and issubclass(model, BaseModel)):
            raise ValueError(
                f"Extension '{ext.name}' settings_model() must return a pydantic "
                f"BaseModel subclass or None, got {model!r}"
            )
        required = sorted(
            name for name, field in model.model_fields.items() if field.is_required()
        )
        if required:
            raise ValueError(
                f"Extension '{ext.name}' settings_model() fields must all have defaults "
                f"(the initial values when nothing is saved): {', '.join(required)}"
            )
        try:
            model.model_validate(model().model_dump())
        except ValidationError as e:
            raise ValueError(
                f"Extension '{ext.name}' settings_model() has invalid default values: {e}"
            ) from e
        # 循環 import を避けるため関数内で import する（services 側がこのモジュールを読む）
        from lilla_core.services.extension_settings import validate_widgets

        try:
            validate_widgets(model)
        except ValueError as e:
            raise ValueError(f"Extension '{ext.name}' settings_model(): {e}") from e
        config_model = ext.config_model()
        if isinstance(config_model, type) and issubclass(config_model, BaseModel):
            both = sorted(set(model.model_fields) & set(config_model.model_fields))
            if both:
                raise ValueError(
                    f"Extension '{ext.name}' declares {', '.join(both)} in both "
                    "config_model() (lilla.yaml) and settings_model() (dashboard); "
                    "each item must have a single owner"
                )
        models[ext.name] = model
    return models


def _collect_default_prompts(
    extensions: list[Extension],
) -> list[tuple[str, dict[str, str]]]:
    """各拡張の `default_prompt()` を検証し、「(拡張名, 言語 -> 本文)」をロード順に並べる。

    Args:
        extensions: ロード順に並んだ拡張のリスト（`name` は検証済み）。

    Returns:
        `(name, prompts)` のリスト。`default_prompt()` が `None` の拡張は含めない。

    Raises:
        ValueError: 戻り値が `dict` でない場合、空の場合、またはキー・値に
            文字列以外が含まれる場合。
    """
    collected: list[tuple[str, dict[str, str]]] = []
    for ext in extensions:
        prompts = ext.default_prompt()
        if prompts is None:
            continue
        if not isinstance(prompts, dict):
            raise ValueError(
                f"Extension '{ext.name}' default_prompt() must return a dict of "
                f"language -> prompt or None, got {type(prompts).__name__}"
            )
        if not prompts:
            raise ValueError(
                f"Extension '{ext.name}' default_prompt() must include at least one "
                "language (return None to provide no prompt)"
            )
        for lang, text in prompts.items():
            if not isinstance(lang, str) or not isinstance(text, str):
                raise ValueError(
                    f"Extension '{ext.name}' default_prompt() must map str languages "
                    f"to str prompts, got {lang!r}: {type(text).__name__}"
                )
        collected.append((ext.name, dict(prompts)))
    return collected


def _validate_names(extensions: list[Extension]) -> None:
    """`name` が設定済み・一意で、経路に使える形かつ予約名でないことを検証する。

    `name` はダッシュボードの URL パス・ハッシュ・静的ディレクトリ名へそのまま
    埋まるため、形の検査は経路を申告する拡張だけでなく全拡張に課す（`name` が
    後からダッシュボードへ出るようになったときに、名前の変更を強いられないため）。

    Raises:
        ValueError: `name` が未設定・空文字・非文字列の場合、`_EXTENSION_NAME_RE` に
            合わない場合、`RESERVED_EXTENSION_NAMES` の名前を使った場合、または
            重複している場合。
    """
    seen: set[str] = set()
    for ext in extensions:
        name = getattr(ext, "name", "")
        if not isinstance(name, str) or not name.strip():
            raise ValueError(
                f"Extension {type(ext).__name__} must define a non-empty 'name'"
            )
        if not _EXTENSION_NAME_RE.match(name):
            raise ValueError(
                f"Extension name '{name}' must match {_EXTENSION_NAME_RE.pattern} "
                "(it is used as-is in dashboard URLs and hashes)"
            )
        if name in RESERVED_EXTENSION_NAMES:
            reserved = ", ".join(sorted(RESERVED_EXTENSION_NAMES))
            raise ValueError(
                f"Extension name '{name}' is reserved by the core (reserved: {reserved})"
            )
        if name in seen:
            raise ValueError(f"Duplicate extension name: '{name}'")
        seen.add(name)


def _validate_display_names(extensions: list[Extension]) -> None:
    """`display_name()` が `None` か空でない文字列を返すことを検証する。

    Raises:
        ValueError: 空文字・空白だけ・文字列以外を返した場合。
    """
    for ext in extensions:
        value = ext.display_name()
        if value is None:
            continue
        if not isinstance(value, str) or not value.strip():
            raise ValueError(
                f"Extension '{ext.name}' display_name() must return None or a non-empty string"
            )


def extension_display_name(ext: Extension) -> str:
    """拡張の表示名を返す（`display_name()` が `None` なら `name`）。"""
    value = ext.display_name()
    return value if value is not None else ext.name


def is_official_extension(ext: Extension) -> bool:
    """公式拡張パック（`lilla_core.extensions.` の下）の拡張かを返す。"""
    return type(ext).__module__.startswith(_OFFICIAL_EXTENSION_PACKAGE_PREFIX)


def _validate_required(
    extensions: list[Extension], method_name: str, label: str, available: set[str]
) -> None:
    """各拡張の「要求側の申告」が、誰かの提供またはコア確定の名前で満たされることを検証する。

    `required_env_fields()` / `required_tool_context_keys()` の 2 つが同じ形で使う。存在の検査だけを行い、提供側の並び順は問わない。

    Args:
        extensions: ロード順に並んだ拡張のリスト。
        method_name: 要求する名前のリストを返すメソッド名。
        label: 例外メッセージに出す種類名（例: `"config section"`）。
        available: 提供済みの名前とコア確定の名前を合わせた集合。

    Raises:
        ValueError: 誰も提供しておらず、コア確定の名前でもない名前を要求した場合。
    """
    for ext in extensions:
        for key in getattr(ext, method_name)():
            if key not in available:
                raise ValueError(
                    f"Extension '{ext.name}' requires {label} '{key}', "
                    "but no loaded extension provides it"
                )


def _requires_of(ext: Extension) -> tuple[str, ...]:
    """拡張の `requires` を検証して返す。

    Raises:
        ValueError: `requires` が文字列のタプル / リストでない場合。
    """
    requires = getattr(ext, "requires", ())
    if not isinstance(requires, (tuple, list)) or not all(
        isinstance(name, str) for name in requires
    ):
        raise ValueError(
            f"Extension '{ext.name}' must define 'requires' as a tuple of "
            f"extension names, got {requires!r}"
        )
    return tuple(requires)


def _validate_requires(extensions: list[Extension]) -> None:
    """`requires` が指す拡張がロード済みで、かつ自分より前に並んでいることを検証する。

    `on_message` の連鎖・`setup()` の await 順・`tool_roots()` の探索順は「ロード順」に
    依存する。`load_extensions()` は `_sort_by_requires()` で並べ替えてから登録するため
    ここは必ず通る。`set_extensions()` を直接呼ぶ場合（テストなど）は渡した順のまま検証する。

    Args:
        extensions: ロード順に並んだ拡張のリスト。

    Raises:
        ValueError: `requires` が文字列のタプル / リストでない場合、依存先が
            ロードされていない場合、または依存先が自分より後ろに並んでいる場合。
    """
    position = {ext.name: index for index, ext in enumerate(extensions)}
    for index, ext in enumerate(extensions):
        for name in _requires_of(ext):
            if name not in position:
                raise ValueError(
                    f"Extension '{ext.name}' requires extension '{name}', "
                    "but it is not loaded"
                )
            if position[name] >= index:
                raise ValueError(
                    f"Extension '{ext.name}' requires extension '{name}', "
                    "which must be loaded before it"
                )


def _sort_by_requires(
    extensions: list[Extension], disabled: frozenset[str] = frozenset()
) -> list[Extension]:
    """`requires` を見て、依存先が先に来るよう `extensions` を並べ替える。

    トポロジカルソートで、依存関係で前後が決まらない拡張どうしは名前の昇順にする
    （まだ置いていない拡張のうち、依存先がすべて置き済みのものから名前の最も小さい
    ものを順に取る）。ディレクトリの列挙順には依らない。

    `Extension` 以外の要素が混じっていたら並べ替えずにそのまま返す（型の検査と
    エラーは `set_extensions()` に任せる）。

    Args:
        extensions: 読み込んだ拡張。
        disabled: `enabled: false` で止めている拡張の名前（エラーメッセージ用）。

    Returns:
        並べ替えた `extensions`。

    Raises:
        ValueError: `requires` の形が不正な場合、依存先が読み込まれていない場合
            （ディレクトリが無い・`enabled: false`）、または `requires` が循環している
            場合（どれも関係する拡張名を含む）。
    """
    if not all(isinstance(ext, Extension) for ext in extensions):
        return list(extensions)

    known = {ext.name for ext in extensions}
    requires = {id(ext): _requires_of(ext) for ext in extensions}
    for ext in sorted(extensions, key=lambda e: e.name):
        for name in requires[id(ext)]:
            if name in known:
                continue
            if name in disabled:
                raise ValueError(
                    f"Extension '{ext.name}' requires extension '{name}', but '{name}' is "
                    f"disabled ('enabled: false' in {EXTENSIONS_DIR}/{name}/{EXTENSION_YAML})"
                )
            raise ValueError(
                f"Extension '{ext.name}' requires extension '{name}', but it is not loaded. "
                f"Add ${{CONFIG_ROOT}}/{EXTENSIONS_DIR}/{name}/{EXTENSION_YAML}"
            )

    placed: set[str] = set()
    pending = sorted(extensions, key=lambda e: e.name)
    ordered: list[Extension] = []
    while pending:
        ready = next(
            (ext for ext in pending if all(name in placed for name in requires[id(ext)])),
            None,
        )
        if ready is None:
            raise ValueError(
                f"Extension 'requires' has a cycle: {_describe_cycle(pending, requires)}"
            )
        pending.remove(ready)
        ordered.append(ready)
        placed.add(ready.name)
    return ordered


def _describe_cycle(
    pending: list[Extension], requires: dict[int, tuple[str, ...]]
) -> str:
    """置けずに残った拡張から循環を 1 つたどり、`a -> b -> a` の形で返す。

    残った拡張はどれも未配置の依存先を持つため、先頭から「未配置の最初の依存先」を
    たどれば必ずどこかで同じ拡張に戻る。
    """
    by_name = {ext.name: ext for ext in pending}
    path: list[str] = []
    current = pending[0]
    while current.name not in path:
        path.append(current.name)
        current = next(by_name[name] for name in requires[id(current)] if name in by_name)
    cycle = path[path.index(current.name):]
    return " -> ".join([*cycle, current.name])


def _validate_dashboard_routes(
    ext: Extension, method_name: str, prefix: str
) -> list[DashboardRoute]:
    """1 拡張分の HTTP ルート申告を検証して返す。

    パスは `prefix` 自身か、`prefix` の直下（`prefix + "/"` 始まり）のみ許可する。
    前方一致だけだと `name = "foo"` の拡張が `/api/foobar` を申告できてしまうため、
    区切りまで見る。

    Args:
        ext: 申告した拡張。
        method_name: 申告を返すメソッド名（`"dashboard_routes"` など）。
        prefix: 許可するパスの接頭辞（`"/api/google-oauth"` など）。

    Returns:
        検証済みの `DashboardRoute` のリスト（申告順）。

    Raises:
        ValueError: 戻り値がリストでない、要素が `DashboardRoute` でない、または
            パスが `prefix` 配下でない場合。
    """
    routes = getattr(ext, method_name)()
    if not isinstance(routes, (list, tuple)):
        raise ValueError(
            f"Extension '{ext.name}' must return a list from {method_name}(), "
            f"got {type(routes).__name__}"
        )
    validated: list[DashboardRoute] = []
    for route in routes:
        if not isinstance(route, DashboardRoute):
            raise ValueError(
                f"Extension '{ext.name}' must return DashboardRoute instances from "
                f"{method_name}(), got {type(route).__name__}"
            )
        if route.path != prefix and not route.path.startswith(f"{prefix}/"):
            raise ValueError(
                f"Extension '{ext.name}' declared dashboard route '{route.path}', "
                f"which is outside its allowed prefix '{prefix}'"
            )
        validated.append(route)
    return validated


def _collect_dashboard(
    extensions: list[Extension],
) -> tuple[
    list[DashboardPageEntry],
    list[DashboardStaticMount],
    list[DashboardRoute],
    list[DashboardRoute],
]:
    """全拡張のダッシュボード申告を集め、経路を導出して検証する。

    経路の導出規則はコアだけが持ち、ホストは戻り値を読むだけにする。並び順は
    ロード順（`load_extensions()` が `requires` で並べ替えた順）。

    Args:
        extensions: ロード順に並んだ拡張のリスト。

    Returns:
        `(ページ一覧, 静的配信の一覧, セッションルート, 公開ルート)`。

    Raises:
        ValueError: `dashboard_page()` が `DashboardPage` でも `None` でもない場合、
            ページを出すのに `dashboard_static_dir()` を返さない場合、または
            申告したルートのパスが許可された接頭辞の外にある場合。
    """
    pages: list[DashboardPageEntry] = []
    mounts: list[DashboardStaticMount] = []
    routes: list[DashboardRoute] = []
    public_routes: list[DashboardRoute] = []

    for ext in extensions:
        page = ext.dashboard_page()
        if page is not None and not isinstance(page, DashboardPage):
            raise ValueError(
                f"Extension '{ext.name}' must return a DashboardPage or None from "
                f"dashboard_page(), got {type(page).__name__}"
            )

        static_dir = ext.dashboard_static_dir()
        if page is not None and static_dir is None:
            raise ValueError(
                f"Extension '{ext.name}' declares a dashboard page but no "
                f"dashboard_static_dir(); the page's '{DASHBOARD_PAGE_MODULE}' "
                "would be missing"
            )

        if page is not None:
            pages.append(DashboardPageEntry.from_page(ext.name, page))

        if static_dir is not None:
            directory = Path(static_dir)
            if not directory.is_dir():
                logger.warning(
                    "Dashboard static dir of extension '%s' does not exist: %s",
                    ext.name,
                    directory,
                )
            mounts.append(
                DashboardStaticMount(
                    name=ext.name,
                    url_prefix=_dashboard_static_url(ext.name),
                    directory=directory,
                )
            )

        routes.extend(
            _validate_dashboard_routes(
                ext, "dashboard_routes", _dashboard_api_prefix(ext.name)
            )
        )
        public_routes.extend(
            _validate_dashboard_routes(
                ext, "dashboard_public_routes", _dashboard_public_prefix(ext.name)
            )
        )

    return pages, mounts, routes, public_routes


def _http_routes_overlap(a: tuple[str, str], b: tuple[str, str]) -> bool:
    """2 つの `(メソッド, パス)` が同じ経路を取り合うかを返す。

    パスはテンプレートの文字列として完全一致で比べる。メソッドは一致するか、
    どちらかが `*`（全メソッド）なら重なるとみなす。サーバーは GET のルートに
    HEAD も自動で載せるため、HEAD は GET と同じものとして比べる。
    """
    if a[1] != b[1]:
        return False
    method_a = "GET" if a[0] == "HEAD" else a[0]
    method_b = "GET" if b[0] == "HEAD" else b[0]
    return method_a == method_b or "*" in (method_a, method_b)


def _collect_http_routes(extensions: list[Extension]) -> list[HttpRoute]:
    """全拡張の共有 HTTP サーバー向けルート申告を集めて検証する。

    Args:
        extensions: ロード順に並んだ拡張のリスト。

    Returns:
        検証済みの `HttpRoute` のリスト（ロード順・申告順）。

    Raises:
        ValueError: 戻り値がリストでない、要素が `HttpRoute` でない、または
            コアのルート・他の（あるいは自分の）申告とメソッド・パスが重なる場合。
    """
    claimed: list[tuple[tuple[str, str], str]] = [
        (key, "the core") for key in sorted(CORE_HTTP_ROUTES)
    ]
    collected: list[HttpRoute] = []
    for ext in extensions:
        routes = ext.http_routes()
        if not isinstance(routes, (list, tuple)):
            raise ValueError(
                f"Extension '{ext.name}' must return a list from http_routes(), "
                f"got {type(routes).__name__}"
            )
        for route in routes:
            if not isinstance(route, HttpRoute):
                raise ValueError(
                    f"Extension '{ext.name}' must return HttpRoute instances from "
                    f"http_routes(), got {type(route).__name__}"
                )
            key = (route.method, route.path)
            for other_key, owner in claimed:
                if _http_routes_overlap(key, other_key):
                    raise ValueError(
                        f"HTTP route {route.method} {route.path} of extension "
                        f"'{ext.name}' conflicts with {other_key[0]} {other_key[1]} "
                        f"of {owner}"
                    )
            claimed.append((key, f"extension '{ext.name}'"))
            collected.append(route)
    return collected


def _collect_file_storages(extensions: list[Extension]) -> dict[str, Any]:
    """各拡張の `file_storages()` をまとめ、名前の形と値の型を検証する。

    Raises:
        ValueError: 名前の形が不正な場合、または拡張どうしで名前が重なった場合。
        TypeError: 値が `FileStorage` のインスタンスでない場合。
    """
    from lilla_core.core.file_storage import FileStorage

    merged = _merge_unique(extensions, "file_storages", "file storage")
    for name, storage in merged.items():
        if not isinstance(name, str) or not _EXTENSION_NAME_RE.fullmatch(name):
            raise ValueError(
                f"File storage name {name!r} must match {_EXTENSION_NAME_RE.pattern}"
            )
        if not isinstance(storage, FileStorage):
            raise TypeError(
                f"File storage '{name}' must be a FileStorage instance, "
                f"got {type(storage).__name__}"
            )
    return merged


def _is_valid_notes_directory_name(name: Any) -> bool:
    """`name` がノートのパスの 1 要素として正しい形か（`notes/paths.py` の `normalize_path` と同じ規則）。

    コア本体は notes のパッケージを import しないため、要素 1 つ分の規則をここにも持つ
    （同じ規則であることは notes のテストで突き合わせる）。正規化前提の比較ができるよう、
    NFC 正規化で変わる名前も拒否する。
    """
    return (
        isinstance(name, str)
        and name not in ("", ".", "..")
        and unicodedata.normalize("NFC", name) == name
        and len(name) <= _NOTES_MAX_SEGMENT_CHARS
        and "/" not in name
        and "\\" not in name
        and not _NOTES_CONTROL_RE.search(name)
        and name == name.strip()
    )


def _collect_notes_directories(extensions: list[Extension]) -> dict[str, dict[str, str]]:
    """各拡張の `notes_directories()` を検証し、ロード順に 1 つへまとめる。

    Raises:
        ValueError: 戻り値が `dict` でない場合、名前の形が不正な場合、用途が
            `ja` / `en` の空でない文字列の組でない場合、または拡張どうし（notes を含む）で
            名前が重なった場合。
    """
    merged: dict[str, dict[str, str]] = {}
    owners: dict[str, str] = {}
    for ext in extensions:
        declared = ext.notes_directories()
        if not isinstance(declared, dict):
            raise ValueError(
                f"Extension '{ext.name}' notes_directories() must return a dict of "
                f"directory name -> usage, got {type(declared).__name__}"
            )
        for name, usage in declared.items():
            if not _is_valid_notes_directory_name(name):
                raise ValueError(
                    f"Extension '{ext.name}' notes_directories() declares an invalid "
                    f"directory name {name!r}: it must be a single notes path segment "
                    "(no '/', '\\', '.', '..', control characters, surrounding spaces; "
                    f"NFC; at most {_NOTES_MAX_SEGMENT_CHARS} characters)"
                )
            if (
                not isinstance(usage, dict)
                or set(usage) != _NOTES_DIRECTORY_LANGUAGES
                or not all(isinstance(text, str) and text.strip() for text in usage.values())
            ):
                raise ValueError(
                    f"Extension '{ext.name}' notes_directories() must map '{name}' to a "
                    "dict with non-empty str 'ja' and 'en' usages (and no other keys)"
                )
            if name in owners:
                raise ValueError(
                    f"Duplicate notes directory '{name}' declared by extensions "
                    f"'{owners[name]}' and '{ext.name}'"
                )
            owners[name] = ext.name
            merged[name] = {"ja": usage["ja"], "en": usage["en"]}
    return merged


def _core_tool_context_keys() -> frozenset[str]:
    """コアが実行時にツール context へ必ず注入するキーの集合を返す。

    LLM ツール側は `loaders/llm_tool_loader.py` の定義を正とし、`call_tool`（入れ子
    呼び出し用に各階層で作り直される）も含める。task ツール側は
    `CORE_TASK_CONTEXT_KEYS`。拡張の `tool_context_providers()` はこれらのキーを
    提供できない（コアの注入で静かに上書きされるのを防ぐため、ロード時に落とす）。
    循環 import を避けるため呼び出し時に読む。
    """
    from lilla_core.loaders.llm_tool_loader import _CORE_RUNTIME_CONTEXT_KEYS

    return _CORE_RUNTIME_CONTEXT_KEYS | CORE_TASK_CONTEXT_KEYS | {"call_tool"}


def set_extensions(extensions: list[Extension]) -> None:
    """拡張インスタンスのリストを検証してプロセスへ登録する。

    モジュールの import を伴わないため、テストから直接呼べる。
    `load_extensions()` は import 後にこの関数を呼ぶ。

    設定の差分（`config_model()` / `env_fields()`）もここでマージ・検証するが、
    `AppConfig` への合成そのものは行わない。プロセスの設定を差し替えるのは
    `load_extensions()` の役目で、テストが拡張を登録するだけで設定を壊さずに済む。

    Args:
        extensions: ロード順に並んだ `Extension` インスタンス。

    Raises:
        TypeError: `Extension` のインスタンスでない要素が含まれる場合、または
            `file_storages()` の値が `FileStorage` でない場合。
        ValueError: 名前または貢献キーが衝突している場合、`api_version` がこのコアの
            受け付ける契約バージョンでない場合、契約から外したメソッド
            （`config_models()` など）を上書きしている場合、`config_model()` が
            モデルクラス以外を返す・節名が識別子にならない場合、コア確定の
            `EnvConfig` フィールド名を提供した場合、`requires` の拡張が未ロードか
            自分より後ろに並んでいる場合、または誰も提供していない名前を
            `required_env_fields()` / `required_tool_context_keys()` が要求している場合、
            `locale_dirs()` のカタログが名前空間の規約に違反している場合、
            `default_prompt()` の形が不正（`dict` でない・空・文字列以外を
            含む）な場合、またはダッシュボードの申告（`name` の形・予約名・ルートのパス接頭辞・
            ページを出すのに静的ディレクトリが無い）が規約に違反している場合、
            共有 HTTP サーバーのルート申告がコアや他の拡張と重なる場合、
            `result_deliveries()` の配送関数が `(text, saved)` の 2 引数で
            呼べない形の場合、`file_storages()` の名前が不正・重複している場合、または
            `notes_directories()` の名前・用途が不正・重複している場合。
    """
    from lilla_core.core.config import core_env_field_names

    global _extensions, _pending_notes_directories

    for ext in extensions:
        if not isinstance(ext, Extension):
            raise TypeError(
                f"Expected an Extension instance, got {type(ext).__name__}"
            )
    _validate_names(extensions)
    _validate_display_names(extensions)
    _validate_api_versions(extensions)
    _validate_removed_methods(extensions)
    _validate_requires(extensions)

    config_models = _collect_config_models(extensions)
    settings_models = _collect_settings_models(extensions)
    env_fields = _merge_unique(
        extensions, "env_fields", "env field", reserved=core_env_field_names()
    )
    _validate_required(
        extensions,
        "required_env_fields",
        "env field",
        set(env_fields) | set(core_env_field_names()),
    )

    core_context_keys = _core_tool_context_keys()
    tool_context = _merge_unique(
        extensions,
        "tool_context_providers",
        "tool context provider",
        reserved=core_context_keys,
    )
    _validate_required(
        extensions,
        "required_tool_context_keys",
        "tool context key",
        set(tool_context) | set(core_context_keys),
    )
    deliveries = _merge_unique(
        extensions,
        "result_deliveries",
        "result delivery",
        reserved=_RESERVED_DELIVERY_CLIENT_TYPES,
    )
    _validate_delivery_signatures(extensions)
    prompts = _merge_lists(extensions, "client_prompt_providers", "client prompt provider")
    start_hooks = _merge_lists(
        extensions, "conversation_start_hooks", "conversation start hook"
    )
    notes_directories = _collect_notes_directories(extensions)
    _pending_notes_directories = notes_directories
    try:
        default_prompts = _collect_default_prompts(extensions)
    finally:
        _pending_notes_directories = None
    dashboard_pages, static_mounts, dash_routes, public_routes = _collect_dashboard(
        extensions
    )
    http_routes = _collect_http_routes(extensions)
    file_storages = _collect_file_storages(extensions)
    _validate_message_catalogs(extensions)

    _extensions = list(extensions)
    _config_models.clear()
    _config_models.update(config_models)
    _settings_models.clear()
    _settings_models.update(settings_models)
    _env_fields.clear()
    _env_fields.update(env_fields)
    _tool_context_providers.clear()
    _tool_context_providers.update(tool_context)
    _result_deliveries.clear()
    _result_deliveries.update(deliveries)
    _client_prompt_providers.clear()
    _client_prompt_providers.update(prompts)
    _conversation_start_hooks.clear()
    _conversation_start_hooks.update(start_hooks)
    _default_prompts.clear()
    _default_prompts.extend(default_prompts)
    _dashboard_pages.clear()
    _dashboard_pages.extend(dashboard_pages)
    _dashboard_static_mounts.clear()
    _dashboard_static_mounts.extend(static_mounts)
    _dashboard_routes.clear()
    _dashboard_routes.extend(dash_routes)
    _dashboard_public_routes.clear()
    _dashboard_public_routes.extend(public_routes)
    _http_routes.clear()
    _http_routes.extend(http_routes)
    _file_storages.clear()
    _file_storages.update(file_storages)
    _notes_directories.clear()
    _notes_directories.update(notes_directories)
    # ツールセットは `extension.yaml` 由来で、登録した拡張の組に結び付く。登録し直したら
    # 前の組のセットを残さない（`load_extensions()` が改めて据える）。
    _extension_tool_sets.clear()
    # 止めた拡張の名前も `extension.yaml` 由来で、同じく `load_extensions()` が改めて据える。
    _disabled_extension_names.clear()

    _clear_message_catalog_cache()


def _validate_message_catalogs(extensions: list[Extension]) -> None:
    """これから登録する拡張の UI 文言カタログを全ロケール分組み立てて検証する。

    カタログは `t()` がキーを引くまで読まれないため、ここで一度組み立てておかないと
    名前空間の規約違反が最初の文言参照（＝メッセージ処理の最中）まで表面化しない。
    他の貢献キーの検証と同じくグローバルを書き換える前に行うので、失敗しても
    壊れた登録は残らない。`ui/messages.py` はこのモジュールを import するので、
    循環 import を避けて関数内で遅延 import する。

    Args:
        extensions: これから登録する `Extension` インスタンス（ロード順）。

    Raises:
        ValueError: 拡張のカタログのトップレベルキーがその拡張の `name` と異なる場合、
            または拡張名がコアのカタログのトップレベルキーと衝突している場合。
    """
    from lilla_core.ui import messages

    messages.validate_catalogs(get_locale_dirs(extensions))


def _clear_message_catalog_cache() -> None:
    """UI 文言カタログのキャッシュを捨てる。

    合成カタログは登録済み拡張の `locale_dirs()` に依存するため、登録内容が
    変わったら捨てる必要がある。`ui/messages.py` はこのモジュールを import
    するので、循環 import を避けて関数内で遅延 import する。
    """
    from lilla_core.ui import messages

    messages.clear_cache()


def reset_extensions() -> None:
    """登録済みの拡張をすべて捨てる（テスト用）。"""
    set_extensions([])


def _extension_of(module: ModuleType, module_path: str) -> Any:
    """モジュールが export する `extension` 属性を返す（無ければ `AttributeError`）。

    型の検査は `set_extensions()` が行うため、ここでは属性の有無だけを見る。
    """
    if not hasattr(module, EXTENSION_ATTR):
        raise AttributeError(
            f"Extension module '{module_path}' must export "
            f"a single '{EXTENSION_ATTR}' attribute"
        )
    return getattr(module, EXTENSION_ATTR)


@dataclass(frozen=True)
class ExtensionYaml:
    """`${CONFIG_ROOT}/extensions/<拡張名>/extension.yaml` 1 つ分の中身。

    Attributes:
        name: ディレクトリ名（＝拡張の `name`）。
        path: `extension.yaml` のパス。
        module: `module` に書いた import パス（省略なら `None`）。
        enabled: `enabled`（省略なら `True`）。
        config: `config` に書いた値（省略・`null` なら `None`）。
        tool_sets: `tool_sets` に書いた値（省略・`null` なら `None`。検証は
            `parse_extension_tool_sets()` が行う）。
        keys: `extension.yaml` に書かれていたトップレベルのキー（ファイルが無ければ空）。
    """

    name: str
    path: Path
    module: str | None
    enabled: bool
    config: Any
    keys: frozenset[str] = frozenset()
    tool_sets: Any = None

    @property
    def module_path(self) -> str:
        """読み込む import パス（`module` を省略したら公式拡張パックのパス）。"""
        if self.module is not None:
            return self.module
        return f"{_OFFICIAL_EXTENSION_PACKAGE_PREFIX}{self.name.replace('-', '_')}"


def extensions_dir(config_root: Path) -> Path:
    """拡張ごとのディレクトリを置く `${CONFIG_ROOT}/extensions` を返す。"""
    return Path(config_root) / EXTENSIONS_DIR


def read_extension_yaml(directory: Path) -> ExtensionYaml:
    """拡張のディレクトリから `extension.yaml` を読んで検証する。

    空のファイル（中身が無い・コメントだけ・`{}` だけ）はすべて既定値として受け付ける。

    Args:
        directory: `${CONFIG_ROOT}/extensions/<拡張名>` のディレクトリ。

    Returns:
        読み込んだ内容。

    Raises:
        ValueError: `extension.yaml` が無い・YAML として読めない・辞書でない・
            未知のキーがある・`module` / `enabled` の型が違う場合。
    """
    import yaml

    path = directory / EXTENSION_YAML
    if not path.is_file():
        if directory.name in BUILTIN_EXTENSIONS:
            return _builtin_default_entry(directory)
        raise ValueError(
            f"Extension directory {directory} has no {EXTENSION_YAML}. Every directory under "
            f"${{CONFIG_ROOT}}/{EXTENSIONS_DIR}/ must have one (copy the extension's config "
            f"template, or create an empty {EXTENSION_YAML}), or remove the directory"
        )
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ValueError(f"{path}: invalid YAML: {exc}") from exc
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise ValueError(f"{path}: the top level must be a mapping, got {type(data).__name__}")
    unknown = sorted(str(key) for key in data if key not in EXTENSION_YAML_KEYS)
    if unknown:
        raise ValueError(
            f"{path}: unknown top-level key(s): {', '.join(unknown)} "
            f"(allowed: {', '.join(sorted(EXTENSION_YAML_KEYS))})"
        )
    module = data.get("module")
    if module is not None and (not isinstance(module, str) or not module.strip()):
        raise ValueError(f"{path}: 'module' must be a non-empty string, got {module!r}")
    enabled = data.get("enabled", True)
    if not isinstance(enabled, bool):
        raise ValueError(f"{path}: 'enabled' must be true or false, got {enabled!r}")
    return ExtensionYaml(
        name=directory.name,
        path=path,
        module=module.strip() if isinstance(module, str) else None,
        enabled=enabled,
        config=data.get("config"),
        keys=frozenset(str(key) for key in data),
        tool_sets=data.get("tool_sets"),
    )


def _builtin_default_entry(directory: Path) -> ExtensionYaml:
    """`extension.yaml` を置いていないビルトイン拡張の既定の内容を返す。"""
    return ExtensionYaml(
        name=directory.name,
        path=directory / EXTENSION_YAML,
        module=None,
        enabled=True,
        config=None,
    )


def _with_builtin_extensions(config_root: Path, entries: list[ExtensionYaml]) -> list[ExtensionYaml]:
    """走査した `extension.yaml` にビルトイン拡張を足し、ビルトインの書き方を検証する。

    ディレクトリを置いていないビルトイン拡張は既定値で足す。ビルトイン拡張は
    無効化できず、モジュールも差し替えられないため、`extension.yaml` に `module` か
    `enabled: false` があれば落とす。

    Raises:
        ValueError: ビルトイン拡張の `extension.yaml` に `module` か `enabled: false` がある場合。
    """
    found = {entry.name for entry in entries}
    for entry in entries:
        if entry.name not in BUILTIN_EXTENSIONS:
            continue
        if "module" in entry.keys:
            raise ValueError(
                f"{entry.path}: '{entry.name}' is a built-in extension and its module "
                "cannot be changed. Remove 'module'"
            )
        if not entry.enabled:
            raise ValueError(
                f"{entry.path}: '{entry.name}' is a built-in extension and cannot be "
                "disabled. Remove 'enabled: false'"
            )
    root = extensions_dir(config_root)
    missing = [
        _builtin_default_entry(root / name) for name in BUILTIN_EXTENSIONS if name not in found
    ]
    return sorted([*entries, *missing], key=lambda entry: entry.name)


def scan_extension_dirs(config_root: Path) -> list[ExtensionYaml]:
    """`${CONFIG_ROOT}/extensions/` 直下のディレクトリをすべて読み、名前順に返す。

    直下のファイルと、`.` で始まるディレクトリ（`.git` など）は見ない。
    `extensions/` 自体が無ければ空のリストを返す。

    Raises:
        ValueError: `extension.yaml` を持たないディレクトリがある場合など
            （`read_extension_yaml()` を参照）。
    """
    root = extensions_dir(config_root)
    if not root.is_dir():
        return []
    return [
        read_extension_yaml(child)
        for child in sorted(root.iterdir(), key=lambda p: p.name)
        if child.is_dir() and not child.name.startswith(".")
    ]


def _import_extension(entry: ExtensionYaml) -> Any:
    """`extension.yaml` 1 つ分の拡張モジュールを import し、`extension` を返す。

    Raises:
        ValueError: `module` を省略したのに公式拡張パックに同じ名前の拡張が無い場合、
            または読み込んだ拡張の `name` がディレクトリ名と違う場合。
        ImportError: `module` を import できない場合。
        AttributeError: モジュールが `extension` 属性を持たない場合。
    """
    module_path = entry.module_path
    try:
        module = importlib.import_module(module_path)
    except ModuleNotFoundError as exc:
        if entry.module is None and exc.name == module_path:
            raise ValueError(
                f"{entry.path}: '{entry.name}' is not an official extension "
                f"({module_path} was not found). Set 'module' to the import path "
                "of the extension module"
            ) from exc
        raise
    ext = _extension_of(module, module_path)
    actual = getattr(ext, "name", None)
    if isinstance(ext, Extension) and actual != entry.name:
        raise ValueError(
            f"{entry.path}: the directory name '{entry.name}' must match the extension "
            f"name, but '{module_path}' defines '{actual}'. Rename the directory to "
            f"{EXTENSIONS_DIR}/{actual}/"
        )
    return ext


def _model_class_of(annotation: Any) -> list[type[BaseModel]]:
    """型注釈の中に現れる pydantic モデル（`X` / `X | None` / `list[X]` など）を返す。"""
    from typing import get_args

    from pydantic import BaseModel

    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        return [annotation]
    found: list[type[BaseModel]] = []
    for arg in get_args(annotation):
        found.extend(_model_class_of(arg))
    return found


def _unknown_config_keys(model: type[BaseModel], data: Any, location: str) -> list[str]:
    """`config` の値のうち、モデルに無いキーの場所（`config.a.b` の形）を集める。

    入れ子のモデル・モデルのリスト / 辞書の値もたどる。型の検査は pydantic に任せ、
    ここではキーの有無だけを見る（モデル側の `extra` の設定によらず未知キーを拾うため）。
    """
    if not isinstance(data, dict):
        return []
    fields = model.model_fields
    names: dict[str, Any] = {}
    for field_name, field in fields.items():
        names[field_name] = field
        if field.alias:
            names[field.alias] = field
    found: list[str] = []
    for key, value in data.items():
        here = f"{location}.{key}"
        field = names.get(key)
        if field is None:
            found.append(here)
            continue
        for sub in _model_class_of(field.annotation):
            if isinstance(value, dict):
                found.extend(_unknown_config_keys(sub, value, here))
            elif isinstance(value, list):
                for index, item in enumerate(value):
                    found.extend(_unknown_config_keys(sub, item, f"{here}[{index}]"))
    return found


def _extension_config_values(
    extensions: list[Extension], entries: dict[str, ExtensionYaml]
) -> dict[str, Any]:
    """各拡張の `extension.yaml` の `config` を検証し、`extensions:` 下の節名ごとに返す。

    Args:
        extensions: 登録した拡張。
        entries: 拡張名 -> 読み込んだ `extension.yaml`（無い拡張は含まない）。

    Returns:
        節名 -> `config` の値（書いていない拡張は含まない。既定値はモデル側）。

    Raises:
        ValueError: `config_model()` を持たない拡張に `config` を書いた場合、
            ダッシュボードで編集する設定の項目を書いた場合、未知のキーがある場合。
    """
    from lilla_core.core.config import extension_section_name

    values: dict[str, Any] = {}
    for ext in extensions:
        entry = entries.get(ext.name)
        if entry is None or entry.config is None:
            continue
        if not isinstance(entry.config, dict):
            raise ValueError(
                f"{entry.path}: 'config' must be a mapping, got {type(entry.config).__name__}"
            )
        settings = ext.settings_model()
        if settings is not None:
            managed = sorted(f"config.{key}" for key in entry.config if key in settings.model_fields)
            if managed:
                raise ValueError(
                    f"{entry.path}: these settings are managed in the dashboard (Extensions "
                    "page, stored in 'extension_settings') and must be removed: "
                    + ", ".join(managed)
                )
        model = ext.config_model()
        if model is None:
            if not entry.config:
                continue
            raise ValueError(
                f"{entry.path}: extension '{ext.name}' has no config, so 'config' must "
                "not be written"
            )
        unknown = _unknown_config_keys(model, entry.config, "config")
        if unknown:
            raise ValueError(f"{entry.path}: unknown config key(s): {', '.join(unknown)}")
        values[extension_section_name(ext.name)] = entry.config
    return values


def read_extension_config_values(
    config_root: Path, extensions: list[Extension]
) -> dict[str, Any]:
    """登録した拡張の `extension.yaml` の `config` を読み、節名ごとに返す。

    `lilla_core.testing.use_extensions()` のように、拡張を自分で渡して設定を合成する
    場合に使う。ディレクトリの無い拡張は既定値のまま（読み込みの規則は問わない）。

    Raises:
        ValueError: `extension.yaml` の内容が不正な場合（`_extension_config_values()`）。
    """
    entries: dict[str, ExtensionYaml] = {}
    for ext in extensions:
        directory = extensions_dir(config_root) / ext.name
        if directory.is_dir():
            entries[ext.name] = read_extension_yaml(directory)
    return _extension_config_values(extensions, entries)


def parse_extension_tool_sets(entry: ExtensionYaml) -> dict[str, list[str]]:
    """`extension.yaml` の `tool_sets` を検証し、セット名 → 要素の並びにして返す。

    形式は `lilla.yaml` の `tools.sets` と同じ（セット名 → ツール YAML の stem か
    `$セット名` の並び。値が空（`null`）なら空の並び）。セット名の規則も同じで、
    予約名の `main` は定義できない。参照の展開・循環・未ロードのツール名の検査は
    `loaders/llm_tool_loader.py` の `validate_tool_sets()` が行う。

    Args:
        entry: 読み込んだ `extension.yaml`。

    Returns:
        セット名 → 要素の並び（`tool_sets` を書いていなければ空）。

    Raises:
        ValueError: `tool_sets` が辞書でない・セット名が規則に合わない・`main` を
            定義している・要素の並びがリストでない・要素が空でない文字列でない場合。
    """
    from lilla_core.core.config import TOOL_SET_NAME_PATTERN

    raw = entry.tool_sets
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValueError(
            f"{entry.path}: 'tool_sets' must be a mapping of set name to tool list, "
            f"got {type(raw).__name__}"
        )
    sets: dict[str, list[str]] = {}
    for name, items in raw.items():
        if not isinstance(name, str) or not TOOL_SET_NAME_PATTERN.fullmatch(name):
            raise ValueError(
                f"{entry.path}: invalid tool set name {name!r}: "
                "use only ASCII letters, digits, '-' and '_'"
            )
        if name == RESERVED_TOOL_SET_NAME:
            raise ValueError(
                f"{entry.path}: tool set {name!r} is reserved; define it in tools.sets "
                "in lilla.yaml (reference this extension's sets there with '$')"
            )
        if items is None:
            items = []
        if not isinstance(items, list):
            raise ValueError(
                f"{entry.path}: tool set {name!r} must be a list, got {type(items).__name__}"
            )
        for item in items:
            if not isinstance(item, str) or not item:
                raise ValueError(
                    f"{entry.path}: tool set {name!r} entries must be non-empty strings, "
                    f"got {item!r}"
                )
        sets[name] = list(items)
    return sets


def set_extension_tool_sets(
    tool_sets: dict[str, dict[str, list[str]]],
    user_set_names: Iterable[str],
) -> None:
    """拡張が定義したツールセットを、名前の衝突を検査してから登録する。

    `set_extensions()` のあとに呼ぶ（登録し直すと空に戻るため）。

    Args:
        tool_sets: 拡張名 → `parse_extension_tool_sets()` の結果。登録済みの拡張の名前だけを
            渡す（止めてある拡張のセットは渡さない＝存在しないものとして扱う）。
        user_set_names: `lilla.yaml` の `tools.sets` のセット名。

    Raises:
        ValueError: 登録していない拡張のセットを渡した場合、またはセット名が
            `tools.sets` や他の拡張のセットと衝突している場合。
    """
    registered = {ext.name for ext in _extensions}
    user_names = set(user_set_names)
    owners: dict[str, str] = {}
    for ext_name, sets in tool_sets.items():
        if ext_name not in registered:
            raise ValueError(f"Tool sets given for an extension that is not loaded: {ext_name!r}")
        for set_name in sets:
            if set_name in user_names:
                raise ValueError(
                    f"Tool set {set_name!r} of extension {ext_name!r} conflicts with "
                    "tools.sets in lilla.yaml; rename one of them"
                )
            if set_name in owners:
                raise ValueError(
                    f"Tool set {set_name!r} is defined by both extension "
                    f"{owners[set_name]!r} and {ext_name!r}; rename one of them"
                )
            owners[set_name] = ext_name
    _extension_tool_sets.clear()
    _extension_tool_sets.update(
        {name: {k: list(v) for k, v in sets.items()} for name, sets in tool_sets.items()}
    )


def get_extension_tool_sets() -> dict[str, dict[str, list[str]]]:
    """拡張が定義したツールセットを「拡張名 → セット名 → 要素」で返す（コピー）。"""
    return {name: {k: list(v) for k, v in sets.items()} for name, sets in _extension_tool_sets.items()}


def read_extension_tool_sets(
    config_root: Path, extensions: list[Extension]
) -> dict[str, dict[str, list[str]]]:
    """登録した拡張の `extension.yaml` の `tool_sets` を読み、拡張名ごとに返す。

    `lilla_core.testing.use_extensions()` のように、拡張を自分で渡して登録する場合に使う。
    ディレクトリの無い拡張はセットを持たない。

    Raises:
        ValueError: `extension.yaml` や `tool_sets` の内容が不正な場合。
    """
    result: dict[str, dict[str, list[str]]] = {}
    for ext in extensions:
        directory = extensions_dir(config_root) / ext.name
        if directory.is_dir():
            sets = parse_extension_tool_sets(read_extension_yaml(directory))
            if sets:
                result[ext.name] = sets
    return result


def _dotenv_file_values() -> dict[str, str | None]:
    """カレントディレクトリの `.env` を読んで返す（無ければ空）。

    `core/config.py` を import すると拡張より先にコアのモジュールが読まれてしまうため、
    `EnvConfigSettingsSource` と同じファイルを python-dotenv で直接読む。
    """
    from dotenv import dotenv_values

    path = Path(_DOTENV_FILE)
    if not path.is_file():
        return {}
    return dotenv_values(path, encoding="utf-8")


def _reject_removed_env_var(file_values: dict[str, str | None]) -> None:
    """廃止した `LILLA_EXTENSIONS` が OS 環境変数か `.env` に残っていたら落とす（空でも）。

    黙って無視すると、移し忘れた拡張が読み込まれないまま起動してしまうため。
    """
    if _REMOVED_EXTENSIONS_ENV_VAR in os.environ or _REMOVED_EXTENSIONS_ENV_VAR in file_values:
        raise ValueError(
            f"The {_REMOVED_EXTENSIONS_ENV_VAR} environment variable is no longer supported. "
            f"{_MIGRATION_HINT} Remove {_REMOVED_EXTENSIONS_ENV_VAR} from the environment and .env"
        )


#: 旧設定が残っていたときのエラーに添える移行の案内。
_MIGRATION_HINT = (
    f"Extensions are now loaded from ${{CONFIG_ROOT}}/{EXTENSIONS_DIR}/<extension name>/"
    f"{EXTENSION_YAML} (write the settings under its 'config:'; copy the extension's config "
    "template to start). The built-in notes and memory extensions are still always loaded: "
    "add their directories only to change their settings (e.g. move extensions.notes into "
    "extensions/notes/extension.yaml)."
)


def _config_root(file_values: dict[str, str | None]) -> Path:
    """`CONFIG_ROOT` を返す。

    `EnvConfigSettingsSource` と同じく OS 環境変数を `.env` より優先し、どちらにも
    無ければ既定の `/app/config` を使う。
    """
    raw = os.environ.get("CONFIG_ROOT", file_values.get("CONFIG_ROOT"))
    return Path(raw if raw is not None else _DEFAULT_CONFIG_ROOT)


def removed_lilla_yaml_keys_message(path: Path, keys: Sequence[str]) -> str:
    """`lilla.yaml` に廃止したキーが残っていたときのエラーメッセージを組み立てる。

    `core/config.py` の YAML 読み込みも同じ文面を使う。
    """
    return (
        f"{path}: {', '.join(repr(key) for key in keys)} is no longer supported. "
        f"{_MIGRATION_HINT}"
    )


def _reject_removed_lilla_yaml_keys(config_root: Path) -> None:
    """`lilla.yaml` に `extension_modules` / `extensions:` が残っていたら落とす。

    拡張の import と設定の合成より前に走るため、`core/config.py` を使わずに
    `yaml.safe_load` で直接読む（ファイル全体はあとで設定の読み込みがもう一度読む）。
    """
    import yaml

    path = config_root / "lilla.yaml"
    if not path.is_file():
        return
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        return
    found = [key for key in REMOVED_LILLA_YAML_KEYS if key in data]
    if found:
        raise ValueError(removed_lilla_yaml_keys_message(path, found))


def load_extensions(config_root: Path | None = None) -> list[Extension]:
    """`${CONFIG_ROOT}/extensions/` の拡張を読み込んで登録し、設定を合成する。

    `extensions/` 直下のディレクトリはどれも `extension.yaml` を持たなければならず、
    `enabled: false` のものを除いて拡張を import する。ただしビルトイン拡張
    （`BUILTIN_EXTENSIONS`）はディレクトリや `extension.yaml` が無くても既定値で常に読み込み、
    `module` と `enabled: false` は書けない。`module` を省略したら
    公式拡張パックの `lilla_core.extensions.<名前>` を使う。読み込んだ拡張の `name` は
    ディレクトリ名と一致しなければならない。ロード順は `requires` から決める
    （`_sort_by_requires()`。依存先が先、前後が決まらないものは名前の昇順）。

    登録のあと、拡張が申告した YAML セクションと秘匿フィールドを
    `compose_config()` で `AppConfig` へ合成し（YAML セクションの値は各拡張の
    `extension.yaml` の `config:`）、`set_config()` でプロセスの設定に据える。
    続けて `extension.yaml` の `tool_sets` を `set_extension_tool_sets()` で登録する
    （`lilla.yaml` の `tools.sets` から `$セット名` で参照できる。`main` へは足さない）。

    コアの他の初期化（`get_config()` / コマンド・ツールのロード）より前に
    呼ぶこと。ここで組んだ設定インスタンスを以降の `get_config()` が返すため。
    `CONFIG_ROOT` の解決も、拡張より先にコアのモジュールを import しないよう
    `core/config.py` を使わずに行う（解決規則は同じ）。

    Args:
        config_root: 拡張を探す `CONFIG_ROOT`。`None` なら OS 環境変数 / `.env` /
            既定値（`/app/config`）から決める（テスト・スクリプト向けの引数）。

    Returns:
        ロード順に並んだ `Extension` インスタンスのリスト。

    Raises:
        ImportError: `module` を import できない場合。
        AttributeError: モジュールが `extension` 属性を持たない場合。
        TypeError: `extension` が `Extension` インスタンスでない場合。
        ValueError: 廃止した環境変数 `LILLA_EXTENSIONS`・`lilla.yaml` の
            `extension_modules` / `extensions:` が残っている場合、`extension.yaml` が
            無い・不正な場合（ビルトイン拡張の `module` / `enabled: false` を含む）、ディレクトリ名と `name` が違う場合、名前または貢献キーが
            衝突している場合、`requires` の依存先が無い・止めてある・循環している場合、
            `required_*()` が誰も提供しない名前を要求した場合、
            `default_prompt()` の形が不正な場合、または `tool_sets` が不正・
            セット名が衝突している場合。
        pydantic.ValidationError: 合成後のモデルで設定の検証に失敗した場合。
    """
    file_values = _dotenv_file_values()
    _reject_removed_env_var(file_values)
    root = Path(config_root) if config_root is not None else _config_root(file_values)
    _reject_removed_lilla_yaml_keys(root)

    entries = _with_builtin_extensions(root, scan_extension_dirs(root))
    enabled = [entry for entry in entries if entry.enabled]
    disabled = frozenset(entry.name for entry in entries if not entry.enabled)
    loaded = [_import_extension(entry) for entry in enabled]
    extensions = _sort_by_requires(loaded, disabled)

    # コアの他モジュールより先に拡張モジュールを import させるため、`config` の
    # import は拡張の import が終わったここまで遅らせる。
    from lilla_core.core.config import compose_config, set_config

    set_extensions(extensions)
    values = _extension_config_values(
        get_extensions(), {entry.name: entry for entry in enabled}
    )
    config = compose_config(get_config_models(), get_env_fields(), values)
    set_config(config)
    tool_sets = {entry.name: parse_extension_tool_sets(entry) for entry in enabled}
    set_extension_tool_sets(
        {name: sets for name, sets in tool_sets.items() if sets}, config.tools.sets
    )
    _disabled_extension_names.update(disabled)
    return get_extensions()


def get_disabled_extension_names() -> list[str]:
    """`load_extensions()` が `enabled: false` で読み込まなかった拡張の名前を昇順で返す。"""
    return sorted(_disabled_extension_names)


def log_loaded_extensions() -> None:
    """読み込んだ拡張と止めた拡張を INFO ログに出す。

    `load_extensions()` はログの設定（`setup_logging()`）より前に呼ばれ、その時点の
    ログは捨てられるため、読み込みの結果はログの設定のあとにこの関数で出す。
    読み込んだ拡張が無ければ `Extensions loaded`、止めた拡張が無ければ
    `Extensions disabled` の行は出さない。
    """
    extensions = get_extensions()
    if extensions:
        logger.info("Extensions loaded: %s", ", ".join(ext.name for ext in extensions))
    disabled = get_disabled_extension_names()
    if disabled:
        logger.info("Extensions disabled: %s", ", ".join(disabled))


def get_extensions() -> list[Extension]:
    """登録済み拡張のリストのコピーをロード順で返す。"""
    return list(_extensions)


def get_settings_models() -> dict[str, Any]:
    """全拡張の `settings_model()` を「拡張名 -> モデル」にまとめた dict のコピーをロード順で返す。"""
    return dict(_settings_models)


def get_config_models() -> dict[str, Any]:
    """全拡張の `config_model()` を「節名 -> モデル」にまとめた dict のコピーを返す。

    節名は各拡張の `name` から導いたもの（`extension_section_name()`）で、
    `compose_config()` へそのまま渡せる形。
    """
    return dict(_config_models)


def get_env_fields() -> dict[str, str]:
    """全拡張の秘匿フィールドのマージ済み dict のコピーを返す。"""
    return dict(_env_fields)


def get_startup_repos() -> list[StartupRepoFactory]:
    """全拡張の起動時リポジトリファクトリをロード順で連結して返す。"""
    factories: list[StartupRepoFactory] = []
    for ext in _extensions:
        factories.extend(ext.startup_repos())
    return factories


def get_tool_roots() -> list[Path]:
    """全拡張の追加ツール探索ディレクトリをロード順で連結して返す。"""
    roots: list[Path] = []
    for ext in _extensions:
        roots.extend(ext.tool_roots())
    return roots


def get_tool_config_roots() -> list[tuple[str, Path]]:
    """全拡張が同梱するツール YAML のディレクトリを `(拡張名, ディレクトリ)` でロード順に返す。

    拡張名は、同じ stem を複数の拡張が同梱していたときのエラーメッセージに使う。
    """
    roots: list[tuple[str, Path]] = []
    for ext in _extensions:
        roots.extend((ext.name, Path(root)) for root in ext.tool_config_roots())
    return roots


def get_locale_dirs(
    extensions: list[Extension] | None = None,
) -> list[tuple[str, Path]]:
    """拡張が同梱する UI 文言カタログのディレクトリを `(拡張名, ディレクトリ)` でロード順に返す。

    拡張名は、カタログのトップレベルキーと突き合わせる名前空間の検査に使う。

    Args:
        extensions: 対象の拡張。`None` なら登録済みのものを使う。`set_extensions()` が
            登録前の検証で「これから登録する拡張」を渡す。

    Returns:
        `(拡張名, ディレクトリ)` のリスト。
    """
    targets = _extensions if extensions is None else extensions
    dirs: list[tuple[str, Path]] = []
    for ext in targets:
        dirs.extend((ext.name, Path(directory)) for directory in ext.locale_dirs())
    return dirs


def get_command_packages() -> list[str]:
    """全拡張の追加コマンドパッケージをロード順で返す（重複は除く）。"""
    packages: list[str] = []
    for ext in _extensions:
        for package in ext.command_packages():
            if package not in packages:
                packages.append(package)
    return packages


def get_tool_context_providers() -> dict[str, ContextValueProvider]:
    """ツール実行 context プロバイダのマージ済み dict のコピーを返す。"""
    return dict(_tool_context_providers)


def build_tool_context() -> dict[str, Any]:
    """登録済みプロバイダを評価し、ツール実行 context の拡張由来部分を組み立てて返す。

    LLM ツール（`services/conversation_service.py`）と task ツール
    （`handlers/task_handler.py` / `commands/runtask.py`）の両方がこの結果を土台にし、
    そこへコア確定のキー（`client_type` / `discord_client` / `now` など）を重ねる。
    コアは登録内容を列挙するだけなので、ツール（＝必要なクライアント）が増えても
    本関数を編集する必要はない。1 つのプロバイダが失敗してもそのキーが欠けるだけで、
    他のプロバイダと呼び出し元の処理は妨げない。

    Returns:
        context キー名から、プロバイダの戻り値への dict。
    """
    context: dict[str, Any] = {}
    for name, provider in _tool_context_providers.items():
        try:
            context[name] = provider()
        except Exception as e:
            logger.debug("Skipped initialization of %s: %s", name, e)
    return context


def get_dashboard_pages() -> list[DashboardPageEntry]:
    """全拡張のダッシュボードページを、経路を導出済みの形でロード順に返す。

    ホストはこの一覧からナビとハッシュルーティングを組み立てる。経路の導出は
    コアに閉じているので、ホスト側で `name` から組み立て直さないこと。
    """
    return list(_dashboard_pages)


def get_dashboard_static_mounts() -> list[DashboardStaticMount]:
    """全拡張の静的ファイル配信先（URL 接頭辞とディレクトリ）をロード順に返す。"""
    return list(_dashboard_static_mounts)


def get_dashboard_routes() -> list[DashboardRoute]:
    """全拡張のセッション認証の内側に載せる HTTP ルートをロード順に返す。"""
    return list(_dashboard_routes)


def get_dashboard_public_routes() -> list[DashboardRoute]:
    """全拡張の認証の外側に載せる公開 HTTP ルートをロード順に返す。

    ホストはこれらを認証ミドルウェアの対象外として載せる。
    """
    return list(_dashboard_public_routes)


def get_http_routes() -> list[HttpRoute]:
    """全拡張の共有 HTTP サーバー向けルートをロード順に返す。"""
    return list(_http_routes)


def get_file_storage(name: str) -> FileStorage | None:
    """名前で保存先（`FileStorage`）を返す。無ければ `None`。"""
    return _file_storages.get(name)


def list_file_storages() -> dict[str, FileStorage]:
    """登録済みの保存先を「名前 → `FileStorage`」でロード順に返す（コピー）。"""
    return dict(_file_storages)


def get_notes_directories() -> dict[str, dict[str, str]]:
    """拡張が宣言した notes のトップレベルディレクトリを「名前 → 用途（ja / en）」でロード順に返す。

    `set_extensions()` の検証中（`default_prompt()` の収集中）は、これから登録する
    検証済みの宣言を返す。戻り値はコピーで、書き換えても登録内容には影響しない。
    """
    source = (
        _pending_notes_directories
        if _pending_notes_directories is not None
        else _notes_directories
    )
    return {name: dict(usage) for name, usage in source.items()}


def get_result_delivery(client_type: str) -> DeliveryFn | None:
    """`client_type` の結果配送関数を返す。未登録なら `None`。"""
    return _result_deliveries.get(client_type)


def get_client_prompt_providers(client_type: str) -> list[PromptProvider]:
    """`client_type` のクライアント固有プロンプトのプロバイダをロード順で返す。

    未登録なら空リスト。空の場合、呼び出し側はコアの内蔵デフォルト
    （`"discord"` のみ）へフォールバックする。
    """
    return list(_client_prompt_providers.get(client_type, []))


def get_default_prompts() -> list[tuple[str, dict[str, str]]]:
    """デフォルトのプロンプトを持つ拡張の「(拡張名, 言語 -> 本文)」をロード順で返す。

    `default_prompt()` が `None` の拡張は含めない。戻り値はコピーで、書き換えても
    登録内容には影響しない。
    """
    return [(name, dict(prompts)) for name, prompts in _default_prompts]


def get_conversation_start_hooks(client_type: str) -> list[ConversationStartHook]:
    """`client_type` の会話開始フックをロード順で返す。未登録なら空リスト。"""
    return list(_conversation_start_hooks.get(client_type, []))


async def run_setup_hooks(tools: Any, llm_tools: Any, bot: Any) -> None:
    """全拡張の `setup()` をロード順に await する。例外はそのまま伝播させる。

    `SetupContext` はここで 1 つだけ組み立て、全拡張へ同じインスタンスを渡す。
    `config` は呼び出し時点の `get_config()`（拡張の申告を合成済みのもの）。

    Args:
        tools: task ツールのレジストリ。
        llm_tools: LLM ツールのレジストリ。
        bot: Discord クライアント。
    """
    from lilla_core.core.config import get_config

    ctx = SetupContext(tools=tools, llm_tools=llm_tools, bot=bot, config=get_config())
    for ext in _extensions:
        await ext.setup(ctx)


async def dispatch_on_message(message: Any, bot: Any = None) -> bool:
    """全拡張の `on_message` をロード順に呼び、処理済みかどうかを返す。

    いずれかが `True` を返した時点で後続は呼ばない。例外が出た場合はその
    1 通の処理をそこで打ち切り（プロセスは落とさない）、ERROR ログと
    エラー通知チャンネルへ出したうえで `True` を返す。壊れたフックのまま
    通常の会話フローへ進むと原因を追いにくいため。

    Args:
        message: 受信した Discord メッセージ。
        bot: エラー通知に使う Discord クライアント。

    Returns:
        後続の標準処理を行わないなら `True`。
    """
    from lilla_core.core.error_notify import notify_error
    from lilla_core.ui.messages import t

    for ext in _extensions:
        try:
            if await ext.on_message(message):
                return True
        except Exception as e:
            logger.error(
                "Extension '%s' on_message failed: %s", ext.name, e, exc_info=True
            )
            await notify_error(bot, t("extension.on_message_error", name=ext.name), e)
            return True
    return False
