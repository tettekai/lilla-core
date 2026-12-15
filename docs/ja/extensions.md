# 拡張の基本

拡張は `lilla_core.core.extension.Extension` を継承し、必要なメソッドだけを
オーバーライドして、モジュールから `extension` 属性として 1 つだけ export します。
各メソッドは「何も貢献しない」デフォルトを持つため、コアは単体でも動き続けます。

```python
from lilla_core.core.extension import Extension


class MyExtension(Extension):
    name = "my-extension"

    def tool_context_providers(self):
        return {"my_client": get_my_client}

    async def setup(self, ctx):
        await start_my_http_server(ctx.llm_tools, ctx.tools, ctx.bot)


extension = MyExtension()
```

作った拡張は、`${CONFIG_ROOT}/extensions/<拡張名>/extension.yaml` を置いて読み込みます
（[下記](#拡張の読み込み)・[インストールと起動](getting-started.md#拡張を読み込んで起動する)）。

## 拡張の読み込み

コアは起動時に `${CONFIG_ROOT}/extensions/` 直下のディレクトリを 1 つずつ見て、拡張を
読み込みます。ディレクトリ名は拡張の `name` と同じにします。

```
${CONFIG_ROOT}/
  lilla.yaml
  extensions/
    notes/
      extension.yaml      # 空でもよい（すべて既定値）
    memory/
      extension.yaml
    my-extension/
      extension.yaml
      tools/              # 同梱ツールの上書き（任意。ツール契約を参照）
```

`extension.yaml` のトップレベルに書けるキーは次の 4 つだけです。

| キー | 内容 |
|------|------|
| `module` | 読み込むモジュールの import パス（`my_package.my_extension` など）。公式拡張パックの拡張は省略でき、省略すると `lilla_core.extensions.<名前のハイフンをアンダースコアにしたもの>` を読みます |
| `enabled` | `false` にすると読み込みません（既定 `true`）。中身（`module`・`config`・`tools/`）も見ません |
| `config` | この拡張の設定（`config_model()` のモデルの項目。[設定の合成](extension-config.md)） |
| `tool_sets` | この拡張のツールセット。形式は `lilla.yaml` の `tools.sets` と同じで、`lilla.yaml` から `$セット名` で参照します（[下記](#拡張のツールセットtool_sets)） |

```yaml
# ${CONFIG_ROOT}/extensions/my-extension/extension.yaml
module: my_package.my_extension
config:
  endpoint: http://localhost:9000
```

- `extensions/` 直下のディレクトリは、どれも `extension.yaml` が必須です。無ければ起動時に
  落ちます（ビルトイン拡張の `notes` / `memory` だけは例外で、無くてもかまいません）。直下のファイルと、`.` で始まるディレクトリは見ません
- 空の `extension.yaml`（空ファイル・コメントだけ・`{}`）は、すべて既定値として受け付けます
- トップレベルや `config` に未知のキーがあれば、場所を示して起動時に落ちます
- ディレクトリ名と拡張の `name` が違う・`module` を import できない・`module` を省略したのに
  公式拡張パックに同じ名前の拡張が無い、のどれも起動時に落ちます
- 設定ディレクトリは `sys.path` に加えません。`module` は、インストール済みのパッケージか
  `PYTHONPATH` の通った場所のものを書きます
- ノート置き場（[`notes`](notes.md)）とメモリ（[`memory`](memory.md)）はビルトイン拡張で、
  ディレクトリが無くても常に読み込まれ、既定値で動きます。置けばほかの拡張と同じように `config:` を
  読みます。無効にはできず、`extension.yaml` に `enabled: false` や `module` を書くと起動時に落ちます。
  `memory` は `notes` に依存します

公式拡張パックの拡張は、パッケージに `extension.yaml` の雛形を同梱しています
（`Extension.config_template_dir()` が返すディレクトリ。`lilla_core/extensions/<パッケージ名>/config_template/`）。
`extensions/<拡張名>/` へコピーして編集してください。

```bash
LILLA_CORE=$(python -c "import lilla_core, pathlib; print(pathlib.Path(lilla_core.__file__).parent)")
mkdir -p "$CONFIG_ROOT/extensions"
cp -r "$LILLA_CORE/extensions/files/config_template" "$CONFIG_ROOT/extensions/files"
```

自作の拡張でも、`config_template_dir()` で雛形のディレクトリを返しておくと、導入する人が
同じ手順でコピーできます（コアは読み込みには使いません）。

### 拡張のツールセット（`tool_sets`）

`extension.yaml` の `tool_sets` に、その拡張のツールをまとめたツールセットを書けます。
形式は `lilla.yaml` の [`tools.sets`](tools.md#ツールセットtoolssets) と同じ（セット名 →
ツール YAML の stem か `$セット名` の並び）です。

```yaml
# ${CONFIG_ROOT}/extensions/google-calendar/extension.yaml
config:
  calendars:
    - id: primary
      friendly_name: 個人のカレンダー
tool_sets:
  google-calendar:
    - llm_google_calendar_get
    - llm_google_calendar_create
```

使う側は、`lilla.yaml` の `tools.sets`（`main` を含む）に `$セット名` と 1 行書きます。
拡張のセットが `main` へ自動で足されることはありません。LLM に何を見せるかは、これまでどおり
`lilla.yaml` で決めます。細かく選びたいときは、ツールの stem を 1 つずつ書いてもかまいません。

```yaml
# lilla.yaml
tools:
  sets:
    main:
      - llm_current_datetime
      - $google-calendar
```

- セット名の規則は `tools.sets` と同じ（半角英数字と `-` `_`）です。予約名の `main` は
  拡張では定義できません
- 拡張のセットの中から、`tools.sets` のセットや他の拡張のセットを `$` で参照できます
- `tools.sets` や他の拡張のセットと名前が重なると、起動時に失敗します
- ロード済みでないツール名・未知のセットの参照・循環は、`tools.sets` と同じく起動時に
  検出します（どこからも参照されていないセットも検証します）
- `enabled: false` の拡張のセットは存在しないものとして扱います。参照していれば、未知の
  セットとして起動時に失敗します
- ツールを持つ公式拡張パックの拡張は、雛形に拡張名と同じ名前のセット（`$files`・
  `$google-calendar` など）を書いています。ツールの YAML を置かないツールは、セットからも
  外してください
- ビルトイン拡張（`notes` / `memory`）の雛形にはセットを書いていません。ビルトインの
  ディレクトリは置かないのが標準なので、セットは `lilla.yaml` の `tools.sets` に書きます
  （`config.example/lilla.yaml` に `notes` / `memory` のセットの例があります）。`tools.sets` に
  `notes` を書いたまま `extensions/notes/extension.yaml` の `tool_sets` にも `notes` を書くと、
  名前が重なって起動時に失敗します

## メソッド一覧

| メソッド | 用途 |
|----------|------|
| `startup_repos` | `on_ready` で初期化する追加リポジトリファクトリ |
| `on_message` | `on_message` の冒頭で呼ばれる。`True` を返すと以降の処理を止める |
| `setup` | `bot.start()` の前に await される起動処理（HTTP サーバー等）。引数は `SetupContext` 1 つ（`tools` / `llm_tools` / `bot` / `config`）で、フィールドの追加は既存の拡張を壊さない |
| `result_deliveries` | `!toolresult` の配送先を `client_type` ごとに指定。配送関数は返信本文と、保存済みの会話履歴の `SavedConversation`（`_id`・`time`）を受け取る（[下記](#結果の配送result_deliveries)） |
| `client_prompt_providers` | `client_type` ごとのシステムプロンプト追記。形は `{client_type: [プロバイダ, ...]}` の加算式で、複数の拡張が同じ `client_type` に足せる。コアがロード順に空行区切りで連結する。プロバイダは同期関数でも非同期関数でもよい（非同期なら await する） |
| `default_prompt` | この拡張のデフォルトのプロンプトを言語ごとに返す（`{"ja": ..., "en": ...}`。特定の言語は必須ではない。既定は `None`）。`client_type` によらず（`task` を除く）システムプロンプトへ入り、MongoDB の `extension_overrides` で拡張ごとに上書きできる（[拡張のデフォルトプロンプトと上書き](extension-prompt.md)） |
| `conversation_start_hooks` | 会話処理開始前に await される非同期フック。形は `{client_type: [フック, ...]}` でプロンプトと同じく加算式。各フックは `ConversationContext`（`client_type` / `client_state` / `discord_channel_id` / `llm_name`）1 つを受け取る |
| `tool_context_providers` | ツール実行 context への値の注入 |
| `tool_roots` | ツールの `.py` を探す追加ディレクトリ |
| `tool_config_roots` | 拡張が同梱する既定のツール YAML（`llm_*.yaml` / `task_*.yaml`）のディレクトリ。利用者は `${CONFIG_ROOT}/extensions/<拡張名>/tools/` に同じ stem の YAML で差分を重ねられ（トップレベルのキー単位。止めるなら `enabled: false`）、`${CONFIG_ROOT}/tools` に同じ stem を置くと起動時に失敗する（[ツール契約](tools.md#同梱ツールの上書き上級者向け)）。同梱したタスクのスケジュールと定期実行の有効・無効は MongoDB の `extension_overrides` の `tasks` で拡張ごとに上書きできる（[拡張のタスクの上書き](extension-task-override.md)） |
| `locale_dirs` | 拡張が同梱する UI 文言カタログ（`{locale}.yaml`）のディレクトリ。カタログのトップレベルキーはその拡張の `name` ただ 1 つでなければならない（[下記](#ロケールカタログ)） |
| `command_packages` | `@register_command` を探す追加パッケージ（[コマンドの実装と、Discord 以外からの実行](commands.md)） |
| `dashboard_page` | 観測用ダッシュボードへ足すタブ 1 つ（`DashboardPage(label, group)`）。`group` は `main`（常用ナビ）か `admin`（管理メニュー）。経路は申告せず `name` から導出する（[ダッシュボードへの差し込み](extension-dashboard.md)） |
| `dashboard_static_dir` | `/static/ext/{name}/` に載せる静的ファイルのディレクトリ。タブを出すなら直下に `page.js` を置く |
| `dashboard_routes` | セッション認証の内側に足す HTTP ルート（`DashboardRoute`）。パスは `/api/{name}` 配下のみ |
| `dashboard_public_routes` | 認証の外側に載せる公開ルート（OAuth の戻り先など）。パスは `/oauth/{name}` 配下のみ。`state` の検証は拡張側の責任 |
| `http_routes` | 共有 HTTP サーバー（ダッシュボードとは別ポート）に足すルート（`HttpRoute(method, path, handler, auth)`）。パスの接頭辞に制約は無く、`auth` は `bearer`（既定）/ `public` / `deferred`（[共有 HTTP サーバー](http-server.md)） |
| `notes_directories` | ノート置き場 `notes` で書き込むトップレベルディレクトリと用途（`ja` / `en`）を「名前 → 用途」で宣言する。宣言したディレクトリの配下だけに書ける（[ノート置き場](notes.md)） |
| `notes_watched_paths` | ノート置き場 `notes` で、変わったら差分を知らせてほしいファイルのパスを返す（非同期。コミットのたびに呼ぶ）（[ノート置き場](notes.md#申告されたファイルの変更の通知)） |
| `file_storages` | テキストファイルの保存先（`FileStorage` の実装）を「名前 → 実装」で申告する。利用側は `get_file_storage(name)` / `list_file_storages()` で引く（[保存先の共通インタフェース](file-storage.md)） |
| `config_model` | この拡張が足す YAML セクションのモデル 1 つ（足さないなら `None`）。置き場は `extensions.<name のハイフンをアンダースコアにしたもの>`（`google-oauth` なら `cfg.extensions.google_oauth`）（[設定の合成](extension-config.md)） |
| `settings_model` | ダッシュボードで編集する設定（設定の本体）のモデル 1 つ（持たないなら `None`）。MongoDB の `extension_settings` に保存し、`load_settings()` で処理ごとに読む。全項目に既定値が必要で、`config_model()` と同じ項目は持てない（[画面で管理する拡張の設定](extension-settings.md)） |
| `env_fields` | この拡張が `cfg.env` に足す秘匿フィールド |
| `required_env_fields` | 自分では提供しないが読む `cfg.env` のフィールド |
| `required_tool_context_keys` | 自分では提供しないが、自分のツールが読むツール context のキー |
| `config_template_dir` | `${CONFIG_ROOT}/extensions/<拡張名>/` の雛形のディレクトリ（`extension.yaml` を含む。既定 `None`）。導入する人がコピーして使う（[上記](#拡張の読み込み)） |
| `requires`（クラス属性） | 依存する拡張の名前。コアがそれらを自分より先にロードするよう並べ替える。ロードされていない・循環しているときは起動時に失敗する（[下記](#拡張どうしの依存)） |
| `api_version`（クラス属性） | この拡張が書かれた `Extension` 契約のバージョン。既定はコアの現在の `EXTENSION_API_VERSION` で、受け付けない値はロード時に失敗する（[下記](#拡張契約の互換性)） |

## 衝突ルール

貢献キーは **拡張どうし** で衝突してはいけません。`Extension.name`・YAML セクション名・
env フィールド名・ツール context のキー・結果配送の `client_type`・コマンド名・複数ルートに
またがる同名ツールファイル・共有 HTTP サーバーのメソッドとパス（コアのルートとの重なりも含む）・保存先（`file_storages`）の名前・notes のトップレベルディレクトリ（`notes_directories`）の名前の
いずれも、静かに勝者を決めず起動時に fail-fast します。
クライアント固有プロンプトと会話開始フックだけは設計上の例外で、`client_type` ごとの
リストをロード順に連結するため、複数の拡張が同じクライアントへ足せます。

`client_type="discord"` だけは扱いが 2 点異なります。システムプロンプトはコアが内蔵
デフォルトを持ち、拡張が 1 つも出していないときだけそれを使います。`!toolresult` の
配送はコアが持つため拡張は登録できません。

## 結果の配送（`result_deliveries`）

`!toolresult` は外部エージェントの結果からリラの返信を作り、依頼元のクライアントへ届けて
会話履歴にも残します。依頼元の `client_type` が `discord` 以外なら、拡張が
`result_deliveries()` で登録した配送関数へ渡します。

```python
from lilla_core.repository.conversation_repository import SavedConversation


async def deliver_via_ws(text: str, saved: SavedConversation) -> None:
    await broadcast({"id": saved.id, "time": saved.time.isoformat(), "content": text})


class MyClientExtension(Extension):
    name = "my-client"

    def result_deliveries(self):
        return {"my-client": deliver_via_ws}
```

- 配送関数の型は `DeliveryFn = Callable[[str, SavedConversation], Awaitable[None]]` です。
  `text` は届ける返信本文、`saved` はその返信を保存した会話履歴の `_id`（`saved.id`）と
  `time`（`saved.time`。UTC の timezone-aware な `datetime`）です
- コアは **保存してから** 配送関数を呼びます。呼ばれた時点で返信はすでに会話履歴にあり、
  `saved.id` / `saved.time` は `ConversationRepository.list_for_client()` が返す同じ項目の
  `_id` / `time` と一致します。クライアントは差分取得（`after_id`）と配送の両方で受け取り、
  `_id` で重複を除けます
- `(text, saved)` の 2 引数で呼べない形の配送関数（1 引数しか受け取らないものなど）は、
  ロード時に拡張名と `client_type` を示して失敗します。`*args` で受ける関数や 2 つ目の引数に
  既定値がある関数はそのまま読み込みます
- 配送関数が例外を投げても、保存済みの履歴は取り消しません（クライアントは差分取得で拾えます）
- 保存するタグは `toolresult` / `dirty` で、Discord のメッセージ情報は持ちません
- `discord` への配送はコアが持ち、送信したメッセージの ID を履歴に残す（`!cleardirty` 用）
  ため、従来どおり送信してから保存します。配送関数が未登録の `client_type` も Discord
  への配送になります

## ロケールカタログ

拡張は `locale_dirs()` で Discord に見せる文言のカタログも同梱できます。各ディレクトリには
コアと同じ命名の `{locale}.yaml`（`ja.yaml` / `en.yaml` など）を置き、カタログの
**トップレベルのキーはその拡張の `name` ただ 1 つ** でなければなりません。

```yaml
# ja.yaml（name = "lilla-habits" の拡張）
lilla-habits:
  notify:
    title: 今日の習慣
```

呼び出しは `t("lilla-habits.notify.title")` になります。コアが自動で prefix を付ける
ことはせず、YAML 上のキーと `t()` に書くキーは同じ文字列です。

- コアがコア自身のカタログへ拡張のカタログをロード順に重ねるため、解決順は従来どおり
  「`ui.locale` → `ja` → キー名そのもの」です。`ja.yaml` しか同梱していない拡張でも
  `ui.locale: en` で例外になりません
- 1 つの拡張が複数のディレクトリを返した場合は、その拡張のノードをロード順に浅く
  マージします（同じキーは後のディレクトリが勝ちます）
- トップレベルキーが拡張名と異なるカタログや、拡張名がコアのトップレベルキー
  （`selftest` など）と衝突している場合は、拡張の登録時に `ValueError` で fail-fast
  します（`t()` 自体は従来どおり例外を投げません）
- 存在しないディレクトリは WARNING を出して（ロケールごとに 1 回）読み飛ばし、
  壊れた YAML は ERROR ログを出してそのロケール分だけ空として扱います

## `client_state`

`run_conversation()` を自分で呼ぶクライアント拡張は、任意のオブジェクトを
`client_state` として渡せます（接続中ソケットの集合など）。コアは中身を解釈せず、
フックには `ConversationContext.client_state` として、LLM ツールには context の
`client_state` キーとしてそのまま渡します。

## ツールの事前実行（`pre_tool_calls`）

`run_conversation()` を自分で呼ぶクライアント拡張は、LLM に応答させる前に決まったツールを
実行させたいとき、`pre_tool_calls` に実行するツールと引数を並べて渡せます。LLM にツールを
呼ぶかどうかを判断させず、呼び出し側が実行するツールを明示したい場面（タイマーの区間が
切り替わったら照明をつける、など）向けです。

```python
reply = await run_conversation(
    llm_tools,
    client_type="my-client",
    pre_tool_calls=[
        {"tool": "llm_workroom_climate", "args": {}},  # args は省略可
    ],
)
```

- 書かれた順に 1 件ずつ実行し、結果をシステムプロンプトの末尾に次の形の節として足してから
  通常のツールループに入ります。LLM が自分でツールを呼んだときの形（assistant のツール呼び出しと
  ツールの結果のメッセージ）は真似しません。プロバイダーごとに異なる推論フィールド
  （DeepSeek の thinking モードの `reasoning_content` など）の送り返しの要求に左右されないためです

  ```
  <pre_tool_results note="この応答の前にシステムが実行済み。…">
  <tool_result name="llm_workroom_climate" arguments='{}'>
  （ツールの結果）
  </tool_result>
  </pre_tool_results>
  ```

  - `note` の文言は UI 文言カタログ（`conversation.pre_tool_results_note`）にあり、`ui.locale` で切り替わります
  - 中身は LLM がツールを呼んだときに `tool` メッセージへ入れるものと同じです
  - 結果・引数・ツール名に `pre_tool_results` / `tool_result` のタグがあっても節から抜け出せないよう無害化し、
    属性値の引用符は文字参照にします
  - 節は `build_system_prompt` の出力（最近のリアクションの節を含む）より後ろ、システムプロンプト全体の末尾に置きます。
    ツールループ・打ち切り時のまとめ・`final_reply_provider` の書き直しのどの LLM 呼び出しにも同じ節が付きます。
    事前実行のあるターンでは、システムプロンプトのうち節より後ろ（会話履歴）の前綴キャッシュが効かなくなります
- 実行できるのは、その会話で LLM に渡すツール（`allowed_tool_names` と
  `supported_client_type` で絞り込んだ後）だけです。専用の許可リストはありません
- 存在しない・その会話で使えないツール、`args` が dict でない・必須の引数が無い、
  要素の形が不正、実行中の例外は、例外にせずそのツールの結果としてエラー内容を
  同じ節に入れ、後続の事前実行も続けます
- `tool_call_notifier` を渡していれば、通常のツール呼び出しと同じく実行前に
  通知します（depth は 0）
- ツールループの往復回数の上限には数えません
- 実行したツール名は、resolver 型のプロバイダーのスクリプトに渡す `called_tool_names` に
  最初の LLM 呼び出しから含まれます（エラーで実行しなかったものは含みません）
- 結果はそのターンのシステムプロンプトにだけ入り、会話履歴（MongoDB）には保存しません。次のターンにも引き継ぎません
- `lilla_core.services.tool_loop.run_pre_tool_calls()` を直接呼ぶ場合、引数に `messages` はありません
  （`run_pre_tool_calls(pre_tool_calls, *, tools, llm_tools, context)`）。要素ごとの結果は戻り値の `entries` にあり、
  `format_pre_tool_results(entries)` で上の節にできます
- ツールなしの会話（`allowed_tool_names=[]`・`!disable_tools` 中など）では実行せず、
  WARNING ログを出して無視します

## 拡張どうしの依存

依存する拡張は、クラス属性 `requires` に名前を並べて宣言します。コアはロード時に
`requires` を見て、依存先が先に来るようにロード順を並べ替えます（メッセージフック・
`setup()`・ツールルートはこの順に処理されます）。依存関係で前後が決まらない拡張どうしは、
名前の昇順です。

依存先のディレクトリが無い（ロードされていない）とき、依存先を `enabled: false` で止めているとき、
または `requires` が循環しているときは、関係する拡張の名前を示したエラーで起動を止めます。

```python
class GoogleCalendarExtension(Extension):
    name = "lilla-google-calendar"
    requires = ("lilla-google-oauth",)  # extensions.lilla_google_oauth を読む依存もこれで表す

    def required_env_fields(self):
        return ["google_client_secret"]

    def required_tool_context_keys(self):
        return ["google_client"]
```

`requires` は「依存する拡張がロードされているか」を、`required_*` の各メソッドは
「自分が読む具体的なものを誰かが提供しているか」を検証します。汎用の `validate()` フックは
持たず、実行時の検査は `setup()` で行ってください。

## 信頼境界

`extension.yaml` で読み込むモジュールは同一プロセスで動く **信頼コード** です。
サンドボックスではありません。ツールを読み込むディレクトリも同じ扱いです
（[ツール契約](tools.md#ツールを読み込むディレクトリの信頼)）。

## 拡張契約の互換性

`lilla_core.core.extension.EXTENSION_API_VERSION` はこのコアが提供する `Extension`
契約のバージョン、`SUPPORTED_EXTENSION_API_VERSIONS` はロード時に受け付けるバージョンの
集合です。拡張は自分が書かれたバージョンを固定できます。

```python
from lilla_core.core.extension import EXTENSION_API_VERSION, Extension


class MyExtension(Extension):
    name = "my-extension"
    api_version = 2  # 省略すると EXTENSION_API_VERSION
```

宣言したバージョンを受け付けない場合、`load_extensions()` は拡張名と両方のバージョンを
示して失敗します。古い契約で書かれた拡張をそのまま読み込んで、起動後に壊れるのを
防ぐためです。現在のバージョンは 2 で、`config_models()` と `required_config_sections()` を
`config_model()` に置き換えました。廃止したメソッドのどちらかを定義したままの拡張は、
`api_version` を宣言していなくても、代わりの経路を示してロード時に失敗します。

契約を変えるときの方針:

- **非破壊（バージョンは上げない）**: `Extension` へのメソッド追加（必ず「何も貢献しない」
  既定を持たせる）、`*Context` データクラス（`SetupContext` / `ConversationContext`）への
  フィールド追加、参照関数やコア確定の context キーの追加
- **破壊的（`EXTENSION_API_VERSION` を上げる）**: メソッドのシグネチャや戻り値の形の変更、
  メソッド・`*Context` のフィールド・context キー・参照関数の削除や改名、フックが呼ばれる
  タイミングの変更。こうした変更は `CHANGELOG.md` に **BREAKING** として記録します
- 拡張パッケージは `lilla-core` をバージョン範囲で依存指定してください
  （例: `lilla-core>=0.3,<0.4`）。破壊的なコアのリリースを気付かず取り込まないためです

## 関連ページ

- [設定の合成](extension-config.md)
- [拡張のデフォルトプロンプトと上書き](extension-prompt.md)
- [拡張のタスクの上書き](extension-task-override.md)
- [画面で管理する拡張の設定](extension-settings.md)
- [ダッシュボードへの差し込み](extension-dashboard.md)
- [拡張のテストの書き方](extension-testing.md)
