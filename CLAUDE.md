# プロジェクト概要
Lilla のコアランタイム（`lilla-core`）。
AI エージェントを構築するための汎用基盤ライブラリ。Discord ボットとして常駐し、
メッセージを受け取って LLM（Ollama / OpenAI 互換）を呼び出し、tool_call ループ・
コマンド処理・返信を行う「エージェントとしての骨格」を提供する。

キャラクター設定・特定ドメイン専用のツール（外部サービス連携など）・用途特化の
HTTP サーバー（機械向けの Bearer API・WebSocket クライアントなど）といった、
利用者ごとに異なる要素はコアには含めない。そうした要素は `core/extension.py` の
`Extension` サブクラスと、起動時に読み込む拡張ごとの設定ディレクトリ `${CONFIG_ROOT}/extensions/<拡張名>/extension.yaml` を通じて
外部から拡張できるようにする（詳細は「拡張（`core/extension.py`）まとめ」節を参照）。

例外は **観測用ダッシュボード** で、これはコアが所有する。見せる中身（会話履歴・
ユーザーメモ・ログ・管理セッション）がすべてコアの状態であり、その観測窓を利用者
ごとに書き直す理由がないため。拡張は `dashboard_*()` の申告でここへタブと HTTP
ルートを足す。「サーバーを持たない」という以前の方針との線引きは
**「コアの状態を人が見る窓（コア所有）」か「用途特化のクライアント口（拡張所有）」か**
で、前者だけがコアに入る。

機械向けクライアントの **共有 HTTP サーバー**（`handlers/http_server.py`）もコアが持つが、
コアが載せるのは利用者に依らない枠（生存確認・自己診断 API・ツール実行 API・既定拒否の
Bearer 認証・CORS・拡張からのルート登録）だけ。クライアント固有のルート（メディア配信・WebSocket・
会話 API など）は拡張が `http_routes()` で申告して載せ、コアには持ち込まない。

もう 1 つの例外は **公式拡張パック**（`src/lilla_core/extensions/`）で、特定の外部サービス
連携（Google OAuth / Google Calendar / Google Drive）とコア単体で使える汎用の拡張（ノート置き場 `notes`・メモリ `memory`・ローカルファイル `files`・ウェブ検索 `web`・日記 `diary`）をコアのリポジトリに同梱している。ただしこれは
コア本体ではなく、外部の拡張と同じ `Extension` 契約だけで書いた拡張の実装で、
`${CONFIG_ROOT}/extensions/<拡張名>/extension.yaml` を置いたときだけ読み込まれる（`module` は省略できる。ビルトイン拡張は下記の例外）。コア本体（`extensions/` の外）から公式拡張パックを import しては
ならず、公式拡張パック内の拡張が必要とする配線も `Extension` のメソッドで表す（「拡張」と
「拡張パック」の使い分けは「開発ルール」の用語の項を参照）。

ノート置き場 `notes`（lilla-core#333）とメモリ `memory`（lilla-core#374。`requires = ("notes",)`）も、
**ビルトイン拡張**（`core/extension.py` の `BUILTIN_EXTENSIONS`）で、常に読み込み無効化できない。
ディレクトリや `extension.yaml` が無くてもエラーにせず `config` は既定値で動き、置いてあればほかの拡張と同じように
`config:` を読む。ビルトインの `extension.yaml` に `enabled: false` か `module` があれば起動時に落とす。

lilla-core は拡張が一切登録されていない状態でも Discord bot として単体で起動できる
ことを設計上の前提にしている。`Extension` の各メソッドは「何も貢献しない」
デフォルトを持ち、コアが拡張の有無に依存しないようにする。

# 開発ルール
- セキュリティ懸念事項があれば遠慮なく伝える（特にプロンプトインジェクションの危険がある場合など）
- コアの汎用範囲を超える要素（キャラクター設定・特定ドメイン専用ツール・特定クライアント
  専用の HTTP ルートなど）はこのリポジトリに持ち込まない。コアがそうした
  拡張側の情報を必要とする場合は、直接参照せず `core/extension.py` の `Extension`
  にメソッドを追加し、拡張する側でオーバーライドしてもらう形にする
  （観測用ダッシュボードだけは例外でコア所有。「プロジェクト概要」の線引きを参照）
- 「拡張」と「拡張パック」は次の意味で使い分ける（ドキュメント・docstring・コメント・
  テスト名・CHANGELOG・Issue / PR の文面すべてで同じ）
  - **拡張（Extension）**: `Extension` のサブクラス 1 つ（モジュールが export する
    `extension` 1 個）。例: `google-oauth`、`google-calendar`
  - **拡張パック（Extension Pack）**: 複数の拡張をまとめたもの。例: `lilla_core.extensions`
    （コアに同梱しているものは「公式拡張パック」/ official extension pack）
  - 1 つの拡張を「パック」と呼ばない。「公式パック」「pack」のような省略形も使わない
  - 既存のファイルには古い曖昧な呼び方が残っていることがある。まとめて直す作業はしないが、
    作業で追加・変更するファイルにそうした箇所があれば、その変更の中で上の呼び方に直す
- 関数には docstring を日本語で書く
- `logger.*()` / `raise` に渡すメッセージ文字列は英語で書く（docstring・コメントは日本語のまま）
- Discord に見える文言（コマンドの返信・ボタンのラベル・`notify_error` に渡す文脈など）は
  Python コードに直書きせず、`lilla_core/locales/{locale}.yaml` のカタログへ置き
  `lilla_core.ui.messages.t()` 経由で参照する。文言を足すときは同じ変更で `ja.yaml` と
  `en.yaml` の両方に入れること（対象外: logger / raise のメッセージ・コメント・docstring・
  システムプロンプト組み立て用の見出し・ツール SCHEMA の description）
- 利用者向けドキュメントは **日本語が正**、英語はその翻訳（AI 翻訳でよい）。手で直すのは
  日本語側で、同じ変更で英語側にも反映すること（`docs/` は下記の例外あり）。英語ファイルの
  先頭には、日本語版が正である旨と翻訳である旨を一行書く
  - 入口はリポジトリ直下: `README.ja.md`（正）と `README.md`（英訳。GitHub / PyPI の既定）。
    README に置くのは「何か・入れる・最低限動かす・詳細へのリンク」までで、詳細は `docs/` へ書く
  - 詳細はディレクトリで言語を分ける: `docs/ja/`（正）と `docs/en/`（英訳）。同じファイル名
    （ステム）で対にし、同じフォルダに `*.ja.md` を並べない。ロゴなど言語に依らない資産は
    `docs/` 直下に置く
  - `docs/` だけは英語側の反映のタイミングが上と異なる: 各 PR では `docs/ja/` だけを更新し、
    `docs/en/` は更新しなくてよい（ページの新設・削除・目次の更新も `docs/ja/` 側だけでよい）。
    `docs/en/` はリリース準備（`.github/workflows/release-prep.yml`）が起動する Claude Code
    Routine が、前回のリリースタグ以降の `docs/ja/` の差分を翻訳して別 PR で一括同期する。
    そのため `develop` 上では `docs/ja/` と `docs/en/` がずれていてよく、日英がそろっているのは
    `main` へのリリース時点を前提とする。`develop` 上の `docs/en/` は古い可能性があるため、
    ドキュメントを参照するときは `docs/ja/` を読むこと（README は対象外で、従来どおり同じ PR で
    日英とも更新する）
  - 目次は `docs/ja/README.md` / `docs/en/README.md`。ページを足したら目次にも相対リンクで
    足す。README から docs へ張るのはこの目次だけ（個別ページへ直リンクしない）
  - `README.md` は PyPI の説明文にそのまま載り相対パスが切れるため、README（日英とも）からの
    リンクと画像は GitHub の絶対 URL（`https://github.com/tettekai/lilla-core/blob/main/...`）で書く。
    `docs/` 内部は相対パスでよい

## 依存関係の管理ルール
- 本番依存: `pyproject.toml` の `[project.dependencies]`
- 開発・テスト依存: `pyproject.toml` の `[project.optional-dependencies.dev]`
- 新しい依存を追加するときは `pyproject.toml` を更新し、`pip install -e ".[dev]"` で反映する

## 設定管理ルール
- lilla-core 自体は `.env` / `lilla.yaml` の実体を持たない。`core/config.py` の `AppConfig`
  （pydantic-settings）が読み込みスキーマを定義するだけで、実ファイルは lilla-core を
  利用するアプリケーション側が `CONFIG_ROOT` 環境変数の指すディレクトリに用意する
- `lilla.yaml` の探索先（`CONFIG_ROOT`）は OS 環境変数と `.env` のどちらから指定してもよい
  （OS 環境変数が優先。どちらも無ければ既定 `/app/config`）。`EnvConfigSettingsSource` が
  解決した `env.config_root` を `settings_customise_sources()` がそのまま YAML パスの決定に
  使うため、`.env` にだけ `CONFIG_ROOT` を書いた場合でも同じディレクトリの `lilla.yaml` が
  読まれる
- 秘匿情報（token, secret, key, URI）は `.env` / OS 環境変数から読ませるフィールドとして
  `EnvConfig`（`cfg.env`）に定義し、`EnvConfigSettingsSource._VAR_NAMES` に OS 変数名を追加する
- 非秘匿の構造設定（URL, パス, モデル名など）は `lilla.yaml` と同じネスト構造のセクション
  モデル（`DiscordConfig` / `PathsConfig` / `LlmConfig` など）に定義する。YAML のキー名と
  フィールド名は必ず一致させる（フラット名への変換層は持たない）
- コア確定の設定項目を追加・変更したときは `core/config.py` の `AppConfig` を更新すること。
  `.env.example` / `config.example/lilla.yaml` の実体は利用側アプリケーションにあるため、
  そちらの更新が必要なことを合わせて伝える
- Discord に見せる文言のロケールは `ui.locale`（既定 `ja`）で切り替える。カタログの無い
  ロケール名を書いても起動は落とさず、`ja` へフォールバックする
- 「人間側の今日 / いま」のタイムゾーンは `ui.timezone`（IANA 名。既定は未指定）で決める。
  未指定なら OS のローカルタイムゾーン、文字列を書けばそのタイムゾーンだけを使う。
  ロケールと違いフォールバックせず、空文字や `ZoneInfo` が受け付けない名前は起動時に落とす。
  新しく「今日」「いま」を扱うコードは `date.today()` / `datetime.now()` を直接書かず、
  `utils/datetime_utils.py` の `local_now()` / `local_timezone()` を通すこと
- コアの汎用範囲を超える固有の設定フィールド（特定の外部サービス連携など）は `AppConfig` に
  追加しない。拡張する側が `Extension.config_model()`（セクションモデル 1 つ。節名は申告せず
  `name` のハイフンをアンダースコアにしたもの＝`core/config.py` の `extension_section_name()`）と
  `Extension.env_fields()`（`EnvConfig` のフィールド名 → OS 環境変数名）で申告し、
  `load_extensions()` が `core/config.py` の `compose_config()` で 1 つの `AppConfig` へ合成する。
  拡張の設定の値は `lilla.yaml` ではなく、その拡張の `${CONFIG_ROOT}/extensions/<拡張名>/extension.yaml` の
  `config:` に書き（`load_extensions()` が読んで `compose_config()` の `extension_values` に渡す）、
  合成後は `cfg.extensions.<節名>` で読む（トップレベルの `cfg.<節名>` は作らない）。
  `lilla.yaml` の `extension_modules` とトップレベルの `extensions:` は lilla-core#420 で廃止し、
  残っていれば移行先を示して起動時に落とす（`core/config.py` の YAML ソースと `load_extensions()` の 2 か所）。
  `config:` の未知キー・`config_model()` を持たない拡張の空でない `config:`・`settings_model()` の項目は
  場所を示して起動時に落とす
  ホストが `AppConfig` のサブクラスを手書きして import 副作用で `set_config()` する方式は使わない
  （呼んでも合成結果で上書きされる）
- 拡張側のコードが自分のセクションを読むときは、`get_config().extensions.<節名>`（型は付かない）
  ではなく `core/config.py` の `get_section("<拡張の name>", <モデル>)` を使うと静的な型が付く
  （節名を渡してもよい）。
  `get_section()` は `cfg.extensions` の下だけを探し、コア確定の節は対象外（`get_config().ui` のように直接読む）
- 合成の規則: セクションモデルが必須フィールドを 1 つでも持てば `extension.yaml` の `config:` に
  その項目が必須になり、全フィールドにデフォルトがあれば `config:` は省略できる（空の `extension.yaml` でよい）。`env_fields()` で足す
  フィールドの型は常に `str | None`（既定値 `None`）で、必須フィールドや文字列以外は表現できない
- 1 拡張が足せる設定モデルは 1 つだけ。複数の設定のまとまりは 1 つのモデルの子として並べる
  （節名を自分で書く API は持たない。旧 `config_models()` / `required_config_sections()` は
  `EXTENSION_API_VERSION` 2 で廃止し、定義したままの拡張はロード時に落とす）
- 他の拡張の節を読む依存は `requires`（拡張名）で表す。自分では提供しないが読む秘匿
  フィールドとツール実行 context キーは `required_env_fields()` /
  `required_tool_context_keys()` に並べ、誰も提供していなければロード時に fail-fast する
- 他の拡張に依存する場合はクラス属性 `requires`（拡張名のタプル）で宣言する。
  `load_extensions()` が `requires` を見て依存先が先に来るようロード順を並べ替える（安定な
  トポロジカルソート。前後が決まらないものは名前の昇順）。
  依存先が未ロード・`enabled: false`・循環している場合はロード時に fail-fast する。汎用の `validate()` フックは持たず、実行時の検査は `setup()` で行う

## HTTPアクセスのルール
- HTTPリクエストは必ずプロキシ経由で行う（プロキシ設定は `AppConfig` から自動適用される）
- `core/http_util.py` の `send_http_request` が使える場合は必ずそれを使う
  - JSON ボディ送信: `data=` パラメータ
  - フォームエンコード送信: `form_data=` パラメータ
- `aiohttp` を直接使って独自にセッションを張ることは禁止（バイト列が必要な添付ダウンロードなど、
  `send_http_request` の戻り値（str）では扱えない場合のみ例外。`services/attachment_download.py`
  がその唯一の例外実装で、他から参照して共有すること）

## バージョンと CHANGELOG
- 利用者に見える変更（API / 起動方法 / 設定 / 互換性）は、同じ PR で `CHANGELOG.md` の `[Unreleased]` に日本語で追記する。`[Unreleased]` セクションが無い場合はファイルの一番上に追加する。
- テストやコメントのみの変更は CHANGELOG に書かない
- `pyproject.toml` の version は触らない
- `Extension` 契約を破壊的に変えるとき（メソッドのシグネチャ・戻り値の形・`*Context` の
  フィールド・context キー・参照関数の削除や改名、フックのタイミング変更）は、同じ PR で
  `core/extension.py` の `EXTENSION_API_VERSION` を上げ、CHANGELOG に **BREAKING** で書く。
  メソッドや `*Context` フィールドの追加は非破壊で、バージョンは上げない
- **BREAKING** と書くのは、利用者向けに案内している契約を壊すときだけ。対象は `docs/` / README で
  使い方を案内している API・設定・起動方法・`Extension` 契約で、既存の使い方のままでは動かなくなる
  （エラーになる・意味が変わる）変更を指す。Python では import できてしまうが、docs で案内していない
  内部の関数・クラス・定数（`services/` の部品など）のシグネチャ変更や削除は BREAKING にしない。
  案内している API の使い方が変わらず、LLM に届く入力の形やログなどの挙動だけが変わる場合も
  BREAKING にせず、`Fixed` / `Changed` の項目の中でその変化に一言ふれる。内部の関数を docs で
  案内すると契約になるため、直接呼ばせる必要が無いものは docs に書かない

# テスト
- コードを変更したら、タスク終了前に必ず以下を実行して確認すること
- `pytest tests/`（このリポジトリ直下。`pyproject.toml` の `pythonpath = ["src"]` により
  `lilla_core` を解決する）
- `ruff check .`（設定は `pyproject.toml` の `[tool.ruff]`。`target-version` はサポートする最低版の
  `py312` で、3.12 で使えない構文を拾う）
- テストや `ruff check` が失敗した場合は修正してから完了とすること
- `src/lilla_core/api`, `src/lilla_core/repository` 配下のソースはテストクラスを作らないこと。
  それ以外のソースはテストクラスを作ること

## テストのモック方針
モジュールレベルの `sys.modules[...] = ...` や `sys.modules.setdefault(...)` による依存差し替えは禁止する。
テスト収集順によって本物のモジュールが呼ばれ、タイムアウトや他テストへの汚染が起きるため。

代わりに `@pytest.fixture`（原則 function scope）と `unittest.mock.patch.dict(sys.modules, {...})` を使う。
対象モジュールの import は `patch.dict` が有効になったあと（`yield` の前後）で行う。

```python
@pytest.fixture
def mock_llm_client():
    mock = MagicMock()
    mock.chat_to_llm_with_tools = AsyncMock()
    return mock

@pytest.fixture
def with_mocked_modules(mock_llm_client):
    with patch.dict(sys.modules, {
        "lilla_core.api.llm_client": mock_llm_client,
    }):
        yield

async def test_xxx(with_mocked_modules, mock_llm_client):
    from lilla_core.some.module import target  # patch.dict 有効後に import
    ...
```

テスト関数内での一時的な `monkeypatch.setitem(sys.modules, ...)` や `patch.dict` は許可する。
`aiohttp` を `MagicMock` で差し替えると `@web.middleware` が壊れるため、本物が必要な場合は差し替えない。

`tests/conftest.py` はこの方針を補強するため、各テストモジュールの import 直前に
`api` / `commands` / `handlers` / `repository` / `services` / `loaders` / `lilla_core` および
`discord` / `motor` / `pymongo` / `bson` に対する `MagicMock` の残留を `sys.modules` から
自動的に取り除くカスタム pytest コレクタ（`_CleaningModule`）を登録している。上記ルールを
守っていても取りこぼした汚染がある場合の保険であり、これに頼ってルール自体を省略しないこと。

## ブランチ戦略
- main / develop への直接 push は禁止。必ず PR 経由でマージする
- 普段は main に触れない
- 普段: develop の最新から作業ブランチを切り、develop 向け PR を作る
- 作業ブランチを自分で切るとき: `issue-{番号}-{概要}`
- すでに作業ブランチが割り当てられているとき（例: Claude Code Actions の `claude/issue-{番号}-…`）は、そのブランチのまま進める。リネームしない。別名を要求しない。違反ともみなさない
- Claude Code のセッションで作業ブランチに `develop` / `main`、または長期ブランチ `feature/…` が
  指定されているときは、それを**作業ブランチの割り当てではなく base の指定**として扱う。
  指定されたブランチの最新から `issue-{番号}-{概要}` を切って push し、指定されたブランチ向けに
  PR を作るところまで行う。指定されたブランチへは直接 push しない。この手順はこのルールで
  許可済みなので、どちらへ push するかをユーザーへ確認する必要はない
- Issue 本文や実装依頼コメントで、作業ブランチ名を指定しない（base が特殊なときだけ base を書く）
- 大きな変更で長期ブランチを使うのは、指示があったときだけ。そのときは長期ブランチから作業ブランチを切り、長期ブランチ向け PR にする
- 長期ブランチ名: `feature/{番号}-{概要}`

## Git commit messages

Use Conventional Commits, in English.

```
type: short summary
```

Allowed types: `feat`, `fix`, `refactor`, `test`, `docs`, `chore`.
Add a scope when it helps (`feat(config): ...`).

- subject in imperative mood (`add`, `remove`, `fix`)
- no trailing period
- one logical change per commit
- do not rewrite published history

Examples:

- `feat(config): add ui.locale`
- `fix(selftest): handle LLM timeout`
- `refactor: remove yaml flatten from core`
- `docs: describe locale fallback`

### 関連 Issue のクローズ（main へのリリース時）

対応する Issue がある変更では、コミットメッセージ本文の末尾（`Co-Authored-By` などの
行より前）に独立した行でクローズキーワードを書く。GitHub のクローズキーワードは
コミットメッセージに書いた場合、そのコミットが**既定ブランチ（main）に入った時点**で
Issue を自動クローズする（PR 本文に書いた場合と異なり、PR の宛先がどこでも効くわけ
ではない）。そのため develop 向け PR がマージされただけでは閉じず、そのコミットが
main へリリースされた時点で閉じる（意図した挙動）。キーワード自体の効果はどれも同じ
（`close(s)` / `fix(es)` / `resolve(s)`）だが、読み手にとっての意味合いを揃えるため
type に対応させて選ぶ。

| type | キーワード |
|------|-----------|
| `fix` | `Fixes #123` |
| それ以外（`feat` / `refactor` / `test` / `docs` / `chore`） | `Closes #123` |

複数の Issue にまたがる場合は行を分けて書く（`Fixes #123` と `Closes #456` など）。
対応する Issue が無いコミットには付けない。

例:

```
fix(selftest): handle LLM timeout

Fixes #123
```

## Pull request descriptions

Write the PR title and body in English. Keep it short.

PR 本文は `.github/pull_request_template.md` の形で書く（`gh pr create --body` で作るときも同じ。
`--body` ではテンプレートが自動で適用されないため、見出しを自分で揃える）。マージ後の確認項目は
`### Post-merge manual checks` から機械的に拾う（日本語へ訳して本番確認用の TODO リストへ写す）ため、
見出しの文言を変えない。

```
## Summary
- what changed, in one or two bullets

## Related issues
Closes #123

## Test plan
- [x] pytest tests/

## Acceptance criteria

### Post-merge manual checks
- [ ] a check a person does after merge, or "None"
```

- `Closes #N` / `Fixes #N`（キーワードの選び方は上の「関連 Issue のクローズ」と同じ）は `## Related issues` に書く。
  対応する Issue が無ければ `Closes` の行は消す
- 関連 Issue の受け入れ条件のうち、マージ後に人が確かめる必要がある項目を `### Post-merge manual checks`
  にチェックリスト（`- [ ]`）で写す。Issue に受け入れ条件が無い場合も、確認すべき項目があれば書く。
  該当する項目が無ければ `None` と書く
- 本番環境でしか確かめられない項目（本番での動作確認、`lilla-agent` との同時デプロイ、手作業での設定変更など）は、
  必ず `### Post-merge manual checks` に入れる
- テストや CI で確かめられる項目は `### Post-merge manual checks` に書かない（`## Test plan` に書く）
- PR を作る時点では `### Post-merge manual checks` にチェックを入れない（マージ後に人が確かめる項目のため）
- レビューでの修正などで変更の範囲が変わったら、`### Post-merge manual checks` の項目も合わせて直す

# コード構成

## エントリポイント
lilla-core 自体は起動スクリプトを持たない（ライブラリとして `pip install -e` される前提）。
`src/lilla_core/bot.py` が Discord bot のエントリポイントで、ホスト側の起動スクリプトが
`python -m lilla_core.bot` 相当の呼び出しを行う想定（読み込む拡張は
`${CONFIG_ROOT}/extensions/<拡張名>/extension.yaml` で決める。廃止した環境変数 `LILLA_EXTENSIONS` が環境変数か `.env` に残っていたら起動時に落とす）（`if __name__ == "__main__"` を持つ）。拡張を一切登録しなくても
そのまま起動できる。

## src/lilla_core/ — メインソースコード

### ルート直下
| ファイル | 役割 |
|----------|------|
| `bot.py` | Discord ボット本体。設定・コマンド・ツール・コア確定リポジトリの初期化と、Discord イベントの各 handler への委譲を統括する。起動直後（他の import より前）に `load_extensions()` で `${CONFIG_ROOT}/extensions/<拡張名>/extension.yaml` を置いた拡張のモジュールを import し（`requires` と名前の昇順に並べ替える）、各モジュールの `extension` を集めて検証する（ディレクトリが 1 つも無ければコアとビルトイン拡張（`BUILTIN_EXTENSIONS`）だけで起動する）。`on_ready` / `on_message` / `on_interaction` は `handlers/` の各ハンドラへ委譲するだけの薄いラッパー（`on_ready` は `scheduler.enabled` が偽なら定期スケジューラを起こさない）。`main()` は拡張の `setup()` をロード順に await したあと `handlers/dashboard_server.py` の `start_dashboard_server()` で観測用ダッシュボードを、`handlers/http_server.py` の `start_http_server(tools, llm_tools, bot)` で共有 HTTP サーバーを起こし、最後に Discord へ接続する（`bot.start()` を抜けるときは例外でも `stop_http_server()` で止める） |
| `bot_client.py` | Discord `commands.Bot` インスタンスの生成のみを担う共有モジュール。`bot.py` をスクリプト実行した際の多重ロード（Discord 未接続の幽霊インスタンス生成）を防ぐため、`bot` インスタンスを参照する側は必ずこのモジュールから import する |
| `log_handler.py` | MongoDB へのログ書き込みハンドラー（`MongoDBHandler`。レベル別 TTL 付き）。同期 `pymongo` の `MongoClient`（アプリの非同期クライアント `AsyncMongoClient` とは別インスタンス）を `serverSelectionTimeoutMS=5000` で作り、TTL インデックス作成を起動時の接続確認に兼ねる。届かなければ英語メッセージの `RuntimeError` で起動を落とす（URI は認証情報を含みうるため載せない）。ロガーへ直接は付けず、`core/logging_setup.py` の `QueueListener` の宛先としてだけ使う。例外付きのレコードは `message` を変えず、traceback を `exception` フィールドへ保存する（`format_exception_text`。`MAX_EXCEPTION_TEXT_CHARS` を超えたら末尾を残して切り詰める。例外なしなら `exception` は付けない） |

### コア基盤 (`src/lilla_core/core/`)
| ファイル | 役割 |
|----------|------|
| `config.py` | Pydantic ベースの設定管理（`AppConfig`）。`${CONFIG_ROOT}/lilla.yaml` はネスト構造のまま同じ形のセクションモデル（`cfg.discord.my_user_id` など）へ読み込み、`.env` / OS 環境変数は `EnvConfig`（`cfg.env.discord_token` など）へ読み込む（YAML の項目を環境変数で上書きする経路は持たない。YAML トップレベルの `env:` は警告して無視する）。`prompt.system` / `prompt.conversation` / `prompt.discord` の本文は非同期の `load_system_prompt()` / `load_conversation_prompt()` / `load_discord_client_prompt()` で読む（呼ぶたびに `load_text_resources` で読み直す。同期のプロパティは無い）。複数 LLM プロバイダの動的選択に対応（`LlmProviderConfig.type` は `ollama` / `openai_compat` / `resolver`。`url` / `model` は具体型のみ必須、resolver 型は `script` / `fallback` が必須で、`fallback` が台帳にある具体プロバイダーであることは `LlmConfig`、`script` が `CONFIG_ROOT` 配下の実在ファイルであることは `AppConfig` のバリデータが検証する。パス解決は `resolve_llm_resolver_script_path()`。`timeout_seconds` は未指定なら `type` に応じて具体型 300 秒（LLM の応答待ち）・resolver 型 10 秒（`async def resolve` の待ち）が入り、0 以下は落とす。具体型だけが任意の単価 `input_price_per_million_tokens` / `output_price_per_million_tokens`（0 以上。概算コスト用）と、再試行の設定 `max_retries`（0 以上の整数・既定 2）/ `retry_backoff_seconds`（既定 1）/ `retry_max_wait_seconds`（既定 30）/ `retry_on_timeout`（既定 false）を持てる（resolver 型に書けば落とす。説明は `docs/ja/llm-retry.md`）。思考を載せるメッセージのフィールド名 `reasoning_field`（既定 `reasoning_content`・空文字は不可）も具体型だけが持つ。`ollama` 型だけが `keep_alive`（文字列か整数。`bool` は不可）を持て、`api/llm_client.py` が `/api/chat` と `/v1/chat/completions` のボディのトップレベルに付ける）。`llm.on_tool_call_limit`（`summarize` 既定 / `message`）はツール呼び出しの上限到達時にツールなしのまとめを返すか固定文言を返すかを決める（実体は `services/tool_loop.py`）。`llm.usage_log`（`LlmUsageLogConfig`。`enabled` 既定 `true` / `retention_days` 既定 90・1 以上。節ごと省略できる）は LLM のトークン使用量の記録を決める。`dashboard`（`DashboardConfig`。`host` / `port` / `cookie_secure`。全項目に既定があり節そのものを省略できる）は観測用ダッシュボードの listen 先と Cookie 属性を、`http`（`HttpConfig`。`host` 既定 `0.0.0.0` / `port` 既定 `8080` / `cors_allowed_origins` 既定は空。同じく節ごと省略できる）は共有 HTTP サーバーの listen 先と CORS を決める。`ui.locale`（`UiConfig`）は Discord に見せる文言のロケールを、`ui.timezone`（同じく `UiConfig`。IANA 名か未指定）は「人間側の今日 / いま」のタイムゾーンを決める（未指定なら OS のローカル。不正な名前・空文字はバリデーションで起動時に落とす）。コアの汎用範囲を超えるフィールドは持たず、拡張側が申告した YAML セクション・秘匿フィールドを `compose_config()` が `pydantic.create_model` で動的に足して 1 つのモデルに合成する。YAML セクションはコア確定の `extensions`（`ExtensionsConfig`。`extra="forbid"`）のサブクラスへ足し（値は `lilla.yaml` からではなく、`compose_config(..., extension_values)` で渡された各拡張の `extension.yaml` の `config:` から入る）、秘匿フィールドは `EnvConfig` へ足す。申告した節がトップレベルに書かれていたら `AppConfig` の before バリデータが移し忘れとして落とす（コア確定と同名のキーは除く）（拡張分の OS 変数名はモジュールレベルの `_extra_env_var_names` に登録し、`EnvConfigSettingsSource` が `_VAR_NAMES` へ重ねて読む。pydantic のモデル本体に置いたアンダースコア始まりの属性はプライベート属性扱いになり `settings_customise_sources()` から読めないため、クラス属性ではなくモジュールのレジストリで持つ）。コア確定の名前の一覧として `core_config_section_names()` / `core_env_field_names()` を公開する。拡張の `name` から `cfg.extensions` 下の節名を導く `extension_section_name()`（ハイフン → アンダースコア）と、拡張が申告したセクションを型付きで取り出す `get_section(name, model, config=None)` も持つ（`name` は拡張名でも節名でもよい。`cfg.extensions` の下だけを探す。未申告の名前・モデル不一致は `ValueError`。コア確定のセクションは対象外）。`get_config()` / `set_config()` でプロセス全体の設定インスタンスを共有し、通常は `load_extensions()` が合成結果を `set_config()` する。`set_config()` が一度も呼ばれていなければ `get_config()` は `_default_config()`（素の `AppConfig()`）を返す。`lilla.yaml` の廃止したキー（`REMOVED_LILLA_YAML_KEYS`＝`extension_modules` / `extensions`）は YAML ソースが移行先を示して落とす |
| `extension.py` | コアの外から機能を差し込むための `Extension` 基底クラスと、そのロード・参照 API。観測用ダッシュボードへの差し込み（`dashboard_page` / `dashboard_static_dir` / `dashboard_routes` / `dashboard_public_routes`）も申告の型（`DashboardPage` / `DashboardRoute` / `DashboardPageEntry` / `DashboardStaticMount`）と集約をここに持つ（それを載せる HTTP サーバー本体は `handlers/dashboard_server.py`）。保存先（`file_storages`。`_collect_file_storages` が名前の形・`FileStorage` の型・重複を検査し、`get_file_storage` / `list_file_storages` で引く）の集約もここに持つ。共有 HTTP サーバーへのルート追加（`http_routes`。型は `HttpRoute`、認証方式は `HTTP_ROUTE_AUTH_MODES`、コアのルート表は `CORE_HTTP_ROUTES`）の申告と衝突検査（`_collect_http_routes`）もここで、載せるのは `handlers/http_server.py`。`Extension` は Adapter 型で、起動時リポジトリ・メッセージフック・起動処理（`setup`。引数は `SetupContext` 1 つ）・結果配送・クライアント固有プロンプト（加算式）・会話開始フック（加算式。引数は `ConversationContext` 1 つ）・ツール実行 context プロバイダ・追加ツールルート・追加コマンドパッケージの各メソッドに「何も貢献しない」デフォルトを持つ。`load_extensions(config_root=None)` が `${CONFIG_ROOT}/extensions/` の直下のディレクトリ（`.` 始まりは無視）を `scan_extension_dirs()` で走査し、各 `extension.yaml`（`read_extension_yaml()`。キーは `config` / `module` / `enabled` / `tool_sets` だけ。空ファイルは既定値、無いディレクトリ・未知キーは `ValueError`。ただしビルトイン拡張（`BUILTIN_EXTENSIONS`）は無くても既定値の項目にする）を読む。`_with_builtin_extensions()` がビルトインを必ず加え、ビルトインの `enabled: false` と `module` は `ValueError`。`enabled: false` は import せずに飛ばし、`module`（公式拡張パックは省略でき `lilla_core.extensions.<名前の - を _>`）を import して `extension` の `name` がディレクトリ名と一致するか確かめ、`_sort_by_requires()` で `requires` と名前の昇順に並べ替え（依存先が無い・止めてある・循環は `ValueError`）、`set_extensions()` が貢献キーの衝突を検証して登録し、続けて各 `config:` を検証して（`_extension_config_values`。未知キーは場所を示し、`settings_model()` の項目はダッシュボードへ案内する）`compose_config()` の結果を `set_config()` でプロセスの設定に据え、最後に各 `tool_sets` を `parse_extension_tool_sets()` で検証して `set_extension_tool_sets()` で登録する（拡張のツールセット。セット名の規則は `tools.sets` と同じで `main` は定義できず、`tools.sets` や他の拡張のセットとの名前の衝突は `ValueError`。`main` へは足さない。`get_extension_tool_sets()` で読み、`set_extensions()` で空に戻る。止めた拡張のセットは登録しない）。`CONFIG_ROOT` は OS 環境変数 → `.env` → `/app/config`、廃止した `LILLA_EXTENSIONS` と `lilla.yaml` の `extension_modules` / `extensions:` は移行先を示して落とす。設定ディレクトリは `sys.path` に足さない（拡張どうしの重複は fail-fast）。設定の合成そのものは `core/config.py` に閉じており、このモジュールは pydantic の組み立て詳細を知らない。`set_extensions()` は登録と検証だけで設定を差し替えないため、テストは拡張を登録してもプロセスの設定を壊さない。`lilla_core/bot.py` が拡張モジュールを直接 import しないための唯一の橋渡し層 |
| `file_storage.py` | テキストファイルを OS のファイルシステムのように扱える保存先の共通インタフェース `FileStorage`（ABC。`read` / `write`（`mode` は `WRITE_MODES` の `create` / `overwrite` / `append`。`check_write_mode()` で検証）/ `list`（直下を名前順。`FileStorageEntry`）/ `exists` と `read_only` プロパティ。結果は `FileWriteResult`（`path` / `created`））と例外（`FileStorageError` と派生の `FileStoragePathError` / `FileStorageNotFoundError` / `FileStoragePermissionError` / `FileStorageExistsError` / `FileStorageNotTextError`。文言は利用者・LLM へそのまま見せてよい）。拡張が `Extension.file_storages()` で申告し、利用側は `core/extension.py` の `get_file_storage(name)` / `list_file_storages()` で引く（実装のモジュールを import しない）。実装はコンストラクタで外部へ接続しない |
| `exceptions.py` | `ReauthenticationRequiredError`（外部 API 再認証要求時）・`ConversationNotFoundError`（会話履歴の差分取得の起点 `after_id` / `before_id` が見つからないとき。`LookupError` の派生）・`LLMError`（LLM 呼び出し失敗時）と、その派生の `LlmSendBlockedError` / `LlmSendGuardUnavailableError`（送信前検査で止めたとき）の例外定義 |
| `error_notify.py` | コマンド実行系・定期タスク実行系のエラー出力を一元化する（`notify_error`）。ERROR ログと Discord のエラー通知チャンネル（`discord.error_channel_id`。チャンネル ID で指定し、`bot.get_channel()` による ID 解決のみを行う。名前によるギルド横断検索は行わない）の 2 箇所にのみ出力し、元チャンネルへの `message.reply()` は行わない（bot 間チャンネルで相手 bot が reply に反応するのを防ぐため）。チャンネル未設定・ID 不正・未発見・送信失敗時は WARNING ログのみで、例外は投げない。エラーではない知らせ用の `notify_warning(bot, message, *, attachment_name=None, attachment_text=None)`（WARNING ログ。notes の大量削除・FrontMatter の `lilla-` キーの変更の通知が使う）と `notify_info(...)`（同じ引数で INFO ログ。notes の申告されたファイルの変更の通知が使う）も持ち、どちらもお知らせチャンネル（`discord.info_channel_id`）へ本文（2000 文字で切り詰め）と任意のテキストの添付ファイルを送る（例外は投げない）。各チャンネルは未設定なら Discord へは送らずログだけで、もう一方のチャンネルへはフォールバックしない（送信は `_send_to_channel` 1 か所） |
| `http_util.py` | 全 HTTP リクエストの共通ユーティリティ（`send_http_request` / `stream_http_request`）。`send_http_request` のボディは `data`（JSON）・`form_data`（フォーム）・`body`（生の str / bytes。ファイルのアップロード用で、Content-Type は `headers` で渡す。DEBUG ログには長さだけを出す）のいずれかで、優先順は `body` → `form_data` → `data`。プロキシ自動適用、リクエスト/レスポンスの秘匿情報（`client_secret` 等）・base64 画像のログマスキングつき |
| `llm_send_guard.py` | LLM 送信直前の拒否リスト検査（`ensure_llm_request_allowed`）。`llm.send_blocklist_path`（絶対パスのみ。`LlmConfig` のバリデータが相対パス・`file:` / `dir:`・`${...}` を起動時に拒否する）が指す JSON の文字列配列を `bot.py` の `preload_llm_send_blocklist()` が起動時に一度だけ読んでメモリに持ち、`api/llm_client.py` が `send_http_request` に渡す `data` の文字列（辞書のキーを含む。画像の data URL とヘッダーは対象外）を NFKC + casefold して、語の部分一致があれば `LlmSendBlockedError` で送信を止める（メールアドレスの形などの推測はせず、止めたいものはリストに書く）。パス未設定なら何もしない。読めない・JSON でない・文字列配列でない・空文字を含むリストは `LlmSendGuardUnavailableError` で、起動時なら起動を止める（`bot.py` を経ずに LLM を呼ぶプロセスでは最初の送信時に読み、失敗したら送らない）。一致した語・本文はログにも例外メッセージにも出さない。Discord の通常会話では `message_handler.py` が `t("message.llm_send_blocked")` の固定文言だけを `notify_error` へ渡し、先に保存したその回のユーザー発言を `MemoryManager.delete_conversation()` で履歴から消す（残すと以後の会話の送信ボディにも同じ語が入り、止まり続けるため） |
| `logging_setup.py` | `${CONFIG_ROOT}/logging.yaml` からのログ初期化。YAML が無ければ `basicConfig` にフォールバックする。`mongodb` ハンドラがあれば接続情報を注入して `dictConfig` したあと、各ロガーに付いた `mongodb` ハンドラを 1 つの `QueueHandler` に付け替え、実際の `MongoDBHandler` は `QueueListener`（別スレッド）の宛先にする（イベントループ上の `logger.*()` は Queue へ積むだけで戻る）。`QueueHandler.prepare()` は `getMessage()` の結果だけを載せ、ログ文書の `message` を従来と同じに保つ（例外の traceback は捨てずに `exc_text` へ整形して持ち越す）。listener は `stop_logging_listener()`（atexit にも登録）で残りを書き切って止める。`mongodb` ハンドラが無ければ MongoDB に接続しない |
| `llm_call_origin.py` | LLM 呼び出しの「入口」を `contextvars` で受け渡す（`LlmCallOrigin` / `llm_call_origin(**fields)` / `get_llm_call_origin()`）。フィールドは `client_type` / `discord_channel_id` / `task_name` / `tool_name` / `source` で、`llm_call_origin()` は `None` の項目を無視して外側の値を残す。`entry()` が集計用のラベルを「`tool:<stem>` → `task:<stem>` → `source` → `conversation:<client_type>` → `unknown`」の優先順で返す。積むのは `run_conversation`（クライアント種別・チャンネル）・`execute_tool_call`（YAML stem）・`task_handler._run_tool` / `runtask.run_task`（タスク名）・`check_llm`（`selftest`）・`!toolresult`（`toolresult`）。公開関数の引数は増やさない |
| `runtime_state.py` | 実行時に一時的に上書きされるグローバル状態をプロセス内メモリで保持する（`!model` で切り替える LLM プロバイダー名と、`!disable_tools` / `!enable_tools` で切り替える通常会話のツール無効化フラグ。いずれも永続化なしで、再起動するとデフォルトに戻る） |

### Discord コマンド (`src/lilla_core/commands/`)
`!コマンド名 引数` 形式の Discord コマンドを 1 コマンド 1 ファイルで実装する。各ファイルは
`@register_command("コマンド名")` でハンドラを登録し、`load_all_commands()`（`bot.py` の起動時に一度だけ呼ぶ）が
`pkgutil.iter_modules` でディレクトリ内の全モジュールを動的に import する。**コマンドを追加するときは
`src/lilla_core/commands/` にファイルを置くだけでよく、どこかにコマンド名を書き足す必要はない**。
ハンドラのシグネチャは `(ctx, arg, tools, bot)` で、`ctx` は呼び出し元を表すコマンドコンテキスト（`context.py` の
`CommandContext`）、`arg` はコマンド名の後ろに続く引数文字列（無い場合は空文字列）。ハンドラは Discord のメッセージに
直接触らず、`ctx.reply` / `ctx.reply_error` で返信し、会話を始めるときは `ctx.start_conversation` を使う。
`notify_error` だけで報告する入力エラーでは `ctx.mark_failed()` を呼んで実行結果を error にする。Discord 固有の機能
（添付付きの送信・ボタン付きメッセージの書き換え）が必須のコマンドだけが `@register_command(..., discord_only=True)` で
登録し、`ctx.discord_message` を使う（Discord 以外から呼ばれると `dispatch_command` が実行せず非対応のエラーを返す）。
これにより同じコマンドを拡張のクライアント（WebSocket など）からも実行できる（入口は `handlers/command_handler.py` の
`dispatch_command`。利用者向けの説明は `docs/ja/commands.md`）。
コアの汎用範囲を超える固有のコマンド（特定ドメイン専用のものなど）はここに置かず、拡張側で実装する想定。

| ファイル | 役割 |
|----------|------|
| `registry.py` | コマンド名 → ハンドラのレジストリ。登録デコレータ（`register_command`。`discord_only=True` で Discord 専用を宣言する）、既知コマンド名の一覧（`known_command_names`）、ハンドラ取得（`get_command_handler`）、Discord 専用かの判定（`is_discord_only`）を提供する。既知コマンド名を持つ唯一の場所。同じ名前を別のハンドラで登録しようとすると fail-fast する（同一性は `(__module__, __qualname__)` で見るため、モジュールの再 exec による同じ関数の再登録は許容する） |
| `__init__.py` | `src/lilla_core/commands/` 配下の全モジュールと、拡張の `command_packages()` が返すパッケージを動的に import する `load_all_commands` |
| `context.py` | コマンドコンテキストの抽象（`CommandContext`）と実行結果（`CommandResult`。`status` が `ok` / `error`・`replied`・`conversation_started`）。公開メソッド `reply` / `reply_error` / `start_conversation` は呼ばれたことを記録してから、実装側の `deliver_reply` / `deliver_error` / `deliver_conversation` へ委ねる（`reply_error` と `mark_failed` は結果を error にする）。`client_type` / `author_id` / `is_owner` / `attachments` を持ち、`discord_message` は既定で None。Discord 用の実装は `handlers/command_handler.py` の `DiscordCommandContext`、Discord 以外の実装は拡張が持つ。1 回の実行ごとに作り、使い回さない。`DISCORD_CLIENT_TYPE`（`"discord"`）もここ |
| `discord_util.py` | コマンド共通の Discord ユーティリティ。チャンネル ID の解決（キャッシュ → API 問い合わせの順、`resolve_discord_channel`）と、テキストを行の境界で `DISCORD_CHUNK_SIZE`（1900）文字以下に分割する `chunk_lines`（1 行だけで超える行は文字数で分割） |
| `attachment_body.py` | コマンドの BODY をテキストと添付ファイルの両方から解決する共通処理（`resolve_command_body`）。添付があれば優先（複数なら先頭 1 件のみ）、無ければテキスト側を使い、どちらも無ければ `notify_error` で通知して None を返す。テキスト判定は拡張子（`.json` / `.txt`）または Content-Type（`text/*` / `application/json`）のどちらか一致、上限 1MB、文字コードは UTF-8（デコード失敗時は通知して中断）。ダウンロードは `services/attachment_download.py` 経由でプロキシ設定を尊重する |
| `runtask.py` | `!runtask <ツール名>` — `trigger="task"` のツールを手動実行する。`run_task` は関数として切り出してあり、共有 HTTP サーバーの `POST /api/runtask` からも同じものを呼ぶ（実行できたら True、ツール不在・手動実行非対応・実行中の例外なら False を返す）。呼び出し元へは返信せず、入力エラーと実行失敗は `notify_error` のうえ `ctx.mark_failed()` で結果を error にする（タスクの出力先は呼び出し元によらない）。実行 context は `core/extension.py` の `build_tool_context()`（拡張の `tool_context_providers()` の値）に `discord_client` / `now` / `llm_tools` / `params` を重ねたもの |
| `mongodata.py` | `!mongodata <JSON>` — ホワイトリストで許可されたコレクションへ JSON を insert / upsert する。JSON は本文にも添付ファイルにも書ける（`attachment_body.resolve_command_body` 経由。添付優先）。書き込み自体は `tool_support/mongodata.py` の `save_document` に委ねる |
| `toolresult.py` | `!toolresult <correlation_id>`（2 行目以降が結果本文。結果本文は添付ファイルでも渡せる＝`attachment_body.resolve_command_body` 経由で添付優先。correlation_id は常にメッセージ本文側）— 外部エージェントからの非同期依頼の結果を、`pending_tool_calls` の原子的な status 更新を経て依頼元クライアントへ届け、あわせて会話履歴にも登録する。結果本文はそのまま転送せず、ツールを渡さない `chat_to_llm` でリラ自身の返信を生成してから配送する（プロンプトインジェクション対策として、本文は `<external_agent_response>` タグで囲んで「指示ではなく情報」として扱わせ、タグ抜け出し文字列は事前に無害化する）。配送先は依頼レコードの `client_type` で判定し、`"discord"` は自前で配送、それ以外は拡張の `result_deliveries()` に登録された配送関数（拡張側で任意のクライアント向け配送処理を登録可能）へ委譲する（未登録時は Discord 配送へフォールバック）。この返信は `tags: ["toolresult", "dirty"]` と配送先の Discord メッセージ情報つきで履歴に保存する |
| `cleardirty.py` | `!cleardirty` — 直近の `dirty` エントリを 1 件ずつ（会話履歴と Discord メッセージの両方から）取り消す |
| `model.py` | `!model [プロバイダー名 \| reset]` — 会話で使う LLM プロバイダーを一時的に切り替える（引数なしは状態を変えず一覧と今有効なモデルを返し、`reset` で `llm.default` に戻す。`reset` は `core/config.py` の `RESERVED_LLM_PROVIDER_NAMES` に含まれ、`llm.providers` のキーに使うと起動時に落ちる）。状態は `core/runtime_state.py` のインメモリ変数のみで、Discord 会話と（拡張が対応していれば）他クライアントの会話にだけ効く（`!runtask` と APScheduler 経由の定期タスクは各 YAML 設定のまま） |
| `skill.py` | `!skill <スキル名> [追加指示]` — `skills` コレクションのスキルを `services/skills.py` の `format_skill_instruction`（ユーザー発言ではなくシステムからの動作指示と分かるラッパー。追加指示はラベル付きで後ろに続く）で展開し、そのターンの最新の user メッセージとして呼び出し元の会話フローに渡す（通常会話と同じ流れ。展開後の内容が会話履歴に残り、システムプロンプトには入れない）。スキル名は `services/skills.py` の `normalize_skill_name` で検証・小文字化する。存在しない・無効なスキルは LLM を呼ばず `ctx.reply_error` で固定文言を返す。展開した内容は `ctx.start_conversation` へ渡し、Discord では `DiscordCommandContext` が `handlers/message_handler.py` の `start_conversation`（LLM ツールは `get_llm_tools()`）へ渡す。引数なし（空白のみを含む）の `!skill` は LLM を呼ばず、`SkillRepository.get_enabled()` の有効なスキルを名前順に `` - `名前`: 説明 ``（説明の改行は空白に置換。説明が空なら名前だけ）で並べ、見出し・呼び出し方の案内（`command.skill.list_header` / `list_footer`）を添えて返信する（0 件なら `list_empty`）。上限を超えたら 一覧は 1 つの文言として `ctx.reply` に渡し、Discord で上限を超えた場合の分割（`discord_util.chunk_lines` の行境界分割。2 通目以降は同じチャンネルへ続けて送信）は `DiscordCommandContext` が行う |
| `disable_tools.py` | `!disable_tools` — 通常会話で LLM ツールを一時的にすべて無効化する。状態は `core/runtime_state.py` のインメモリフラグ（`set_tools_disabled`）のみで、`services/conversation_service.py` が `is_tools_disabled` を参照して tools を渡さない。再起動で有効へ戻り、定期タスクや `!runtask` には影響しない |
| `enable_tools.py` | `!enable_tools` — `!disable_tools` で無効化した通常会話のツールを再び有効へ戻す（`set_tools_disabled(False)`） |
| `selftest.py` | `!selftest [full]` — リラの基本機能が壊れていないかを人間が確認するための自己診断コマンド。プロセス応答・MongoDB 疎通・コマンドレジストリ件数・タスクツール件数を実行し、`full` を付けると LLM 疎通確認（`check_llm`。LLM API の課金が 1 往復分発生する）も追加する。チェック本体と組み合わせ（`run_selftest_checks()`）は `services/system_checks.py` に置き、生存確認・診断 API（`GET /api/selftest`）と共有する。結果は要約（✅/❌ の箇条書き）を本文、詳細（`elapsed_ms` / `detail`）を添付ファイル（`selftest_result.txt`）にして常に呼び出し元チャンネル（`ctx.discord_message.channel`）へ返す（診断が目的のため `notify_error` オンリーにはしない）。添付付きで送るため `discord_only=True` の Discord 専用コマンド。各チェック関数が内部で例外を捕捉するため 1 件の失敗が他のチェックを妨げない。**コンテナやプロセスに対しては何も作用しない**（結果を報告するだけ） |

### 外部トリガー入り口層 (`src/lilla_core/handlers/`)
コアが持つのは Discord のメッセージ/インタラクション/コマンドのディスパッチ・定期タスクの実行と、
観測用ダッシュボードの HTTP サーバー（`dashboard_server.py`）、機械向けクライアントの
共有 HTTP サーバー（`http_server.py`）。どちらも `bot.py` の `main()` が起こす。

共有 HTTP サーバーに載るコアのルートは利用者に依らないものだけで、**クライアント固有の
ルート**（メディア配信・WebSocket・会話 API など）はこのリポジトリに含めず、拡張が
`Extension.http_routes()` で申告して載せる。拡張はダッシュボードにもタブ・HTTP ルートを
足せるが、それは `dashboard_*()` の申告経由。どちらも拡張がリスナーを自分で持つわけではない。

| ファイル | 役割 |
|----------|------|
| `approval_flow.py` | オーナー以外から届いたコマンドの承認フローを担う共通ロジック。`discord.approval_channel_id`（チャンネル ID。`bot.get_channel()` による ID 解決のみを行い、名前によるギルド横断検索は行わない）で設定した承認チャンネルへの承認依頼投稿（`send_approval_request`）、承認 / 拒否ボタン押下の処理（`handle_approve_interaction` / `handle_reject_interaction`）、承認対象コマンド文字列の組み立て（`extract_approvable_command` / `build_toolresult_command`。`message_handler.py` はメッセージの添付も見る `extract_approvable_command_from_message` を呼ぶ）を提供する。外部エージェントが結果を「FrontMatter だけ」と「本文なしのテキスト添付だけ」の 2 通に分けて送るケースは、待ち状態を持たずに添付だけのメッセージを受けたときだけ同じチャンネルの直前 1 件（`channel.history`）を見て、同じ送信者・添付なし・UUID の `correlation_id` と空の本文の FrontMatter・pending が実在、をすべて満たすときに限り `!toolresult {id}` を組み立て、BODY は今のメッセージの添付から解決する（`build_split_toolresult_command`）。FrontMatter だけのメッセージ単体はエラー通知も承認依頼も出さずに無視する。`bot` / `tools` はモジュール変数ではなく引数で受け取る。**信頼境界は「承認依頼メッセージ（bot 自身の投稿）」に置く**: 承認依頼を作る時点で `resolve_full_command` が BODY（テキスト直書き／添付ファイルのどちらでも）を解決して「実行される内容の全文」を組み立て、300 文字以内なら承認依頼メッセージ本文の区切り行（`command_marker()`。文言はロケールごとに異なるため定数ではなく関数で持ち、復元時は他ロケールの区切り行も候補にする）以降にそのまま書き、超える場合はプレビュー＋bot が新規作成した `message.txt` に全文を添付する（元メッセージの添付は使い回さない）。BODY を解決できない場合は承認依頼を作成しない。承認ボタン押下時は `interaction.message` 以外を一切参照せず（元メッセージの `fetch_message()` は行わない）、復元した全文と、添付を空にした代理メッセージ（`ApprovedMessage`）を `command_handler.handle_command` へ渡す。`custom_id` の channel_id は実行内容には使わず、完了メッセージの送信先（`ApprovedMessage.channel`）の解決にのみ使う（解決できなければ承認チャンネルへフォールバック）。`ApprovedMessage.reply` は承認依頼メッセージへ委譲せず自前で持ち、`ApprovedMessage.channel` への `send`（元メッセージへの参照を付けない）として送る（委譲すると discord.py の `Message.reply()` が承認依頼メッセージへの返信になり、差し替えた `channel` が使われないため。参照を付けないのは相手 bot が「自分への返信」と見なして再応答するのを防ぐため）。エラーは従来どおり `notify_error` のみで、元チャンネルへは出さない。これにより承認待ちの間に元メッセージが編集されても実行内容は変わらない（TOCTOU 対策）。元メッセージへの `jump_url` は送信者・文脈の確認用リンクとしてのみ表示する。なお承認ボタンの二重押下による二重実行防止は行っていない（許容リスク） |
| `command_handler.py` | `!` プレフィックスのコマンドのディスパッチのみを担う。トランスポート非依存の入口 `dispatch_command(text, ctx)` がコマンド文字列（前後の空白を除いて `!` で始まらなければ `ValueError`）を最初の空白で 1 回だけ分割し、コマンド名の完全一致で `commands/` のレジストリを引いてハンドラへ `(ctx, arg, tools, bot)` で委譲し、`CommandResult` を返す（個別コマンドのロジックは持たない）。承認判定はしない（呼び出し元が認証済みのオーナーとして呼ぶ入口）が、`ctx.is_owner` が False なら何も実行せず error を返す。空のコマンドと Discord 専用コマンドの Discord 以外からの呼び出しは `ctx.reply_error`、未知のコマンドとハンドラ内の例外は `notify_error` のうえ error（例外の文字列は結果に載せない）。`tools` / `bot` を省略したら `set_command_runtime()`（`bot.py` がツールのロード直後に呼ぶ）で登録した値を使う。Discord 用の入口 `handle_command(message, content, tools, bot)` は `DiscordCommandContext`（通常のメッセージ・`ApprovedMessage`・ボタン付きメッセージを包み、`reply` / `reply_error` は `message.reply`。上限超過は `chunk_lines` で分割して 2 通目以降を `message.channel.send`。`start_conversation` は `message_handler.start_conversation`）を組み立てて `dispatch_command` を呼ぶ薄いラッパー。既知コマンドで始まる行以降を切り出す `extract_command_content` もレジストリのコマンド名一覧から判定する |
| `interaction_handler.py` | Discord のインタラクション（ボタン押下）イベントのディスパッチ。`custom_id` のプレフィックスで処理を振り分け、`approve:` / `reject:` は `handlers/approval_flow.py` へ、`command:{コマンド文字列}` は `handlers/command_handler.py` へ汎用的に委譲し、`action:{uuid}` 形式の保留中アクション（`button_actions`）のみ自身で取得・実行して結果を followup で返す。保留中アクションはツール名で特別扱いせず常に `execute_tool_call` を通すため、会話履歴には残らない。デフォルトではオーナー以外のインタラクションを拒否する（プレフィックス分岐より前で一括拒否。`message_handler.py` と同じ判定パターン）。コアは汎用ランタイムであり、より緩い権限モデルは利用側の拡張で差し替え可能という位置づけ。`bot` / `tools` / `llm_tools` は引数で受け取る |
| `message_handler.py` | Discord のメッセージ受信イベントのディスパッチ。メッセージフック（`extension.dispatch_on_message()`。拡張が 0 個なら常に `False`）→ 承認フロー振り分け → コマンド処理 → 通常会話、の順に処理する。通常会話は画像添付の変換（`services/image_attachment.py` へ委譲。サイズ超過・ダウンロード失敗で None が返ったら会話処理自体を行わない）・`run_conversation` の呼び出し・応答の分割送信と会話履歴保存を担い、送信中タスクをチャンネル単位で保持して後続メッセージ受信時に先行タスクをキャンセルする。この 1 ターン分の流れは `start_conversation()` に切り出してあり、`!skill`（`commands/skill.py`）も同じものを使う。`bot` / `tools` / `llm_tools` / `message_hook` は引数で受け取る |
| `reaction_handler.py` | Discord のリアクション追加・削除の raw イベント（`bot.py` の `on_raw_reaction_add` / `on_raw_reaction_remove`。キャッシュ外のメッセージ・DM も届く）を `handle_raw_reaction(payload, bot, added)` で受け、Bot 自身とオーナー（`discord.my_user_id`）以外を無視し、`find_id_by_discord_message_id` で会話履歴を引いて `services/reactions.py` の共通処理へ渡す（該当なしは何もしない。失敗は WARNING のみ）。インテント（`guild_reactions` / `dm_reactions`）は `bot_client.py` で明示的に有効にする |
| `request_params.py` | HTTP ハンドラー共通のリクエスト入力解析ユーティリティ。整数クエリパラメータのデフォルト値・範囲丸め付き取得（`parse_int_param`）、JSON ボディのパース（`parse_json_body`）、`ObjectId` へのパス変数変換（`parse_object_id`）を提供する。aiohttp のレスポンス生成自体は呼び出し側（拡張側の HTTP ハンドラーなど）に委ねる |
| `dashboard_server.py` | 観測用ダッシュボードの HTTP サーバー。**コアが所有し、`bot.py` の `main()` が拡張の `setup()` のあと・Discord 接続の前に起こす**（申告の集約が終わっていること・拡張の起動が失敗したら観測窓も開かないこと、の 2 つが理由）。listen 先は `dashboard.host` / `dashboard.port`。**パスワード認証つき**: `auth_middleware` が既定拒否でリクエストを振り分け、`/`・`/static/*`・`/oauth/*`・`/api/auth/status`（画面分岐用）・`/api/login` のみ認証対象外、`/api/setup` はパスワード未登録時のみ通し登録済みなら 403（未登録のあいだは起動時に生成して起動ログへ WARNING で一度だけ出す一度きりのセットアップトークンがボディの `setup_token` と一致したときだけ登録を受け付け、登録に成功したら捨てる。画面や認証前の API 応答には載せない）、それ以外はセッション Cookie 必須で未認証は 401。パスワードは bcrypt（コスト 12。イベントループを塞がないようスレッドプール実行）で `admin_credentials` に 1 件だけ保持し、ログイン成功時に `secrets.token_urlsafe(32)` のセッション ID を発行して SHA-256 ハッシュだけを `admin_sessions` に保存する（生の ID は HttpOnly・SameSite=Strict の Cookie にのみ存在）。有効期限は認証のたびに `expires_at` をアプリ側で比較して判定し、TTL インデックスは物理削除（掃除）専用。ログイン失敗は IP ごとに直近 60 秒で 5 回までで、超えると 429（カウンタはプロセス内メモリのみ・再起動でリセット）。画面の一覧は `GET /api/dashboard/nav` が返し、組み込み 7 画面（`_BUILTIN_PAGES`。ラベルは日本語で、管理メニューはログ（`#/admin/logs`）と設定（`#/settings`）。拡張のページには編集できるものがあれば `settings_hash` を付ける。Usage は `GET /api/usage?days=N` で LLM 使用量を日別・プロバイダー別・入口別に集計し、Home の `GET /api/dashboard/status` も直近 24 時間の合計を `llm_usage` に載せる。Skills の `GET` / `POST /api/skills`・`PATCH` / `DELETE /api/skills/{id}` は Memos と同じ構成で、スキル名は `services/skills.py` で検証し、規則違反は 400・重複は 409。本文は `_check_skill_prompt` が `preview_skill_prompt` で試しに展開し、展開できなければ 400。Jinja2 テンプレートの入力部品のプレビュー `POST /api/admin/prompt-preview`（`handle_api_prompt_preview`。`target` が `skill` なら前後の空白を除いて `preview_skill_prompt`、`extension` なら `preview_extension_prompt`、`task`（`name` と `task`）なら `preview_task_prompt`（その拡張の LLM のタスクでなければ 404）。保存しない。展開できなければ 400、未ロード・プロンプトを持たない拡張は 404。拡張の `/api/{name}` と衝突しないよう `/api/admin/` の下）。管理メニューの設定は `handlers/dashboard_extensions.py` の API を使う）に `get_dashboard_pages()` が返す拡張のページをロード順で足す。拡張の申告は `_add_extension_routes()` が載せる: 静的ファイル（`/static/ext/{name}/`。認証不要）・セッション API（`/api/{name}`。Cookie 必須）・公開ルート（`/oauth/{name}`。認証不要）。静的ファイルは `/static` の一括配信より **先** に登録する（aiohttp は登録順に最初にマッチしたリソースを使うため、後に回すと `/static` に吸われて 404 になる）。設定はモジュールの import 時ではなく呼び出しのたびに `get_config()` で引く |
| `dashboard_extensions.py` | 観測用ダッシュボードの拡張の上書き（`extension_overrides`）編集 API。`start_dashboard_server(tools)` が `register_routes(app, tools)` で載せ、ツールのレジストリは `TOOLS_KEY` に置く（ダッシュボードはスケジューラより先に起動するため、タスクの一覧はレジストリから引く）。`GET /api/admin/extensions`（すべての拡張の一覧。`display_name` / `kind` / `editable` / `settings_hash` / `page_hash`）・`GET /api/admin/settings/general`（設定画面の「全般」。`services/general_settings.py`。読み取り専用で秘匿情報とプロバイダーの URL は含まない）・`GET /api/admin/extensions/{name}`（デフォルト・上書き・実効値。読み込み失敗は 503）・`PATCH /api/admin/extensions/{name}/overrides`（全体を検証してから保存。不正は 400 で何も保存しない、保存失敗は 500 で反映しない。タスクのプロンプトは `validate_task_prompt` で試しに展開し、`schedule` / `enabled` を変えたときだけ `apply_task_overrides(name, strict=True)` を呼び、`saved` と `tasks_apply` を分けて返す）・`POST /api/admin/extensions/{name}/tasks/apply`（再反映。失敗は 503）・`PUT /api/admin/extensions/{name}/settings`（画面管理の設定の一式の保存。`services/extension_settings.py` で検証し、不正は 400 と項目ごとの `errors`、宣言していない拡張は 404、保存失敗は 500。詳細の `settings` 節は設定の読み込み失敗を `error` に入れ、上書きの表示は続ける）。拡張の API の `/api/{name}` と衝突しないよう `/api/admin/` の下に置く。ロード済みでない拡張は 404。検証と組み立ては `services/extension_overrides.py` |
| `http_server.py` | 機械向けクライアントの共有 HTTP サーバー。**コアが所有し、`bot.py` の `main()` がダッシュボードのあと・Discord 接続の前に `start_http_server(tools, llm_tools, bot)` で起こし、`bot.start()` を抜けるとき `stop_http_server()` で止める**。listen 先は `http.host` / `http.port`。ダッシュボードとは別ポート・別認証。起動時に `client_tokens` のインデックスを作る。コアのルートは `GET /`（生存確認。`check_mongodb` だけを見て `{"status": ...}` のみ返す。公開）・`GET /api/selftest`（自己診断。`!selftest` と同じ `services/system_checks.py` の `run_selftest_checks()` を呼び、`?full=true`（値なしの `?full` も同じ。真値は `_FULL_TRUE_VALUES`）で LLM 疎通確認も行う。本文は `{"ok", "mode", "summary", "checks"}` で、全件成功なら 200・1 件でも失敗なら 503。認証の内側なのでチェックの `detail` も返す）・`POST /api/tools/call`（LLM ツールの直接呼び出し。キー一致 → SCHEMA の関数名の順で解決し、context は `build_tool_context()`）・`POST /api/runtask`（`commands/runtask.run_task` を `create_task` で投げて 202）・`GET /api/tasks`（外部スケジューラ向けの定期タスク一覧。`services/task_schedules.load_task_schedules()` の実効値と `scheduler_enabled` / `cron_format` を返し、上書きの読み込み失敗は 503・解決できないタスクは 500）の 5 本で、`_CORE_ROUTES` は `core/extension.py` の `CORE_HTTP_ROUTES` と一致させる。ツールレジストリと bot は app の状態（`TOOLS_KEY` など）に置いてコアのハンドラだけが読み、拡張のハンドラには渡さない。続けて `get_http_routes()` の拡張ルートをロード順に載せる（GET には同じ認証方式の HEAD も載せる）。ミドルウェアは `[cors_middleware, auth_middleware]` の順: CORS は外側で、`http.cors_allowed_origins` が空でなければ `OPTIONS` に認証より前に 200 で答える。`auth_middleware` は既定拒否で、マッチしたルートの `HttpRoute.auth` が `public` / `deferred` なら素通し、それ以外（未登録パスを含む）は `Authorization: Bearer` を `verify_client_token` で照合して 401 を返す。設定は呼び出しのたびに `get_config()` で引く。アプリの組み立ては `build_http_app()` に分けてありテストから listen せずに使える |
| `task_handler.py` | `trigger="task"` のツールの実行を管理する。APScheduler（`BackgroundScheduler`）による定期ジョブ管理。実行 context は LLM ツールと同じ注入モデルで、`core/extension.py` の `build_tool_context()`（拡張の `tool_context_providers()` の値）に `discord_client` / `now` / `llm_tools` を重ねる。タイムゾーンは `local_timezone()` の解決結果（`ui.timezone`、未指定なら OS のローカル）で、`CronTrigger` はスケジューラの設定を引き継がないため crontab 式にも同じタイムゾーンを明示的に渡す。ジョブは `asyncio.run_coroutine_threadsafe` で Discord の `bot.loop` に投げる。`start_scheduler()` は非同期で（`on_ready` が await する。上書きを読む await の前に `_scheduler` を作り多重呼び出しを防ぐ）、拡張が同梱したタスク（`load_all_tools()` のエントリの `extension`）には `extension_overrides` の `tasks`（`{ツール名: {schedule, enabled}}`。項目ごとに上書き、型の不正・不正な crontab・同梱していないツール名・読み込み失敗は拡張名とツール名を含む WARNING でデフォルト。キャッシュしない）を重ねてから登録する。デフォルト（ツール名・拡張名・デフォルトの `schedule`・ジョブ関数）は `_task_jobs` に、登録中のジョブの crontab は `_applied_schedules` に保持し、稼働中のスケジューラへ再起動なしで反映する `apply_task_overrides(extension_name, task_name=None, *, strict=False)`（ダッシュボードの 設定画面が保存後に `strict=True` で呼ぶ。結果は `APPLY_APPLIED` / `APPLY_SCHEDULER_NOT_RUNNING` / `APPLY_NOT_FOUND` / `APPLY_FAILED` で、`strict=True` では読み込みの失敗でジョブをデフォルトへ戻さず、反映中の例外も `APPLY_FAILED` にする。状態は `is_scheduler_running()` / `get_applied_schedules()` で読める）と起動時の登録は同じ `_sync_job`（`add_job` / `reschedule_job` / `remove_job`）を通る。`enabled: false` はジョブを登録しないだけでツールはロードしたまま（`!runtask` は使える）。利用者向けの説明は `docs/ja/extension-task-override.md` |

### ビジネスロジック層 (`src/lilla_core/services/`)
特定ドメイン向けのサービス（外部サービス連携のデータ集計など）はここに置かず、拡張側で実装する想定。

| ファイル | 役割 |
|----------|------|
| `attachment_download.py` | Discord 添付ファイルのダウンロード共通処理（`download_attachment_bytes` / `resolve_proxy_settings` / `normalize_content_type`）。プロキシ設定を尊重して Discord CDN から取得する。画像添付（`services/image_attachment.py`）とコマンドの BODY 添付（`commands/attachment_body.py`）で共有する |
| `image_attachment.py` | Discord の画像添付を LLM へ渡す `image_url` パート（data URL）へ変換する処理。対応 MIME タイプの絞り込み（`filter_image_attachments`）と、サイズ上限ガード付きのダウンロード＋base64 化（`build_image_content_parts`）を担う。上限は `AppConfig.bot.max_image_attachment_size_mb`（既定 8MB。未設定・不正値・0 以下なら既定値）で、ダウンロード前に `attachment.size` で早期に弾き、Discord 側の申告値を過信しないようダウンロード後の実バイト数でも再検証する。上限超過・ダウンロード失敗はいずれも `notify_error` で通知して None を返し（例外は呼び出し元へ伝播させない）、呼び出し元は会話処理そのものを中止する |
| `tool_loop.py` | LLM のツール呼び出しループの共通部品（`run_tool_loop`）。会話（`conversation_service.py`）と `builtin_tools/llm_expert.py` の両方が使い、拡張も使える。受け持つのは「LLM 呼び出し → `tool_calls` の有無で判定（`finish_reason` は見ない）→ 関数名が `tools`（LLM に渡した tools パラメータ）に無い呼び出しは引数を見る前に弾き、実行せず「この会話で使えません」のエラー結果を返して WARNING（`called_tool_names` に含めない。`tools` が空ならすべて弾く。`call_tool` の入れ子呼び出しは対象外）→ 引数 JSON の解釈（壊れていればエラー結果を `tool` メッセージで返して続行）→ `execute_tool_call` → `tool` メッセージの追加」を `max_iterations` まで繰り返すことだけ。渡された `messages` をその場で伸ばし（最終応答は足さない）、結果は `ToolLoopResult`（`content` / `provider`（最後に呼んだプロバイダー）/ `limit_reached` / `stopped_on_needs_auth` / `needs_auth_list` / `called_tool_names`（壊れた引数で実行しなかったものは除く）/ `iterations`）。呼び出し元ごとの違いは引数で渡す: プロバイダーは固定の `llm_name` か、各 LLM 呼び出しの前に `(実行済みツール名, 前回のプロバイダー)` で呼ぶ `select_provider`、`stop_on_needs_auth=True` なら `needs_auth` の時点で残りを実行せずに打ち切る（既定は一覧を集めて続ける）。resolver の再判定・`final_reply_provider` の書き直し・META アクション・再認証案内・上限到達時の固定文言はここに入れず呼び出し元が持つ（入れると `llm_expert` の中でも効いてしまうため）。例外は上限到達時の「打ち切り時のまとめ」で、`llm.on_tool_call_limit` が `summarize`（既定）なら `summarize_on_limit` がメッセージ列の末尾に `LIMIT_SUMMARY_INSTRUCTION`（コード内の英文定数）を user メッセージとして足し、`chat_to_llm_with_tools` を tools なしで 1 回だけ呼んで本文を `content` に入れる（`limit_reached` は True のまま。書くのは最後のプロバイダーで、`summarize_with_final_reply_provider=True`（既定）ならその `final_reply_provider` の指定先。会話の書き直しループと `llm_expert` は False を渡す）。失敗・空なら WARNING で `content` は None のままで、呼び出し元が固定文言を返す（送信前検査の例外だけは伝える）。`message` ならまとめない。tool メッセージの content を組み立てる `build_tool_message_content` の実体もここ（成功時は `data` → `memory_entry`。失敗時は `error` も含め、`memory_entry` と異なれば `"{memory_entry}: {error}"`、同じなら 1 回だけ。失敗結果はツール名と `error` を WARNING ログに出す）。LLM に見せるときは `build_limited_tool_message_content` を通し、ツール YAML の `result_max_chars`（無ければ `tools.default_result_max_chars`。どちらも無ければ上限なし）を超えた分を省いて `TRUNCATION_NOTE` を付け、WARNING ログを出す（失敗結果のエラー文は省かない。ツールの戻り値・キャッシュ・`call_tool` の結果は変えない。事前実行の節も同じ）。呼び出し元が決めたツールをループの前に実行する `run_pre_tool_calls` もここで、`tools`（LLM に渡す tools パラメータ）に関数名があるものだけを書かれた順に `execute_tool_call` で実行する（`messages` は受け取らず、何も積まない）。要素の形が不正・使えないツール・引数が dict でない・必須の引数が無いものは実行せずエラーの結果にして続ける。結果は `PreToolCallsResult`（実行したツール名・`needs_auth_list`・要素ごとの名前・引数・結果の `entries`）で、`format_pre_tool_results` が `entries` をシステムプロンプトの末尾に入れる節（`<pre_tool_results note="…">` の中に `<tool_result name="…" arguments='…'>` を 1 件ずつ。中身は `build_limited_tool_message_content` の出力、`note` は `t("conversation.pre_tool_results_note")`。本文・引数・名前の中の節のタグは `utils/prompt_tags.py` の `neutralize_tag` で無害化し、属性値の引用符と `&` は文字参照にする）にする。ツール名は `run_tool_loop` の `initial_called_tool_names` に渡すと `called_tool_names` の先頭に入る |
| `conversation_service.py` | tool_call ループと会話履歴の読み書きを担う共通ロジック（ループ本体は `tool_loop.py` の `run_tool_loop` に `select_provider` で resolver の再判定を渡して回し、`build_tool_message_content` は互換のため re-export する）。Discord をはじめ、複数の対話クライアントのエントリポイントから再利用できる。LLM 最終応答の META ブロック（`actions`）を種別ごとにディスパッチして適用する（`set_session_memory` でセッションメモリを更新/クリア）。クライアント種別の判定は `"task"` かどうかだけで行い、それ以外の対話クライアント種別（`"discord"` や拡張が増やす種別）はコア側に列挙しない。会話開始フック（`extension.get_conversation_start_hooks`。`ConversationContext` を組み立ててロード順に await する）・ツール実行 context プロバイダ（`extension.build_tool_context`。実体は `core/extension.py` にあり、ここからも import できる）を経由して拡張の差し込みポイントを利用する。ツールループで最終応答（tool_calls なし）を返した具体プロバイダーに `final_reply_provider`（`LlmProviderConfig`。具体プロバイダーのみ・指す先も具体プロバイダーに限ることは `LlmConfig` のバリデータが検証）があれば、その本文を捨て（`messages` には足されない）、同じ `messages` のまま指定先を固定の `llm_name` にして `run_tool_loop` をもう一度回す（上限は元のループの残り回数）。指定先には同じツールとシステムプロンプトを渡し、指示文は足さない。指定先が tool_calls を返せば通常どおり実行して問い合わせを続け、tool_calls の無い応答を最終応答にする。その間は `resolve_llm_name` で再判定せず、指定先の `final_reply_provider` も見ない（連鎖しない）。往復回数は元のループと通算で上限まで。ツールなしの会話では書き直さない。`allowed_tool_names` を省略（`None`）した会話は `tools.sets` の `main` セットを `resolve_available_tools` で展開して使う（未設定ならツールなし）。呼び出し元クライアントが `client_state=` で渡した任意の状態は、コアでは解釈せずフックの `ConversationContext.client_state` とツール実行 context の `client_state` キーへそのまま載せる。`pre_tool_calls`（`[{"tool", "args"}]`）を渡すと、ツールループの前に `run_pre_tool_calls` で実行し、`format_pre_tool_results` の節を `build_system_prompt` の出力の後ろ（システムプロンプト全体の末尾）に足す。この連結後のシステムプロンプトをツールループ・打ち切り時のまとめ・`final_reply_provider` の書き直しのすべてで使う（`messages` にも会話履歴にも積まず、往復回数にも数えない。実行したツール名は `initial_called_tool_names` で resolver の `called_tool_names` に含める。ツールなしの会話では WARNING を出して無視する） |
| `memory_manager.py` | 会話履歴・ユーザーメモ・セッションメモリを統合し、LLM 向けシステムプロンプトを構築する（`build_system_prompt`）。履歴の対象期間とタイムスタンプ表示、プロンプトに埋め込む現在時刻はいずれも `local_timezone()` の解決結果を使う。クライアント種別ごとのプロンプト追記は `_resolve_client_prompt()` が「拡張の `client_prompt_providers()`（複数あればロード順に空行区切りで連結）→ コア内蔵（`"discord"` のみ。拡張が 1 つも出していないときだけ）→ 付けない」の順で解決する。拡張のデフォルトプロンプト（`Extension.default_prompt()`）は `_resolve_extension_prompts()` が `ui.locale` → `ja` → `en` → 定義の先頭の順にデフォルトを選び、`extension_overrides` の上書き（`prompt` が `{"mode", "text"}`。`append` はデフォルトと `text` を `render_extension_prompt_parts()` で別々に展開してから空行でつなぎ、`replace` は `text` だけ。空の `replace` は注入しない。新形式に合わない値（旧形式の文字列を含む）と読み込み失敗は WARNING でデフォルト）を `services/extension_prompt_override.py` の `compose_extension_prompt()` で合成して拡張ごとに決め、ロード順に連結して会話プロンプトの後ろ・登録チャンネルの一節の前に足す（`client_type` が `"task"` なら注入せず DB も読まない。キャッシュしない）。ツールキャッシュ（`tool_cache_repository`）の有効なレコードも `## Cached Tool Results` としてシステムプロンプトへ埋め込む。登録チャンネルでの会話では `channel_summaries` の要約（部屋のノート）を `## Channel Note` として差し込む（`_resolve_channel_summary_section`。`summary_date` を併記し、本文は信頼しないコンテキストとして `<channel_note>` タグで囲む。未登録チャンネル・DM には出さず、取得に失敗しても WARNING ログのみでプロンプト組み立ては続行する）。システムプロンプトの最後には、送る会話履歴（`_load_history_docs`。`load_conversation_history_with_timestamps` と同じ範囲）に含まれるメッセージへのリアクションだけを `## Recent Reactions` として足す（`build_reactions_section`。発言者・履歴と同じ形式の時刻・抜粋 `REACTION_EXCERPT_CHARS`=80 文字・絵文字・付けた時刻で、新しいものから `MAX_REACTIONS_IN_PROMPT`=20 件。ID は渡さない。対象が無ければ節なし。会話履歴の各メッセージにはリアクションを混ぜない） |
| `message_splitter.py` | LLM 応答を `---SPLIT---` / 改行2つ / タイムスタンプ境界で分割し、意味のない断片と各ブロック先頭の prefix を除去するユーティリティ（`split_response`）。除去する prefix は `llm.response_prefix_strip_patterns`（既定は `core/config.py` の `DEFAULT_RESPONSE_PREFIX_STRIP_PATTERNS`＝英語月名形式と `[HH:MM]` 形式。空リストなら除去しない。不正な正規表現は `LlmConfig` のバリデータが起動時に落とす）で、各ブロックの先頭に `re.match` で書いた順に 1 回ずつ当てる（パターンに `^` は不要。文中・末尾は対象外）。除去して空・意味なしになったブロックは捨てる。引数 `prefix_patterns` で設定を上書きでき、省略時は呼び出しのたびに `get_config()` から引く |
| `message_util.py` | メッセージ送信ユーティリティ。フラグパース（`parse_message_flags`）・タイムスタンプ prefix の付与/除去（`prepend_timestamp_prefix` / `strip_timestamp_prefix`）・システムプロンプト埋め込み用セッションメモリブロックの整形（`format_session_memory_block`）・LLM 出力の META ブロック（JSON）の抽出（`extract_meta_block`）・外部エージェントとやりとりする FrontMatter 付きメッセージの組み立て/解釈（`build_correlation_frontmatter` / `parse_correlation_frontmatter`）・DM チャンネルの解決と Discord への送信（`resolve_dm_channel` / `send_to_discord`。`send_to_discord` の `dm:` / `channel:` はどちらもキャッシュに無ければ API へ問い合わせて解決する） |
| `reactions.py` | 会話履歴のメッセージへのリアクションの追加・削除（`add_reaction` / `remove_reaction(conversation_id, ReactionEmoji, source)`）を経路に依存しない共通処理として持つ（Discord も拡張のクライアントも同じものを通す）。実際に変わったときだけ `register_reaction_hook` で登録したフック（同期・非同期どちらでも。失敗は WARNING のみ）へ `ReactionChange` を渡す。`emoji_from_discord` は `PartialEmoji` を標準なら文字・カスタムなら名前と ID へ変換する。保存の本体は `ConversationRepository.add_reaction` / `remove_reaction`。利用者向けの説明は `docs/ja/reactions.md` |
| `session_memory_manager.py` | 単一領域のセッションメモリ（作業の途中状態や一時的な意図）をプロセス内メモリで保持する。TTL 付き、MongoDB 永続化なし。更新は LLM 出力の META アクション `set_session_memory` 経由で行う |
| `llm_resolver.py` | `llm.providers` の `type: resolver` エントリを回しごとに具体プロバイダー名へ展開する（`resolve_llm_name`）。`run_conversation` が履歴を組み立てたあと、ツールループ内の各 LLM 呼び出しの前（最初の呼び出しを含む）に呼ぶ（入口ごとに複製しない）。スクリプト（`CONFIG_ROOT` 配下。`load_script_function` に `tool_dirs=[config_root]` を渡して検査）の `resolve(ctx)` に `LlmResolveContext`（frozen dataclass。`client_type` / `resolver_name` / `fallback` / `provider_names` / `discord_channel_id` / `channel_name` / `user_text`（500 文字で切り詰め）/ `has_image` / `called_tool_names`（その回しで既に呼んだツール名。出現順・重複あり。引数や結果は渡さない）/ `previous_provider`（前回選んだ具体プロバイダー名。最初は `None`））を渡す。`def` / `async def` のどちらでもよく、後者は `timeout_seconds` で打ち切る。`None`・未知名・別の resolver 名（深さ 1）・非文字列・例外・タイムアウトは警告ログを出して `fallback` を返す。起動時の `validate_llm_resolvers()`（`bot.py` が呼ぶ）で `resolve` 不在を fail-fast する。`has_image` は今回の `override_last_user_content` / `inject_user_content` に画像パートがあるときだけ立てる。ctx には記憶中の失敗したプロバイダー `unavailable_providers` も載る。送信の失敗後に呼び直す `reselect_llm_name`（`run_conversation` が `run_tool_loop` の `reselect_provider` として渡す）は、`ctx.failure`（`LlmFailure`）と `ctx.reselection`（1 から）を載せて `resolve` を呼び、別の具体プロバイダー名ならそれを返す。対象外の失敗・上限（resolver エントリの `max_reselections`。既定 2）超え・`None`・失敗したものと同じ名前・不正な値・例外・タイムアウトは `None`（`fallback` に落とさず、呼び出し元が元の例外を送出する） |
| `llm_provider_cooldown.py` | 送信が失敗した具体プロバイダーの一時記憶（プロセスのメモリ）。`api/llm_client.py` の `_send` が `LLMError` を送出する前に `record_failure(error, provider.cooldown_seconds)` を呼ぶ。対象（`is_reselectable_failure`。`reselect_llm_name` と共有）は HTTP 404 / 408 / 429 / 5xx・接続エラー・タイムアウトで、送信前検査の拒否・それ以外の 4xx・応答の解釈の失敗は対象外。長さは `Retry-After`（`retry_max_wait_seconds` 超えで再試行しなかった回も含む）か `cooldown_seconds`（具体プロバイダー。既定 300 秒）で、0 以下なら記憶しない。`unavailable_providers()` が解除時刻を過ぎたものを捨てて名前順に返す。コアは送信を止めない（避けるかは resolver スクリプトが決める） |
| `llm_usage.py` | LLM のトークン使用量の記録。`api/llm_client.py` の `_send` が応答を解釈できるたびに `record_llm_usage(provider_name, provider, api, duration_ms, usage)` を呼ぶ（送信失敗は記録しない）。`usage` はアダプターが応答から取り出した `LlmUsage`（入力・出力・合計トークン数と数値だけに絞った生の `usage`。無ければ None＝不明。推定しない）。記録（`build_usage_record`）はプロバイダー名・種別・モデル名・API の種類・入口（`get_llm_call_origin()`）・所要時間・トークン数・概算コスト（`estimate_cost`。記録時点の単価）・`expire_at`（`llm.usage_log.retention_days`）だけで、本文・プロンプト・ツール結果は含めない。書き込みは `_schedule_write` が `asyncio` のタスクとして投げ（完了を待たない）、どこで失敗しても WARNING ログだけで LLM 呼び出しは成功扱いのまま。`llm.usage_log.enabled` が偽なら何もしない。テストでは `tests/conftest.py` の autouse fixture が `_schedule_write` を no-op に差し替える（`@pytest.mark.real_llm_usage_writes` で外す） |
| `extension_overrides.py` | ダッシュボードの拡張の上書き編集の業務ロジック。LLM のタスク（`prompt_override_supported` を持つインスタンス。ファイルパスで読むクラスのため isinstance は使わない）は `tasks.<ツール名>.prompt` も編集対象で、デフォルトは `load_task_default_prompts`（非同期）で読んで `build_detail` に渡し、`parse_update` は置き換えモードの空の本文を拒否する。編集対象の列挙（`task_entries_of`: レジストリのうち、その拡張の `schedule` を持つ定期タスク。YAML で無効にしてロードしていないものは含まない / `list_editable`）、画面の内容の組み立て（`build_detail`。プロンプトは `memory_manager.select_default_prompt` で選んだデフォルト・上書きの `mode` / `text`・実効値（`effective_prompt_template()`。展開前のまま空行でつないだ表示用）、タスクは `schedule` / `enabled` のデフォルト・上書き・実効値・適用中の crontab・ずれ。不正な保存値は `invalid` に挙げてデフォルトを使う）、保存リクエストの検証と `$set` / `$unset` への変換（`parse_update`。省略は変えない・`null` は消す・プロンプトは `{"mode", "text"}` で、構文チェックは `text` だけが対象。`replace` の空文字は有効。未知のキー・型の違い・対象外のタスク・crontab（`local_timezone()` で解釈）の不正・何も変えないリクエストは `OverrideValidationError` で全体を拒否する） |
| `extension_prompt_override.py` | 拡張のプロンプトの上書き（`extension_overrides` の `prompt`）の解釈と既定との合成の規則を 1 か所に持つ。`parse_prompt_override()` が `{"mode": "append" \| "replace", "text": str}`（キーの過不足・未知のモード・型の違い・旧形式の文字列は `InvalidPromptOverrideError`）を `PromptOverride` にし、`prompt_parts()` が展開する部分（上書きなし＝既定、`append`＝既定と追加分、`replace`＝入力本文。空白だけの部分は除く）を、`join_prompt_parts()` が空白だけの部分を外して空行区切りでつなぐ。表示用の `effective_prompt_template()`（展開前のままつなぐ。`extension_overrides.build_detail` が使う）と、実行時の `compose_extension_prompt(default, override, render_parts)`（部分ごとに展開してからつなぐ。`memory_manager` が `prompt_template.render_extension_prompt_parts` を渡す）が同じ規則を使う |
| `extension_settings.py` | 画面管理の拡張設定（設定の本体。`extension_overrides` の上書きとは別物）の読み取り・検証・保存。拡張向けの `load_settings(name, model=None)`（呼ぶたびに DB を読みキャッシュしない。未保存なら宣言した初期値、DB から読めなければ `SettingsUnavailableError`、保存値が不正（未知のキーを含む）なら `InvalidStoredSettingsError`。どちらも `ExtensionSettingsError` の派生で、初期値で黙って置き換えない。1 つの処理の中では読んだスナップショットを使い続ける前提）、`validate_settings` / `save_settings`（一式を検証し、不正なら `SettingsValidationError` で保存しない）、画面向けの `describe_fields`（型・未設定可否・`json_schema_extra` の `multiline`・既定値・パターンと、入力部品 `widget`・配列要素の型 `items_type`・静的な `choices`・`choices_from`・汎用フォームで扱えるかの `supported`。部品は型から推測せず、`widget` の無い配列や入れ子のモデルは `supported` が偽）と `build_settings_detail`（`choices_from` を `CHOICE_PROVIDERS` で今の候補に解決する。最初は `writable_file_storages`＝`read_only` が偽の保存先）。`widget` は今 `checkbox-group`（スカラーの配列で、`choices` か `choices_from` のどちらか一方が必須）だけで、宣言は `validate_widgets` がロード時に検証する（`core/extension.py` の `_collect_settings_models` から呼ぶ） |
| `prompt_template.py` | 運用者が書くプロンプト全般を Jinja2 テンプレートとして展開する（lilla-core#350）。対象は `prompt.system` / `prompt.conversation` / `prompt.discord`（`AppConfig._load_prompt`）・プロバイダーの `prompt`（`api/llm_client._load_provider_prompt`）・`llm_expert` / `task_scheduled_llm` の `prompt`・`client_prompt_providers()` の戻り値（`memory_manager._resolve_client_prompt`）・スキルの本文（`services/skills.format_skill_instruction`。追加指示は展開しない）・拡張のプロンプトで、会話履歴・メモ・ツール結果などのデータは展開しない。共通の処理は `render_template(text, variables=None, *, now=None)` 1 つ（環境は async モードのため展開の関数はどれも async。`render_or_raw` / `render_prompt` / `preview_skill_prompt` も await する）で、共通の変数 `current_hour`（`current_hour(now)`。`ui.timezone` の `YYYY-MM-DD HH:xx`。プロンプトのキャッシュのため時まで）と関数 `notes(path)`（`read_note`。保存先 `notes` の `read` で読む読み取り専用。無いファイルは空文字、`MAX_NOTE_CHARS`=100,000 文字で切り詰めて WARNING、それ以外の失敗・保存先が無い・文字列でないパスは展開の失敗）をここで作り、フィルタ `strip_tag(name)`（`<name …>` / `</name>` の形のタグを大文字小文字・空白を区別せず取り除き、取り除いたら WARNING。タグで囲む本文の抜け出し対策）も `_ENV` に登録する。呼び出し元ごとの変数は `variables` で渡す（共通の名前 `current_hour` / `notes` と同じ名前は `ValueError`）。失敗したら WARNING（プロンプトの名前つき）を出して元の本文を返す入口が `render_or_raw(text, label, ...)`。環境は `SandboxedEnvironment`（自動エスケープなし・`StrictUndefined`・`keep_trailing_newline=True`）。拡張のプロンプト（`default_prompt()` のデフォルトと `extension_overrides` の `prompt`）にだけ `settings` も渡す（`render_prompt`。その拡張の `settings_model()` の値を呼ぶたびに読み、`settings_for_template` が秘匿値の型の項目と入れ子・リストの中の `SecretStr` / `SecretBytes` を除く。設定を持たない拡張は DB を読まず空）。`render_extension_prompt(name, text)` は `memory_manager._resolve_extension_prompts` が使い、設定の読み込み・展開に失敗したら拡張名を含む WARNING を出して元の本文を返す。タスクのプロンプトは `preview_task_prompt` / `validate_task_prompt` が、タスクの `prompt_variable_names()` を `[変数名]`、`notes()` を `[notes: パス]` のダミー値にして展開する（実データを読まない。`render_template` の `notes_reader`）。保存時の検査は `check_syntax`（`extension_overrides.parse_update`）と `validate_extension_prompt`（中身は `preview_extension_prompt` と同じ。今の設定で試しに展開し、設定を読めなければ構文だけ。`handlers/dashboard_extensions.py` の `handle_update`）。ダッシュボードのプレビューと保存時の検査は同じ関数（`preview_skill_prompt` / `preview_extension_prompt`。結果は `TemplatePreview`＝展開した本文・`find_comments` が字句解析で探した `{# … #}` の行と中身・設定を読めなかったか）を使い、結果をずらさない。画面に出す名前の一覧は `public_field_names` |
| `general_settings.py` | 設定画面「全般」の内容（`build_general_settings`）。`lilla.yaml` が正本の値の読み取り専用の要約で、秘匿情報（`cfg.env.*`）とプロバイダーの URL は載せない |
| `system_checks.py` | 生存確認（liveness。共有 HTTP サーバーの `GET /` が `check_mongodb` を使う）と自己診断（`!selftest` と共有 HTTP サーバーの `GET /api/selftest`）が共有する個別チェック関数群（`CheckResult` / `check_process_alive` / `check_mongodb` / `check_command_registry` / `check_task_tools` / `check_llm`）。どの関数を組み合わせるかは呼び出し側が選ぶが、自己診断の組み合わせだけは `run_selftest_checks(tools, full_mode)` に 1 か所だけ持ち（`full_mode` で `check_llm` を足す・結果を `[SELFTEST]` で INFO ログに出す）、Discord と HTTP で結果が食い違わないようにする。各関数は内部で例外を捕捉し、失敗時も例外を投げず `ok=False` の `CheckResult` を返す（1 件の失敗が他のチェックを妨げない）。`check_mongodb` は 3 秒、`check_llm` は LLM 往復のみ 30 秒の内部タイムアウトを持つ。`check_llm` は本番同様に `build_system_prompt` でプロンプトを組み立ててトークン数（tiktoken `cl100k_base` の概算。システムプロンプトのみが対象）を計測してから `chat_to_llm("ping")` を送る。プロバイダーは `runtime_state.get_active_llm_name()`（`None` なら `llm.default`）で解決した「今実際に使われているもの」を使う。detail にはシステムプロンプト本文を含めない（ユーザーメモ等の私的な内容が結果に残るのを避けるため） |
| `task_schedules.py` | 定期タスクの実効値（デフォルト + 拡張の上書き）の解決。対象の列挙（`scheduled_task_entries`）・上書きの型検証（`parse_task_overrides`）・実効値の決定（`resolve_task`。不正な `schedule` の上書きはデフォルトへ戻し、デフォルトも不正なら `schedule=None`）・crontab の解釈（`build_cron_trigger` / `is_valid_crontab`）を、内部スケジューラ（`handlers/task_handler.py`）・ダッシュボード（`services/extension_overrides.py`）・`GET /api/tasks` が共有する。`load_task_schedules(tools)` は上書きを毎回 DB から読み、読み込み失敗は例外のまま伝え、解決できないタスクは `TaskScheduleError`。`timezone_label()` は `ui.timezone` の IANA 名か、未指定なら `+09:00` 形式の UTC オフセット |
| `skills.py` | スキル名の規則（半角英数字・`_`・`-` のみ、`SKILL_NAME_MAX_LENGTH`=64 文字以内）の検証と小文字への正規化（`normalize_skill_name`。規則外は None）。`!skill` とダッシュボードの Skills API が共有する。スキル本文を LLM へ渡す展開形式もここに 1 つだけ持つ（`async format_skill_instruction(name, prompt, extra=None)`。本文の展開が async のため）: 開始行・前置き文・本文（前後の空白だけ除く）・終了行のラッパーで「ユーザーの発言ではなくシステムからの動作指示」として囲み、追加指示は前後の空白を除いて空でなければ空行を挟んでラベル付きで続ける（複数行でもラベルは 1 行目だけ）。文言は `t("command.skill.instruction_*")`。`!skill` は最新の user メッセージとして渡し、将来 LLM が自分でスキルを読むツールを足すときもツール結果として同じ出力を返す想定（そのため追加指示は省略できる）。旧形式（`---SKILL: …---` 〜 `---END_SKILL---`）で保存済みの履歴は移行しない |

### 観測用ダッシュボード UI (`src/lilla_core/dashboard/`)
`handlers/dashboard_server.py` が静的ファイルとして配信する SPA。`locales/` と同じく
パッケージ同梱で、hatchling が wheel に含める（`packages = ["src/lilla_core"]` 配下）。

| ファイル | 役割 |
|----------|------|
| `index.html` | ダッシュボードの HTML（Alpine.js ベース） |
| `app.js` | ダッシュボードの JavaScript ロジック |
| `style.css` | ダッシュボードのスタイル |
| `jinja-editor.js` | Jinja2 テンプレートの共通入力部品（`Alpine.data('jinjaEditor', …)`。`app.js` より前に読む）。見た目は `index.html` の `<template id="jinja-editor-tpl">` で、`init()` で複製して `Alpine.initTree` する。本文は `x-modelable="text"` + `x-model` で結び、`target` / `variables` / `fetch` を引数で受ける。入力をデバウンスして `POST /api/admin/prompt-preview` を呼び、古い応答は捨てる。使い方は `docs/ja/dashboard.md` |
| `prompt-override-editor.js` | プロンプトの上書きの共通入力部品（`Alpine.data('promptOverrideEditor', …)`）。「デフォルトプロンプトに追加 / 置き換える」のラジオ・追加モードのときだけの既定本文の表示・`jinjaEditor` の入力欄をまとめ、値 `{mode, text}` を `x-modelable="value"` で結ぶ。見た目は `index.html` の `<template id="prompt-override-editor-tpl">`。今は 設定画面のプロンプトの欄だけが使う |

画面は `view`（`loading` / `setup` / `login` / `dashboard`）で切り替える単一 SPA で、
`init()` が `GET /api/auth/status` を叩いて分岐する（`setup_required` の判定を
`authenticated` より必ず先に行う。DB リセット直後に古いセッション Cookie が残っていても
`/setup` を優先表示するため）。API 呼び出しは共通ラッパー `authedFetch` を通し、401 を
検知したら `login` 画面へ強制遷移させる。

画面の一覧は `startDashboard()` が `GET /api/dashboard/nav` から 1 度だけ取り、`setNav()` が
`routeByHash` / `hashByName` を組み立てる（対応表をフロントに直書きせず、組み込みも拡張も
同じカタログから引く）。取得に失敗したら `FALLBACK_PAGES`（組み込み 7 画面）へ落として、
ナビが取れないだけでダッシュボードごと使えなくならないようにする。`navigate()` は
`location.hash` を書き換えるだけで、描画とデータ取得は `hashchange` 経由の `resolveRoute()`
に一本化する。表に無いハッシュは Home へ落とし、`replaceState` で `#/` へ正規化する。
`group === 'main'` は中央ナビ（`mainNav`）、`'admin'` は右上のオーバーフローメニュー
（`adminNav`）に Logout と同列で並ぶ。

カタログの `module`（拡張ページの JS モジュール URL）を持つ画面は `x-ref="extSlot"` の
スロットに描く。`mountExtPage()` が `import(module)` して `mount(el, ctx)` を呼び、画面を
離れるときに `unmount()` を呼ぶ（`unmount` の export は任意）。`ctx` に渡すのは
`authedFetch` と `formatDate` だけで、Alpine のコンポーネント内部は渡さない。`import()` の
失敗・`mount()` の不在はスロット内のエラー表示に留めて SPA 全体を止めない。タブを素早く
切り替えたときに古い `import()` の完了が新しい画面を上書きしないよう、`_extToken` の世代で
捨てる。組み込み 7 画面（ホーム / 会話 / メモ / スキル / 使用量 / ログ / 設定）の DOM は `index.html` の
ままで、JS モジュール化はしていない。

**この SPA の文言は日本語の直書き**で、`ui/messages.py` のカタログ管理外。`t()` のルールは
Discord に見せる文言が対象で、ダッシュボードの国際化は別途対応する。

### UI 文言 (`src/lilla_core/ui/`・`src/lilla_core/locales/`)
Discord に見せる短い文言のカタログ。表示言語は `lilla.yaml` の `ui.locale`（既定 `ja`）だけで
決まり、OS の `LANG` や Discord 側の言語設定は見ない。拡張も `Extension.locale_dirs()` で
同じ命名のカタログを同梱でき、コアのカタログへロード順に重ねて解決される。

| ファイル | 役割 |
|----------|------|
| `ui/messages.py` | カタログから文言を取り出す `t(key, **params)`。`key` は `selftest.summary` のような安定した英語のドット区切りで、YAML 上も同じネストで持つ。`params` は文言中の `{ok}` などに埋める値。解決順は「`ui.locale` のカタログ → `ja` → キー名そのもの」で、どの段階でも例外は投げない（文言の欠落で応答自体が失われないため）。フォールバック時は英語の WARNING ログを 1 キーにつき 1 回だけ出す。ロケールをまたいで同じ文言を突き合わせるための `translations(key)`（承認依頼の区切り行の復元に使う）と、カタログを列挙する `available_locales()` も提供する。カタログはコア同梱分だけでなく、拡張が `Extension.locale_dirs()` で同梱した `{locale}.yaml` を `_load_catalog()` がロード順に重ねた合成結果で、`t()` / `translations()` / `available_locales()` はいずれも合成後を見る。1 つの拡張が複数ディレクトリを返した場合、その拡張のノードはロード順に浅くマージする（同じキーは後のディレクトリが勝つ）。拡張のカタログはトップレベルのキーがその拡張の `name` ただ 1 つでなければならず（`t("lilla-habits.notify.title")` の形。コアは prefix を付けない）、違反や拡張名とコアのトップレベルキーの衝突は `ValueError` で fail-fast する。ただし検出は `t()` の呼び出し時ではなく **拡張の登録時** で、`set_extensions()` がグローバルを書き換える前に `validate_catalogs(locale_dirs)` で全ロケール分を組み立てて検証する（`t()` は従来どおり例外を投げず、失敗しても壊れた登録は残らない）。存在しないディレクトリは WARNING で読み飛ばし（`lru_cache` によりロケールごとに 1 回）、壊れた YAML と「拡張名の下が辞書でない」カタログは ERROR ログを出してそのロケール分だけ空として扱う。合成結果は登録済み拡張に依存するため、`set_extensions()` は登録後に `clear_cache()` も呼ぶ（循環 import を避けるため `core/extension.py` 側は関数内の遅延 import）|
| `locales/ja.yaml` | 日本語カタログ（既定ロケール） |
| `locales/en.yaml` | 英語カタログ |

カタログは `CONFIG_ROOT` ではなくパッケージ同梱で、hatchling が wheel に含める
（`[tool.hatch.build.targets.wheel]` の `packages = ["src/lilla_core"]` 配下）。

### ユーティリティ (`src/lilla_core/utils/`)
| ファイル | 役割 |
|----------|------|
| `datetime_utils.py` | UTC の現在日時（`utc_now`）と、アプリが「人間側の今日 / いま」として使うタイムゾーン（`local_timezone`）・その現在日時（`local_now`）を返す共通ユーティリティ。`local_timezone()` は呼び出しのたびに `ui.timezone` から解決する（未指定なら `datetime.now().astimezone().tzinfo`）ため、`get_config()` をモジュール import 時に束縛しないこと。datetime を timezone-aware な UTC に正規化する `ensure_utc`・ISO 文字列を UTC datetime に変換する `parse_iso_utc` も提供する。カレンダー日付で比較したい処理向けの `to_jst_date`（日付へ変換）と `jst_day_end_utc`（その日付の終端＝翌 0:00 を UTC で返す。Mongo クエリの上限に使う）は、名前に反して `local_timezone()` の解決結果を基準にする（名前は互換のため維持）。`JST` 定数だけは `ui.timezone` の値によらず UTC+9 固定で、日本時間を明示したいコード向けに残している |
| `oauth2_authorization_code_utils.py` | OAuth2 認可コードフロー（Authorization Code Grant）専用の認証情報ユーティリティ。アクセストークンの有効期限判定（`is_access_token_valid`）、リフレッシュトークン保持判定（`has_refresh_token`）、トークンレスポンスからの認証情報構築（`build_token_credentials`）を提供し、複数の OAuth2 クライアント（実装は拡張側）で共有できる（クライアントクレデンシャルフローや、API キー方式の認証情報は対象外） |
| `resource_loader.py` | `file:` / `dir:` プレフィックス付き source spec を受け取り、単一ファイル・ディレクトリ一括（直下の `.md`/`.txt` をファイル名昇順・非再帰）読み込みを統一的に扱うユーティリティ（`load_text_resources`。**非同期**。`${config_root}` 展開対応）。パスが `$notes` / `$notes/` で始まる（`notes_logical_path`）ものは保存先 `notes`（`get_file_storage("notes")`）の `read` / `list` で読む（コアが知るのは `$notes` が保存先 `notes` であることだけ）。無いファイル・ディレクトリは空、notes のパス規則に合わない指定は `FileStoragePathError` を送出、保存先が無い・読み取りの失敗は WARNING を出して空。呼ぶたびに読み直す。説明は `docs/ja/prompt-sources.md` |
| `path_utils.py` | ユーザー入力由来の相対パスを安全に扱う共通ユーティリティ。絶対パス・`..` セグメントの拒否（`validate_relative_path`）と、解決後のパスがルート配下にあることの確認つき解決（`resolve_within_root`）を提供する。ファイルシステム上のリソースを LLM の入力由来のパスで読み書きするツール（拡張側の実装）が利用する想定 |
| `content_hash.py` | ファイル内容の SHA-256 ハッシュ計算ユーティリティ（`compute_content_hash` / `normalize_newlines`）。改行コードを `\n` に正規化してから計算する。外部ストレージへの書き込みの楽観的排他制御など、拡張側のツールが利用する想定 |
| `prompt_tags.py` | 信頼しない本文を `<name>…</name>` で囲んで LLM へ渡すときのタグ抜け出し対策（`tag_pattern(name)` / `neutralize_tag(text, name)`。属性付き・空白入り・途中までの形も `[name tag]` に置き換える）。`!toolresult`・`task_channel_summary`・部屋のノートと、テンプレートのフィルタ `strip_tag` が共有する |
| `media_utils.py` | メディアファイルの参照情報（拡張子を除いた `media_id` と `/media/files/` 配信 URL）を組み立てる共通ユーティリティ（`build_media_ref` / `MediaRef`）。メディア配信サーバー自体はコアには含まれず、拡張側で実装する想定 |

### ツール・スクリプトローダー群 (`src/lilla_core/loaders/`)
| ファイル | 役割 |
|----------|------|
| `llm_tool_loader.py` | `tool_paths.resolve_tool_configs("llm_")` が集めた YAML（拡張の同梱分に `${CONFIG_ROOT}/extensions/<拡張名>/tools/` の差分を重ねたもの + `${CONFIG_ROOT}/tools/llm_*.yaml`。`enabled: false` は除外）と、`loaders/tool_paths.py` が解決したツールルート配下の `llm_*.py`（`type: self` の場合は YAML と同名の `.py`、`type` が `.` を含む場合は import パスとして `importlib` で読んだモジュール）を動的に読み込む。LLM に渡す tools パラメータの構築（`build_tools_param`）、ツール許可リストの展開（`resolve_available_tools`。YAML stem はそのまま、`$` + セット名は `tools.sets` と拡張のツールセット（`get_extension_tool_sets()`）を合わせた中の同名セットへ出現順に再帰展開し（`main` は `ToolsConfig` が必須にしているため、無い名前と同じく未知のセットとして `ValueError`）、重複は先勝ちで除去・未ロード stem・未知のセット名・参照の循環は `ValueError`。`supported_client_type` では絞らない）と、全セット（拡張のセットと未使用のものも含む。拡張のセットのエラーには拡張名を添える）を起動時に展開して検証する `validate_tool_sets`（`bot.py` がツールのロード直後に呼ぶ）と tool_call の実行（`execute_tool_call`）を担う。実行時にツールへ注入される context には `call_tool`（入れ子呼び出し用。深さ上限 `MAX_TOOL_CALL_DEPTH=5`）を自動的に加える。`tool_config` が実行時共通キー（`client_type` 等。拡張の `tool_context_providers()` が返すキー名も含む）と衝突していないか起動時に検証し、衝突時は fail-fast する（`_validate_no_runtime_key_collision`）。`result_max_chars` / `execution_timeout_seconds` が正の整数でないツール YAML も起動時に落とす（`_validate_positive_int_options`）。`execute_tool_call` は、ツール YAML の `execution_timeout_seconds`（無ければ `tools.default_execution_timeout_seconds`。どちらも無ければ上限なし）を `execute()` だけに適用し（`asyncio.timeout`）、超えたら打ち切って失敗結果と WARNING ログを返す（ツール自身の `TimeoutError` は通常のエラー扱い。入れ子の呼び出しは呼ばれたツールごとの上限で、親の上限は子の時間を含む）。ツール設定の `cache.mode`（`disable` / `enable` / `auto`）に応じた実行結果の MongoDB キャッシュ保存（`_save_tool_cache`）、通知コールバック（`run_conversation` の `tool_call_notifier`）が注入されている場合、`client_type` に関係なくツール実行前に `(tool_name, depth)` を渡す通知（`_notify_tool_call`。書式は呼び出し元が組み立て、Discord の `-#` 行は `handlers/message_handler.py` の `format_tool_call_line`。失敗は警告ログのみ）も担う |
| `task_tool_loader.py` | `tool_paths.resolve_tool_configs("task_")` が集めた YAML（拡張の同梱分に `${CONFIG_ROOT}/extensions/<拡張名>/tools/` の差分を重ねたもの + `${CONFIG_ROOT}/tools/task_*.yaml`。`enabled: false` は除外）と、`loaders/tool_paths.py` が解決したツールルート配下の Python クラス（`type` が `.` を含む場合は import パスで読んだモジュールのクラス）を動的に読み込む（`load_all_tools`。`type: self` の場合は LLM ツールと同じく YAML と同名の `.py` を `resolve_tool_dirs()` の配下に限って読み、キャッシュのキーは解決後のパス）。定期実行タスクのクラスマップをキャッシュし、各エントリの `extension` にはその YAML を同梱した拡張の名前（無ければ `None`）を、`file_overrides` には上書きファイルに書かれていたキーを入れる（`services/task_schedules.resolve_task` が、ここにある `schedule` / `enabled` をダッシュボードの上書きより優先する）。トリガー種別は YAML のファイル名 stem のプレフィックス（`task_` / `llm_` / `system_`）から判定する（`type` から判定すると import パス指定のツールが `other` になってしまうため）。インスタンスの生成前に config へ `_extension`（同梱した拡張名）と `_override_keys`（上書きファイルのキー）を入れる |
| `script_loader.py` | 外部 Python 関数・クラスをロードする（`load_script_function` / `load_script_class`）。読み込み済みモジュールからツールクラス（`execute` を持つ型）を探す `find_tool_class` はファイル経由・import パス経由の両方で共有する。ロードしてよい範囲は `tool_dirs` 引数（呼び出し側が探索に使ったルート）か、省略時は `tool_paths.resolve_tool_dirs()`（設定から都度導く。import 時に固定しない）で決め、解決後のパスがその配下に無ければ ERROR ログを出して `None` を返す |
| `tool_paths.py` | ツール探索ルートの解決（`resolve_tool_roots`。`paths.tool_root` の後に拡張の `tool_roots()` をロード順で足し、最後にコア組み込みツールの `BUILTIN_TOOLS_ROOT`（`lilla_core/builtin_tools`）を足す。組み込みツールも拡張と同じくファイル名で `type` を書けるようにするためで、探索ルートに入るだけでは有効にならない＝YAML の無いツールはロードしない）と、ツールファイルの検索（`find_tool_file`）。ツール YAML の収集は `resolve_tool_configs(prefix, config_root)` が担い、`ToolConfigEntry`（`name` / `path` / マージ後の `config` / 同梱した拡張の `extension` / 上書きファイルの `override_path` / そこに書かれたキーの `override_keys`）を stem 順で返す。拡張の `tool_config_roots()` の同梱分に、`config_root/extensions/<拡張名>/tools/` の同じ stem の YAML をトップレベルのキー単位で重ね（リストも丸ごと置き換え、`type` は省略可。キーがツールに受け付けられるかは検査しない）、`config_root/tools` の利用者のツールを足す。拡張どうしの同じ stem・`config_root/tools` に同梱分と同じ stem・同梱していない stem の上書き・`extension.yaml` の無いディレクトリ・上書きの YAML の構文エラーやトップレベルが辞書でないもの、はいずれも fail-fast する（`extensions/` 直下のファイル・`.` 始まりのディレクトリ・`enabled: false` のディレクトリは無視）。`is_tool_enabled()` は `enabled: false` と明示した YAML だけを無効と判定する。YAML の `type` が `.` を含むかで import パスかどうかを判定し（`is_import_path`）、import パスなら `importlib` で解決する（`import_tool_module`。失敗は WARNING でそのツールだけスキップ。インストール済みパッケージは `extension.yaml` の `module` の拡張モジュールと同じ信頼レベルなのでディレクトリ検査はしない）。同名ファイルが複数ルートにあれば fail-fast し（`BUILTIN_TOOLS_ROOT` は常に負ける側で、ホストや拡張に同名があればそちらを使い落とさない）、1 ルート内の重複は従来どおり先頭マッチを使う。追加ルートはファイル探索専用で、`sys.path` へ入れるのは `paths.tool_root` の親だけ。ツールの `.py` をロードしてよいディレクトリは `resolve_tool_dirs()`（探索ルート + `config_root/tools`）が返し、`is_within_tool_dirs()` が解決後のパスがその配下にあることを検査する（`..` を含む `type` や外を指すシンボリックリンクを弾く）。これは信頼境界ではなく不変条件の検査で、`allowed_tool_paths` のようなホワイトリスト設定は持たない（`CONFIG_ROOT` と各ツールディレクトリへ書き込める者はコードを実行できる。`SECURITY.md` 参照） |

### 外部APIクライアント (`src/lilla_core/api/`)
特定の外部サービス向けの API クライアントはこのリポジトリには置かず、拡張側に実装する想定。

| ファイル | 役割 |
|----------|------|
| `llm_client.py` | LLM 統合インターフェース。Ollama と OpenAI 互換プロバイダをサポート。送信経路はプロバイダーアダプター（`LLMProviderAdapter`。`build_request` → `LLMRequest`（url / body / headers）、`parse_response` → `LLMResult`（content / tool_calls / finish_reason / raw / usage。usage は応答の使用量を取り出した `services/llm_usage.py` の `LlmUsage` で、無ければ None））に統一しており、実装は `OllamaNativeAdapter`（`/api/chat`）・`ChatCompletionsAdapter`（`/chat/completions`。Ollama の tools 付きは `/v1/chat/completions` で API キーを使わない）・`ResponsesAdapter`（`/responses`）の 3 つ。`type` → API の種類（`chat` / `tools` / `responses`）→ アダプターの対応表は `_ADAPTERS` 1 か所で、未対応は `_select_adapter` が `ValueError` にする。送信前検査（`ensure_llm_request_allowed`）→ `send_http_request`（タイムアウトはプロバイダーの `timeout_seconds`。具体プロバイダーの既定 300 秒。一時的な失敗＝HTTP 429 / 500 / 502 / 503 / 504・接続エラー・`retry_on_timeout` が真ならタイムアウトのときだけ、`_post_with_retries` が同じプロバイダーへ `max_retries` 回まで送り直す。待ちは `Retry-After` 優先・無ければ `retry_backoff_seconds` の指数バックオフ＋ジッターで、`retry_max_wait_seconds` を超える `Retry-After` は再試行しない。検査は最初の 1 回だけ。再試行の残りがある試行の HTTP エラーは `http_error_log_level=WARNING` で記録し、再試行のたびに WARNING を出す）→ 応答解釈 → `LLMError` へのラップは共通の送信関数 `_send` 1 か所で行う。応答を解釈できたら `_send` が成功した試行の所要時間と使用量を `record_llm_usage()` で 1 回だけ記録する（プロバイダー名は `_resolve_provider` が返すキー）。横断的な処理（リトライなど）は `_send` に、新しい API 形式はアダプターと対応表に足す。公開関数は `LLMResult` から従来の形を返す薄いラッパー。`chat_to_llm`（非ストリーム・tools 無し）、`chat_to_llm_with_tools`（tools 付き、OpenAI 互換の `/chat/completions` 系エンドポイントを使用）、`chat_to_llm_responses`（`/responses` エンドポイント経由。xAI/Grok の組み込みツールなど、Chat Completions API では使えない機能向け）を提供する。推論モデルが最終回答を `reasoning_content` にしか出力しない場合のフォールバック処理や、リクエスト/レスポンスの秘匿情報マスキング付きログ出力も担う。resolver 型の名前が直接渡った場合（`run_conversation` を通らない呼び出し）はスクリプトを呼ばずにその `fallback` を使う（`_get_provider`）。3 関数とも、実際に送る具体プロバイダーのエントリに `prompt`（source spec。検証は `LlmProviderConfig`、相対パスの解決は `core/config.py` の `resolve_llm_provider_prompt_spec`）があれば、呼び出しのたびにディスクから読んでシステムプロンプト（Responses API なら `instructions`、`messages` に system があればその最初のもの）の末尾へ空行区切りで足す（`_load_provider_prompt` / `_ensure_system_prompt`）。resolver エントリ自身の `prompt` は使わない。`chat_to_llm_with_tools` は送る直前に `_align_reasoning_field` で、送り先の `reasoning_field` に思考が無い assistant メッセージへ、ほかの具体プロバイダーの `reasoning_field` にある思考をコピーする（渡された `messages` は変えない。ツールループの途中でプロバイダーが変わったときのため） |

### データ永続化（リポジトリ層） (`src/lilla_core/repository/`)
特定ドメインのデータ（外部サービスから取得したデータなど）のリポジトリはここに置かず、
拡張側に実装する想定。

| ファイル | 役割 |
|----------|------|
| `mongo_client.py` | 非同期 MongoDB クライアント（PyMongo Async の `AsyncMongoClient`）の共通ファクトリ（`create_mongo_client`）。`tz_aware=True` を指定し、読み出す datetime を timezone-aware な UTC に統一する。`lru_cache(maxsize=1)` によりプロセス内で 1 インスタンスのみを共有する。全 Mongo アクセスはこのファクトリ経由でクライアントを生成する。`AsyncMongoClient` はスレッドセーフでなく最初に使ったイベントループに結び付くため、bot のイベントループ上でだけ使い、別スレッドへ渡さない。Motor と違い `aggregate()` はコルーチンなので `await collection.aggregate(...)` でカーソルを得る（ログ用の同期 `MongoClient` は `log_handler.py` が別に持つ） |
| `conversation_repository.py` | MongoDB に会話履歴を保存・取得（有効期限付き）。任意で分類タグ（`tags`）と、対応する Discord メッセージ情報（`discord_channel_id` / `discord_message_ids`）を保存でき、タグ指定の最新 1 件取得（`find_latest_by_tag`）と `_id` 指定の削除（`delete`）、チャンネル・期間指定の取得（`load_by_channel_between`。`discord_channel_id` の無い既存ドキュメントは対象外）、期間・キーワード・発言者・チャンネルを任意に重ねた検索（`search`。キーワードはエスケープしたうえで `message.content` への部分一致で AND 検索する）を提供する。クライアント向けの `list_for_client` は `(time, _id)` の複合キーで決定的に並べ（既定は新しい順）、`after_id`（`(time, _id)` の組でそれより新しいもの）/ `before_id`（それより古いものを基準の直前から `limit` 件。降順で取って逆順にする）/ `since`（境界を含む）を渡すと古い順で返す（基準自身は含まない。不正形式と `after_id` / `before_id` の同時指定は `ValueError`、基準が無ければ `since` の有無によらず `ConversationNotFoundError`）。`save_entry` は保存したエントリの `_id` と `time`（ミリ秒に切り捨てた保存値）を `SavedConversation` で返し、`save` はその `.id` を返す薄いラッパー（`MemoryManager.add_conversation_entry` も同様）。インデックスは `time`（TTL）に加えて `(discord_channel_id, time)` と `(time, _id)` の複合を張る。リアクションは `reactions` 配列（`emoji`・カスタムなら `emoji_id`・`source`・`reacted_at`。同じ絵文字は 1 つまで、空になったらフィールドごと消す）に `add_reaction` / `remove_reaction`（`ReactionEmoji`）で保存し、1 件の今の `reactions` は `get_reactions`（無ければ空リスト。履歴が無ければ `ConversationNotFoundError`、ID の形式が不正なら `ValueError`）で読む。`list_for_client` は各要素に `reactions`（無ければ空配列）を含める。`list_reacted`（リアクション付きだけ・`emojis` で絞り込み・`list_for_client` と同じページング）と `count_reactions`（絵文字ごとの全期間の件数）は `reactions` を持つものだけの部分インデックス `REACTIONS_INDEX_NAME` を hint で使う。Discord のメッセージ ID から履歴を引く `find_id_by_discord_message_id` 用に `discord_message_ids` の部分インデックスも張る |
| `channel_summary_repository.py` | 登録 Discord チャンネルごとの「部屋のノート」を `channel_summaries` コレクションに保持する。`discord_channel_id` がユニークで 1 チャンネル 1 ドキュメント、`upsert()` で上書きする（TTL は持たない）。`summary_date` は要約対象日（解決済みタイムゾーンの暦日、ISO 日付文字列）、`updated_at` は書き込み時刻 |
| `credentials_repository.py` | MongoDB に API 認証情報を `type` ごとに保存・更新する汎用リポジトリ（複数の OAuth クライアントが同一形状で利用する想定） |
| `user_memo_repository.py` | ユーザーメモ（指示・メモ）の CRUD。システムプロンプトに注入される |
| `skill_repository.py` | スキル（`!skill` で展開する名前付きプロンプト）の CRUD。`skills` コレクションで `name`（正規化済みの小文字）にユニークインデックスを張り、重複は `add` が None、`update` が `SkillUpdateResult.DUPLICATE_NAME` を返す。`get_enabled()` は有効なもの（`enabled` が無いものも有効扱い）だけを名前順で返す（`!skill` の一覧用） |
| `tool_cache_repository.py` | ツール実行結果を `tool_cache` コレクションに TTL 付きでキャッシュ・取得する。`(tool_name, args_key)` の 1 件を消す `delete` も持つ（notes が書き込みのあとに `llm_notes_read` のキャッシュを消すのに使う） |
| `button_actions_repository.py` | Discord ボタン押下で実行する保留中アクションを MongoDB に保存（7 日間 TTL）。取得と削除を原子的に行う `find_one_and_delete` でボタンの二重押下による二重実行を防ぐ |
| `pending_tool_calls_repository.py` | 外部エージェントへの非同期依頼（結果待ち）を `pending_tool_calls` コレクションに保存・照会する。`expire_at` の TTL インデックス（`expireAfterSeconds: 0`）でレコードごとに有効期限を持ち、pending → completed の遷移は `find_one_and_update` で原子的に行う（結果の二重配送防止） |
| `admin_credential_repository.py` | 観測用ダッシュボード（`handlers/dashboard_server.py`）のログインに使う管理者パスワード（bcrypt ハッシュ）のリポジトリ。`admin_credentials` コレクションに固定 `_id` で 1 件だけ保持する。`$setOnInsert` の upsert で登録するため、既にある場合は上書きせず False を返す（再設定の禁止を DB 側でも担保）。パスワードを忘れた場合はこのレコードを手動削除すると再設定が有効になる |
| `client_token_repository.py` | 共有 HTTP サーバー（`handlers/http_server.py`）の Bearer 認証に使うクライアントトークンを `client_tokens` コレクションで管理する。保存するのは SHA-256 ハッシュ（`_id` と `token_hash`）・`label`・`created_at` だけで平文は保存しない。有効期限は持たず、同じ `label` の再発行（`replace`）で古いものを置き換えて失効させる。既定の `label` は `DEFAULT_LABEL = "default"`（特定のクライアント名は入れない）。照合は `verify_client_token`（拡張が `deferred` で載せたルートからも使う）、ハッシュ化は `hash_client_token`。発行 CLI はコアに持たずホスト側に置く。インデックスは共有 HTTP サーバーの起動時に作る |
| `llm_usage_repository.py` | LLM のトークン使用量の記録を `llm_usage` コレクションに保存・集計する。`expire_at` の TTL インデックス（`expireAfterSeconds: 0`。保持日数の変更は以後の記録から効く）と `created_at` のインデックスを張る。`summarize(since)`（合計）と `aggregate(since, group_by, timezone)`（`day`＝暦日 / `provider`＝プロバイダー名とモデル名 / `entry`＝入口）は `calls` / `input_tokens` / `output_tokens` / `total_tokens` / `unknown_calls` / `cost` / `priced_calls` / `duration_ms` を返す |
| `extension_override_repository.py` | 拡張ごとの上書きを `extension_overrides` コレクションで読むリポジトリ（1 拡張 1 ドキュメント。`extension` に `Extension.name` を持ちユニークインデックスを張る）。ドキュメントはトップレベルのキー（今は `prompt` / `tasks`。将来 `settings`）の一部だけを持ってよく、キーの解釈は呼び出し側（`prompt` は `services/memory_manager.py`、`tasks` は `handlers/task_handler.py`）が行う。読み込み（`find_by_extensions(names)`。拡張名 → ドキュメント。名前が空なら DB を読まない / `find_one(name)`）と、指定したキーだけの書き込み（`update_overrides(name, set_fields, unset_fields)`。ドット区切りのパスを 1 回の `update_one` で `$set` / `$unset` し、`$set` があるときだけ upsert して `updated_at`（UTC）を書く。空の要素・`$` 始まりの要素・set と unset の重複は `ValueError`）を持つ。書き込みは観測用ダッシュボードの 設定画面（`handlers/dashboard_extensions.py`）が使う |
| `extension_settings_repository.py` | 画面管理の拡張設定（`Extension.settings_model()`）を `extension_settings` コレクションで読み書きするリポジトリ（1 拡張 1 ドキュメント。`extension` にユニークインデックス、`values` に検証済みの一式、`updated_at` は UTC）。`find_one(name)` と、一式を 1 回の `replace_one`（upsert）で置き換える `save(name, values)` を持つ。値の検証は `services/extension_settings.py` が行う |
| `admin_session_repository.py` | 上記の管理者ログインのセッションを `admin_sessions` コレクションで管理するリポジトリ。保存するのはセッション ID の SHA-256 ハッシュ（`_id`）と `expires_at`（発行時刻 + 30 日）で、生のセッション ID は保持しない。`expires_at` の TTL インデックス（`expireAfterSeconds: 0`）は放置セッションの掃除用途で、認証判定は `find_valid` が `expires_at > 現在時刻` を毎回比較して行う。ログアウト時は `delete` で即座に消す |

### templates/ — ホストがコピーして使う見本 (`src/lilla_core/templates/`)
| ファイル | 役割 |
|----------|------|
| `llm_resolver.py` | `type: resolver` 用スクリプトの見本（`resolve(ctx)`）。既定は `None` を返して `fallback` に任せ、`CHANNEL_PROVIDERS`（登録チャンネル名 → キー）と `VISION_PROVIDER`（`has_image` のときのキー）を埋めると分岐が効く。`FAILOVER_PROVIDERS` を埋めると、失敗後の選び直しと記憶中のプロバイダーで、失敗したもの・記憶中のもの以外の最初の名前へ回す。判定モデル呼び出しはコメントの例のみ |

### tool_support/ — ツール開発者向け共通ヘルパー (`src/lilla_core/tool_support/`)
`execute(input, context) -> dict` というツールの契約自体は変えず、ツール本体の実装の中でだけ
任意に使える薄いラッパー・ヘルパー群を置く場所（いずれも opt-in）。

| ファイル | 役割 |
|----------|------|
| `tool_result.py` | LLM ツールの標準結果辞書（`success` / `tool_name` / `memory_entry` / `needs_auth` / `needs_auth_list` / `data` / `error`）を成功・失敗・再認証要求の用途別に生成する共通ヘルパー（`tool_success` / `tool_error` / `tool_needs_auth` / `tool_reauth_required`） |
| `context_ex.py` | `execute(input, context)` の `context`(dict) を便利に扱う薄いラッパー（`ContextEx`、opt-in）。`call_tool` の注入を前提とし、ローダー側の dict ベース処理には影響しない |
| `tool_response_ex.py` | ツール実行結果 dict（`success` / `tool_name` / `data` / `error` 形式）を便利に扱う薄いラッパー（`ToolResponseEx`、opt-in） |
| `date_range.py` | `today` / `yesterday` / `tomorrow` / `last_N_days` / `next_N_days` / `this_week` / `last_week` / `YYYY-MM-DD` / `YYYY-MM-DD/YYYY-MM-DD` 形式の日付範囲 Value Object（`DateRange`。週は日曜始まり・土曜終わり）と、時刻まで指定できる `DateTimeRange`。相対指定の基準日は `local_timezone()` が解決したタイムゾーンのカレンダー日付 |
| `mongodata.py` | `!mongodata` と同じ形で MongoDB へ書き込むヘルパー（`save_document(collection, payload, key=None)`）。`key` があれば `{key: 値}` を条件に `$set` で upsert、無ければ insert し、`_id` は除いて書く（呼び出し元の dict は変えない）。書き込めるのは `commands.mongodata.allowed_collections` のコレクションだけで、空・許可外は `CollectionNotAllowedError`、`key` のフィールドが無ければ `KeyFieldMissingError`（どちらも `MongoDataError` ＝ `ValueError` の派生）、payload が dict でなければ `TypeError`、MongoDB の例外はそのまま伝える。`get_config` / `create_mongo_client` は関数内で遅延 import する。`commands/mongodata.py` もこの関数で書き込み、例外を従来の文言の `notify_error` に変換する |
| `jev.py` | TypeSafe System One（Jev）を呼ぶ任意の判定ヘルパー（`ask_jev`）。state と型のある質問（`choice_question` / `score_question` / `noul_question` で組み立てるか同じ形の dict）を `send_http_request` で POST 1 本送り、答えを `ChoiceAnswer` / `ScoreAnswer` / `NoulAnswer` で返す。コアのどこからも import せず（import しない限り外部へ出ない）、SDK などの依存も足さない。API キーは引数か環境変数 `TYPESAFE_API_KEY`（YAML には書かない）、エンドポイント・モデル・タイムアウトは引数で上書きできる。失敗は `JevError` の派生（`JevConfigError` / `JevRequestError` / `JevResponseError`）。プロバイダー名への変換や閾値の方針は持たず、呼び出し側に置く |

### builtin_tools/ — コア組み込みツール (`src/lilla_core/builtin_tools/`)
個人データ・外部サービス依存の無い、コア単体でも動くツールを置く場所。`pip install`
するだけで使える組み込みツールの実例。このディレクトリは `loaders/tool_paths.py` の
`BUILTIN_TOOLS_ROOT` として**常に最後のツール探索ルート**に入るため、ツール YAML の
`type` にはファイル名（`task_scheduled_llm` など）を書く（正の書き方）。ドット区切りの
import パス（`lilla_core.builtin_tools.task_scheduled_llm`。`is_import_path`）も引き続き
使える。`${CONFIG_ROOT}/tools/` に YAML を置いた人だけが有効化する opt-in で、探索ルートに
入っていてもコアが自動で読み込むことはない。

| ファイル | 役割 |
|----------|------|
| `llm_conversation_get.py` | 会話履歴を期間・キーワード・発言者で検索する LLM ツール（SCHEMA 上の関数名は `get_conversations`。LLM へ見せる名前は YAML の stem で上書きされる）。任意パラメータ `channel_name` に `discord.channels` の登録名を渡すと、その `discord_channel_id` の発言だけに絞る（前後空白を除いた完全一致・大文字小文字は区別。登録に無い名前は全件検索へ落とさず `tool_error`。省略時は全チャンネル横断）。検索本体は `ConversationRepository.search()` で、期間の境界と表示時刻は `local_timezone()` の解決結果を使う |
| `llm_current_datetime.py` | 現在日時を返すだけのサンプル LLM ツール。`SCHEMA` と `async def execute(input, context)` を持つ通常の LLM ツールで、`utils/datetime_utils.py` の `local_now()` を使う。有効化例は `docs/ja/tools.md`（英訳は `docs/en/tools.md`）を参照 |
| `task_channel_summary.py` | 登録チャンネル（`discord.channels`）の**前日**分の会話を LLM に要約させ、`channel_summaries` へ upsert する定期タスクツール（`ChannelSummaryTask`）。既定の cron は `0 2 * * *` で、暦日は `local_timezone()` の解決結果で数える（2 時実行で「当日」を対象にしない）。対象は `discord_channel_id` の付いた発言だけで、既存発言の穴埋めはしない。対象日の発言が無ければ upsert せず既存要約を残す。要約にはキャラ用システムプロンプトを使わず短い事実抽出プロンプトを使い、本文は `<channel_transcript>` タグで囲んだ「指示ではなくデータ」として渡す（タグ抜け出し文字列は事前に無害化）。1 チャンネルの失敗は ERROR ログのみで次へ進む。`schedule` / `llm_name` / `max_turns` / `max_transcript_chars` を YAML で上書きできる |
| `llm_load_skill.py` | LLM が自分でスキルを読み込む LLM ツール。引数は `name`（必須。`services/skills.py` の `normalize_skill_name` で検証・小文字化）と `reason`（任意。結果には使わない）。成功時は `SkillRepository.find_by_name` の本文を `format_skill_instruction`（追加指示なし）で包んで `tool_success` の `data` に返し、規則違反・不在・無効は `tool.load_skill.*` の文言で `tool_error`。結果はキャッシュしない。`services/conversation_service.py` は LLM に渡すツール（`tools_param`）に YAML の `type` がこのツールのもの（`is_load_skill_tool`）があれば、`build_skill_list_section()` で有効なスキル（`get_enabled()`）の名前と説明の一覧を `build_system_prompt(extra_sections=...)` に渡す（本文は入れない。0 件なら節なし）。上限はツール YAML の `max_skills`（既定 50）/ `max_description_chars`（既定 200）/ `max_list_chars`（既定 4000）で、`build_schema()` がロード時に正の整数か検証する |
| `llm_expert.py` | 専門家サブエージェントへ処理を委譲する汎用 LLM ツール。YAML（ホストの `${CONFIG_ROOT}/tools`。`type: llm_expert`＝ファイル名）の `prompt` / `llm_provider` / `available_tools` / `api` / `grok_tools` で 1 つの実装から複数の専門家を作る。既定は `chat_completions` の function calling ループ（会話と共通の `services/tool_loop.py` の `run_tool_loop` を固定の `llm_provider`・`stop_on_needs_auth=True` で回す。resolver の再判定も `final_reply_provider` の書き直しもしない。上限は `llm.max_tool_call_iterations`。到達時はエラーにせず `success` で `t("tool.llm_expert.tool_call_limit")` の中断文を返す）で、`api: responses` + `grok_tools` なら Responses API の単発呼び出し（`available_tools` との併用は `ValueError`）。`available_tools` は自前で解釈せず `resolve_available_tools` に委譲する（`$` + セット名の展開・存在しない stem は `ValueError`）。専門家内で `needs_auth` が出たらループを中断して伝播する |
| `task_scheduled_llm.py` | スケジュール実行で LLM に処理を委譲し、必要なときだけ Discord へ通知する定期タスクツール（`ScheduledLlmTask`）。YAML から `schedule`（cron）・`target`（`dm:` / `channel:`。`{DISCORD_MY_USER_ID}` は実行時に `discord.my_user_id` へ置換）・`llm_provider`（必須。無ければ初期化で `ValueError`）・`prompt`（必須。`utils/resource_loader.py` の `load_text_resources` にそのまま渡す source spec）を読む。読み込んだプロンプトは `render_or_raw` で Jinja2 テンプレートとして展開し、`current_hour` の基準時刻は context の `now`（無ければ今）を `local_timezone()` へ合わせたもの（以前の `{{now}}` の置き換えは lilla-core#350 で廃止）。任意の `max_tool_call_iterations`（正の int。int 以外・bool・1 未満は初期化で `ValueError`）を書くとそのタスクだけツール呼び出しの往復上限を上書きし、省略時は `llm.max_tool_call_iterations` を使う（`run_conversation` の同名引数へ渡す。`None` ならグローバル）。派生クラスは `_template_variables(context)`（非同期。既定は `{}`）でプロンプトの展開に変数を足せ、`None` を返すとその回は LLM を呼ばない（INFO ログだけ）。`client_type="task"` で `run_conversation` を 1 回呼び、返答が `NO_NOTIFICATION`（前後の空白・`*` で囲んだ形も同じ扱い）または空なら会話履歴にも残さず Discord へも送らない。それ以外は `services/message_util.py` の `send_to_discord` に会話リポジトリを渡してアシスタント発言だけ履歴へ追記しつつ `target` へ送る。`target` 未設定・プロンプトが空のときは LLM を呼ばず WARNING のみ。実行中の例外は ERROR ログだけで外へ漏らさない。拡張が同梱したタスク（ローダーが config に入れる `_extension` / `_override_keys`）は、`extension_overrides` の `tasks.<ツール名>.prompt` を `_build_prompt` で既定と `compose_extension_prompt` の規則で合成する（上書きファイルに `prompt` があれば読まない。不正・読み込み失敗は WARNING で既定）。派生クラスは `prompt_variable_names()` でプロンプトの変数名を申告する |

### extensions/ — 公式拡張パック (`src/lilla_core/extensions/`)
コアに同梱する `Extension` の実装。コア本体からは import されず（`tests/extensions/test_official_extension_pack.py`
が検査する）、`${CONFIG_ROOT}/extensions/<拡張名>/extension.yaml` を置いたときだけ読み込まれる（`module` は省略できる。ひな形は各パッケージの `config_template/`。`Extension.config_template_dir()`）。各パッケージの
`__init__.py` はモジュールの import 時に `extension` を生成するため、サブモジュールを
トップレベルで import しない。利用者向けの説明は `docs/ja/google.md`（英訳 `docs/en/google.md`）・`docs/ja/files.md`（英訳 `docs/en/files.md`）・`docs/ja/web.md`・`docs/ja/notes.md`・`docs/ja/diary.md`・`docs/ja/memory.md`。保存先の共通インタフェースは `docs/ja/file-storage.md`。

| ファイル | 役割 |
|----------|------|
| `google_oauth/__init__.py` | `GoogleOAuthExtension`（`name = "google-oauth"`）と `extensions.google_oauth` のモデル `GoogleConfig`（`client_id` / `redirect_uri`。全項目に既定値）。申告するのは `config_model()`・`env_fields()`（`google_client_secret` → `GOOGLE_CLIENT_SECRET`）・`locale_dirs()`（`google_oauth/locales/`）・`dashboard_public_routes()`（`GET /oauth/google-oauth/callback`。接頭辞はコアの `DASHBOARD_PUBLIC_PREFIX` を参照せずリテラルで書く）。他の拡張に依存しないため、Calendar 抜きで単独でも載せられる |
| `google_oauth/client.py` | Google API クライアントの共通基底クラス `GoogleOAuthClient`。サブクラス（Calendar や利用者側の Tasks / Health など）は `CREDENTIAL_TYPE` と `SCOPES` だけを定義する。設定からの組み立て（`from_config()`。`get_section("google-oauth", GoogleConfig)` と `cfg.env.google_client_secret` を読む）・認証ヘッダ（`_auth_headers`）・JSON リクエスト（`_request_json`）・認可フロー開始（`start_authentication`）を共通提供する |
| `google_oauth/token.py` | アクセストークンの取得・リフレッシュ（`get_google_access_token`。invalid_grant は `ReauthenticationRequiredError`）と認可 URL の組み立て（`start_google_authentication`。`state` は `{credential_type}:{乱数}` で、種別ごとに `credentials` へ保存する）。スコープ定数は持たない |
| `google_oauth/callback.py` | `GET /oauth/google-oauth/callback`（認可コード → トークンの交換）。認証の外側に載る公開ルートのため、`state` から復元した種別の保存済み `state` と完全一致しない要求は 400 で弾き、一致した直後に `state` を消す。credential_type を固定の一覧では絞らない（どの種別が来るかは継承する拡張ごとに決まるため。発行していない `state` は照合で弾ける）。完了時の文言は `t("google-oauth.callback.completed")` |
| `google_oauth/locales/{ja,en}.yaml` | 上記の文言カタログ（トップレベルは `google-oauth` のみ） |
| `google_calendar/__init__.py` | `GoogleCalendarExtension`（`name = "google-calendar"`、`requires = ("google-oauth",)`）と `extensions.google_calendar` のモデル（`GoogleCalendarConfig` / `CalendarEntryConfig`。`calendars` のみ）。`required_env_fields()` で `google_client_secret` を要求し、`tool_roots()` で同梱の `tools/` をツール探索ルートへ足す（YAML は利用者の `${CONFIG_ROOT}/tools` のものを使い、`tool_config_roots()` での同梱はしない）。TZ 設定は持たず `ui.timezone` を使う |
| `google_calendar/client.py` | `GoogleCalendarClient`（`CREDENTIAL_TYPE = "google_calendar"`、スコープは `calendar.events` のみ）。複数カレンダーの予定の取得・マージ（`get_events`。各要素は取得元カレンダー ID と予定の組 `CalendarEvent`）と作成（`create_event`。時間指定の `timeZone` は `ui.timezone` から解決した IANA 名）。シングルトンは `get_google_calendar_client()` |
| `google_calendar/event_summary.py` | LLM へ返す予定の要約（`summarize_event`）。項目をホワイトリスト（`calendar` / `summary` / `start` / `end` / `all_day` と、値があれば `status` / `location` / `description`）に絞り、`organizer` / `creator` / `attendees` / `htmlLink` などメールアドレスやカレンダー ID を含みうる項目は返さない。終日の `end` は inclusive に直す。後方互換モードの汎用名は `generic_calendar_name()`（`calendar_1` …）。取得・作成の両ツールが共有する |
| `google_calendar/tools/llm_google_calendar_get.py` | （LLM ツール）予定の取得。各予定を `summarize_event` で絞り、取得元カレンダーの `friendly_name`（`calendars` が空なら汎用名。ID は出さない）を付ける。カレンダー一覧は `get_section("google-calendar", GoogleCalendarConfig)` から読む |
| `google_calendar/tools/llm_google_calendar_create.py` | （LLM ツール）予定の作成。書き込み先は `calendars` に登録済みの `friendly_name` に限る。`build_schema` で `friendly_name` 一覧を `calendar` パラメータの enum へ注入する。戻り値は作成した予定を `summarize_event` で絞った要約（API の応答や `htmlLink` は返さない） |
| `google_drive/__init__.py` | `GoogleDriveExtension`（`name = "google-drive"`、`requires = ("google-oauth",)`）と `extensions.google_drive` のモデル `GoogleDriveConfig`（`read_only_folders` / `writable_folders`（フォルダ ID のホワイトリスト。空白だけの ID・両方に同じ ID は起動時に落とす）/ `write_scope`（`file` 既定 / `full`）/ `max_read_chars`（既定 100,000）。`extra="forbid"`。全項目に既定値）。`required_env_fields()` で `google_client_secret` を要求し、`tool_roots()` で同梱の `tools/` を足す（YAML は同梱しない） |
| `google_drive/client.py` | `GoogleDriveClient`（`CREDENTIAL_TYPE = "google_drive"`。Drive と Sheets で認可は 1 つ）。スコープは `scopes_for()` が設定から決め（読み取りは `drive.readonly` + `spreadsheets.readonly`、書き込み可能フォルダがあれば `file` なら `drive.file` を足し、`full` なら `drive` + `spreadsheets.readonly`）、`from_config()` がインスタンスの `SCOPES` に入れる。`_get_access_token()` は `credentials` の `scopes`（認可時に許可されたもの）が足りなければ `ReauthenticationRequiredError` にする（設定変更でスコープが増えたら認可し直させる）。メタデータ取得・全ドライブ検索（`corpora=allDrives`）・本文取得（`alt=media`）・新規作成（multipart 1 回）・上書き（`uploadType=media` の PATCH）・Sheets の値の取得（範囲は URL エンコード）。ホワイトリストは見ない。シングルトンは `get_google_drive_client()` |
| `google_drive/access.py` | ホワイトリスト判定。`is_valid_drive_id()`（LLM から受けた ID を URL のパスへ入れる前の形式検査。`[A-Za-z0-9_-]{1,256}`）と、ファイル自身から親を 1 段ずつ辿り最も近いホワイトリストのフォルダで `Access`（`NONE` / `READ` / `WRITE`）を決める `AccessResolver`（同じ段で両方に当たれば READ。見えない親（403 / 404）で打ち切り、循環・`MAX_ANCESTOR_DEPTH` 超えは NONE。親の取得結果は 1 回のツール実行の間だけキャッシュする）。共有ドライブはドライブ ID が最上位の親になるため、ホワイトリストに書けば対象になる |
| `google_drive/tool_support.py` | ツール共通の処理。設定の取得（`load_config`）・判定器の組み立て・`text/*` かつゴミ箱に無いかの判定・名前からの MIME タイプ（`.md` は `text/markdown`、`text/*` にならなければ `text/plain`）・切り詰め・LLM へ返すファイル情報の整形（親 ID は返さない）・API エラーの文言化（404 はホワイトリスト外と同じ `NOT_FOUND_MESSAGE`）。`run_drive_operation()` が設定とクライアントを用意し、再認証は `tool_reauth_required`、API エラー・その他の例外は `tool_error` に変換する |
| `google_drive/tools/llm_google_drive_search_text.py` | （LLM ツール。関数名 `google_drive_search_text`）`fullText contains` + `mimeType contains 'text/'` + `trashed = false` で全体を検索し（Drive の検索は「配下すべて」を条件にできないため）、ホワイトリスト配下だけを `limit`（既定 10・上限 50）件まで返す。辿るのは 100 件 × 5 ページまでで、続きが残れば `more_results_may_exist` |
| `google_drive/tools/llm_google_drive_get_text.py` | （LLM ツール。関数名 `google_drive_get_text`）テキストファイルの本文を `max_read_chars` で切り詰めて返す。ホワイトリスト外・`text/*` 以外・ゴミ箱・不在は同じエラー |
| `google_drive/tools/llm_google_drive_write_text.py` | （LLM ツール。関数名 `google_drive_write_text`）`file_id` ありは既存テキストファイルの上書き（MIME タイプ・名前・置き場所は変えない。`name` / `parent_folder_id` の同時指定は拒否）、なしは `name` と `parent_folder_id`（必須）で新規作成。どちらも `Access.WRITE` のときだけ。`write_scope: file` で API が 403 / 404 を返したら、上書きなら「作成したファイルしか上書きできない」、新規作成なら「作成していないフォルダには作成できない可能性がある」旨を返す |
| `google_drive/tools/llm_google_sheets_get_range.py` | （LLM ツール。関数名 `google_sheets_get_range`）Drive のメタデータでスプレッドシートかとホワイトリストを確かめてから、A1 記法の範囲の値を返す（読み取り専用）。セルの文字数の合計が `max_read_chars` を超える行から先は切り詰める |
| `files/__init__.py` | `FilesExtension`（`name = "files"`。他の拡張に依存しない）と `extensions.files` のモデル `FilesConfig`（`read_only_dirs` / `writable_dirs`（ディレクトリのホワイトリスト。各要素はパス文字列か `FilesDirectory`（`path` / `name`）で、文字列は `{"path": ...}` として受ける。パスは絶対パスのみ・URL 形式は拒否。LLM から指す名前 `label` は `name`、省略時はパスの末尾の要素で、空・区切りを含む・重複・同じパスの両方への記載は起動時に落とす）/ `max_read_chars`（既定 100,000）。`extra="forbid"`。全項目に既定値）。`tool_roots()` で同梱の `tools/`、`locale_dirs()` で `locales/` を足す（YAML は同梱しない）。`file_storages()` で保存先 `files`（`storage.FilesStorage`）を申告する |
| `files/access.py` | パスの解決とアクセス判定。LLM とやりとりするパスは「ディレクトリの名前/相対パス」（`split_logical_path` が `\` も区切りとして受け、絶対パス・ドライブ名・`..`・NUL を `FilePathError` で拒否）。`FileAccessError` はコアの `FileStorageError` の派生で、種類ごとの `FilePathError` / `FileNotAllowedError` / `FileWriteDeniedError` / `FileAlreadyExistsError` / `FileNotTextAccessError` は対応する `FileStorage*Error` も継承する。`resolve_target()` が先頭の名前で選んだディレクトリの実体パス（`os.path.realpath`）の配下にあることを確かめ（リンクで外や別のホワイトリストへ出る経路も拒否）、`access_for()` が実体パスを含む最も深いディレクトリで `Access`（`NONE` / `READ` / `WRITE`。同じ深さなら READ）を決める。TOCTOU は防がない |
| `files/storage.py` | 読み書きの本体（同期）。`write_text`（`mode` ごとの書き込み・書き込み可否・既存・追記前のテキスト判定・親の作成）/ `read_text`（ディレクトリの拒否と UTF-8 の読み取り）/ `list_dir`（直下を名前順。外を指すリンク・壊れたリンクは出さない。`DirEntry`）を LLM ツールと `FilesStorage` が共有する。`FilesStorage`（コアの `FileStorage`）は設定を呼び出しのたびに読み、`asyncio.to_thread` で実行して OS の不在・権限を `FileStorageNotFoundError` / `FileStoragePermissionError` に、テキストでない・大きすぎるを `FileStorageNotTextError` にする。書き込み可能なディレクトリが無ければ `read_only` |
| `files/tool_support.py` | ツール共通の処理。設定の取得（`load_config`）・UTF-8 テキストとしての読み取り（`decode_text` / `read_text_file`。先頭 8KB の NUL か UTF-8 として読めなければ `NotTextError`、BOM は除去、大きさの上限超えは `FileTooLargeError`。追記前の先頭 8KB だけの検査は `ensure_text_head`）・更新日時の整形。`run_file_operation()` が同期の操作を `asyncio.to_thread` で実行し、`FileAccessError` はその文言、不在・権限は短い文言、それ以外の例外は汎用の文言にして `notify_error`（文脈は `t("files.tool.unexpected_error")`。Discord クライアントは context の `discord_client`、無ければ `bot_client.bot`）へ流す |
| `files/tools/llm_file_list.py` | （LLM ツール。関数名 `file_list`）直下のエントリ（`path` / `name` / `type` / `size` / `modified_time` / `writable`）を名前順に返す（再帰しない・`pattern` のグロブで絞り込み・500 件で切り詰め）。空文字はホワイトリストのディレクトリの一覧。外を指すエントリは出さない |
| `files/tools/llm_file_read.py` | （LLM ツール。関数名 `file_read`）UTF-8 テキストを `offset` / `limit`（文字数。上限 `max_read_chars`）で返し、続きがあれば `truncated` と `next_offset`。テキストとして読めないファイル・50MB 超は中身を返さない |
| `files/tools/llm_file_write.py` | （LLM ツール。関数名 `file_write`）`Access.WRITE` のときだけ UTF-8（BOM 無し・改行変換なし）で書く。`mode` は `create`（既存なら失敗）/ `overwrite` / `append`（後 2 つは無ければ作る。`append` は既存ファイルの先頭を `ensure_text_head` で確かめ、UTF-8 のテキストとして読めなければ断る）。親ディレクトリは作る |
| `files/tools/llm_file_search.py` | （LLM ツール。関数名 `file_search`）配下（空文字ならすべて）のテキストファイルから `query` を含む行を大文字小文字を区別せずに探す。読めないファイル（`NotTextError` / `FileTooLargeError` / `OSError`。それ以外の例外は `run_file_operation` へ上げる）・5MB 超は黙って飛ばし、空文字の全体検索では存在しないディレクトリも飛ばす。外を指すファイルは読まずディレクトリのリンクは辿らない。該当 50 件・読むファイル 2,000 件で切り詰めて `truncated` |
| `web/__init__.py` | `WebExtension`（`name = "web"`。他の拡張に依存しない）と `extensions.web` のモデル `WebConfig`（`provider`（`deepseek` のみ）/ `deepseek`（`DeepSeekConfig`。`api_key_env`（環境変数名の形だけを受け付ける）/ `base_url` / `timeout`）。`extra="forbid"`。全項目に既定値）。申告は `config_model()`・`display_name()`・`tool_roots()`（`tools/`）・`tool_config_roots()`（`tool_configs/`。3 つのツールの YAML を同梱）・`config_template_dir()`（セット `web` は雛形にだけある） |
| `web/web_tools.py` | ツール共通の処理。`call_web_api()` が設定と API キー（環境変数）を読み、`send_http_request` で送って応答の JSON を返す。失敗は LLM へ見せてよい短い文言の `WebToolError` に変換し（プロキシの拒否は API の 403 と区別する）、応答本文と API キーは載せない。`wrap_external_content()` が外部のデータを `<external_content source=… url=…>` で囲み、中の同名のタグを `neutralize_tag` で無害化する |
| `web/tools/llm_web_{search,fetch}.py` | （LLM ツール）検索（`need_content` は false 固定。`title` / `url` / `summary` / `site_name` / `date` だけを返す）と、ページ取得（URL の形式だけを検査し、出どころは制限しない。本文は YAML の `max_content_chars` で切り、`offset` / `next_offset` で続きを読む） |
| `web/tools/llm_web_expert.py` | （LLM ツール）組み込みの `llm_expert` のラッパー。空の `prompt`（同梱の `prompts/` から `ui.locale` → `ja` → `en`）と `available_tools`（`llm_web_search` / `llm_web_fetch`。`$web` は利用者の `extension.yaml` にしか無いため使わない）を既定値で埋め、回答を `<external_content>` で囲む。同梱の YAML は `prompt` / `llm_provider` を `null` で書き、別の専門家の中から呼ばれたときに外側の値が context 経由で混ざらないようにしている |
| `notes/__init__.py` | `NotesExtension`（`name = "notes"`。他の拡張に依存しない）と `extensions.notes` のモデル `NotesConfig`（`max_content_chars`（既定 1,000,000・上限 3,000,000）/ `max_read_chars`（既定 100,000）/ `repo_path`（絶対パスのみ。既定 `/app/data/notes.git`）/ `deletion_alert_lines`（既定 50・1 以上）。`extra="forbid"`。廃止した `history_retention_days` は `_reject_removed_keys` が移行先を示して落とす。全項目に既定値で節ごと省略できる）。申告は `config_model()`・`setup()`（`get_notes_repo().init_repository()`。開けなくても例外を投げず ERROR ログだけで起動を続ける。ほかの拡張の起動を巻き込まないため）・`tool_roots()`（`tools/`）・`tool_config_roots()`（`tool_configs/`。4 つのツールの YAML を同梱し既定で有効。通常会話で使うには `tools.sets.main` に並べる）・`locale_dirs()`・`default_prompt()`（ルート直下へは書けないことと書けるトップレベルディレクトリを `paths.writable_top_level_dirs()`（notes 自身の `user/` と、拡張が `notes_directories()` で宣言したディレクトリ）から組み立てた `ja` / `en`）・`notes_directories()`（notes 自身の `user/`。`paths.CORE_WRITABLE_TOP_LEVEL_DIRS`）・`file_storages()`（保存先 `notes`）・`dashboard_page()`（常用ナビの「ノート」。ラベルはダッシュボードに合わせて日本語の直書き）・`dashboard_static_dir()`（`dashboard/page.js`）・`dashboard_routes()`（`dashboard_api.build_routes()`）・`http_routes()`（`git_http.build_routes()`。共有 HTTP サーバーの `/notes.git`） |
| `notes/errors.py` | 例外。`NotesError`（`FileStorageError` の派生）と `NotesPathError`（パスの形式・ファイルとディレクトリの食い違い）/ `NotesNotFoundError` / `NotesExistsError` / `NotesTooLargeError`。派生の 4 つは対応する `FileStorage*Error` も継承する（大きすぎるは `FileStorageNotTextError`） |
| `notes/paths.py` | 論理パスの規則（`normalize_path`。`/` 区切りの相対パス。先頭・末尾の `/`・空の要素・`.` / `..`・`\`・制御文字・前後に空白のある要素・512 文字 / 要素 255 文字超えを拒否し、NFC へ正規化する。`allow_empty` で最上位の空文字を許す）と、書き込める場所の規則（`check_writable_path`。ルート直下のファイルと、`writable_top_level_dirs()`（notes 自身の `user/`＝`CORE_WRITABLE_TOP_LEVEL_DIRS` に、ロード済みの拡張が `notes_directories()` で宣言したディレクトリをロード順に足したもの。`default_prompt()` とエラー文 `writable_top_level_message()` もここから組み立てる）に無いトップレベルへの書き込みを `NotesPathError` で拒否する。`service` の `write_note` / `restore_previous_version` と Git の push の検査（`git_http`）が呼び、読み取り・一覧・検索・削除にはかけない） |
| `notes/repository.py` | bare Git リポジトリ（dulwich。作業ツリーなし）のリポジトリ（`NotesRepository(repo_path)` / `get_notes_repo`）。`init_repository()` は無いか空のディレクトリなら `main` を持つ bare リポジトリを作ってルートの `.gitignore`（`INITIAL_GITIGNORE`。OS の不要ファイル）を初期コミットし（既存のリポジトリには足さない）、ファイル・空でない Git 以外・作業ツリーのあるリポジトリは `RuntimeError`（読み書きのたびにも開き直す）。`main` の先頭ごとの索引（パス → ブロブ・作成 / 更新日時・最後に変えたコミット）をメモリに持ち、先頭が進めば第 1 親をたどって差分だけ足す（たどれなければ作り直す）。読み取りは `get` / `get_meta` / `has_children` / `list_under` / `search`（最新のツリーを順に読む大文字小文字を区別しない部分一致。起点がファイルならそのファイルだけ）/ `get_version`（最後に変えたコミットの親の内容と、メッセージの先頭の種類 `REASONS`・そのコミットの時刻。最後が作成なら None）。書き込みは `commit(changes, message)`（パス → 本文、None は削除を 1 コミットに。内容が変わらなければコミットせず `commit_id` は None。`set_if_equals` で先頭が動いていたら `RuntimeError`）だけで、直列化用の `write_lock`（`asyncio.Lock`）は呼び出し側（`service`）が検査と合わせて取る。同期の処理は `asyncio.to_thread` で動かす |
| `notes/service.py` | 業務ロジック。パスの検証、`max_content_chars`（追記は合計）の検査、ファイルとディレクトリの整合（配下があるパス・祖先がファイルのパスへは書かない）、直下のエントリの導出（`list_entries`。ディレクトリはパスの接頭辞から作り、更新日時は配下の最新）、行単位の検索（`search`。読むノート 2,000 件・該当 50 行で `truncated`）、削除・直前の版・復元（どの書き込みも `write_lock` の中で「検査 → コミット」し、メッセージは `{種類}: {パス}`）。上書き・削除・復元で消えた行が `deletion_alert_lines` 以上なら、`notify_changes` 経由で `alert_if_large_deletion_changes` が差分（`diff_stats`）を取り、`notify_warning` でパス・行数・コミットのハッシュ（文言は `t("notes.alert.large_deletion")`）と `.patch` の添付（`MAX_ALERT_PATCH_CHARS` で切り詰め）を送る（失敗は WARNING ログのみで書き込みは成功のまま）。拡張が `notes_watched_paths()` で申告したファイルが変わったら、作成・追記を含めて `alert_watched_changes` が同じ形で `notify_info`（INFO）で知らせる（`t("notes.alert.watched_change")`）。`write_note` / `notify_changes` のキーワード引数 `source` が `SOURCE_LLM_TOOL`（`llm_notes_write` だけが渡す。既定は `SOURCE_OTHER`）なら、`alert_front_matter_changes` が FrontMatter の `lilla-` で始まるキーの追加・変更・削除を、パス・前後の値・コミットとともに `notify_warning` で警告する（`t("notes.alert.front_matter_*")`。FrontMatter を読めない・通知の失敗は WARNING ログのみ）。`NotesStorage`・LLM ツール・ダッシュボードの API が共有する。設定（`load_config`）とリポジトリ（`_repo`）は呼び出しのたびに引く |
| `notes/storage.py` | `NotesStorage`（コアの `FileStorage`）。`service` を呼ぶだけ |
| `notes/git_http.py` | 共有 HTTP サーバーの `/notes.git` で bare リポジトリを Git smart HTTP（`info/refs` / `git-upload-pack` / `git-receive-pack`）で公開する（`NotesExtension.http_routes()` が `build_routes()` を返す。認証は既定の Bearer。有効 / 無効の設定と権限の区別は持たない）。dulwich の `UploadPackHandler` / `ReceivePackHandler` を直接呼び、本文と応答は一時ファイルに置いてスレッドで処理する（`Content-Encoding: gzip` は aiohttp が展開。本文は `MAX_REQUEST_BYTES` まで、超えたら 413）。リクエストごとに `Repo` を開き直し、`NotesRepository` の `Repo` を別スレッドから触らない。push は `write_lock` の中で処理し、`_GuardedReceivePackHandler._on_update`（dulwich の update フック）で `check_ref_update`（`main` だけ・削除と fast-forward でない更新と古い `main` を元にした更新を断る）と `check_pushed_commits`（`old` から届かない全コミットを第 1 親と比べ、追加・変更したファイルに `normalize_path` が同じ値を返すこと・`check_writable_path`（ルートの `.gitignore` だけは除く。push だけの例外）・通常ファイル・UTF-8・`max_content_chars` をかける。削除はどこでも許す。`MAX_PUSH_COMMITS` まで）を通し、断る理由は report-status の `ng` で返す。`main` が進んだら前後のツリーの差分で `service.notify_changes`（大量削除と、申告されたファイルの変更の通知）を呼ぶ |
| `notes/read_cache.py` | `llm_notes_read` のツール結果のキャッシュ。`build_cache_write` が FrontMatter の `lilla-cache-expiration-minutes`（正の整数・分）から `cache_writes` の 1 件（キーはパス・内容は FrontMatter を除いた全文）を作り（無ければ黙って、不正なら WARNING で None）、`invalidate` が `notify_changes` から呼ばれて変わったパスのキャッシュ（`tool_name` は `READ_TOOL_NAME` = `llm_notes_read`）を消す（失敗は WARNING ログだけ）。同梱の YAML は `cache.mode: auto` |
| `notes/tool_support.py` | ツール共通の `run_notes_operation`（`NotesError` はその文言を `tool_error`、それ以外は汎用の文言にして `notify_error`（文脈は `t("notes.tool.unexpected_error")`）へ流す）と時刻の整形 |
| `notes/tools/llm_notes_{list,read,write,search}.py` | （LLM ツール。関数名 `notes_list` / `notes_read` / `notes_write` / `notes_search`）引数・戻り値を `files` 拡張の 4 つのツールとそろえる（`size` は文字数、`writable` は常に true）。削除・移動のツールは無い |
| `notes/dashboard_api.py` | 「ノート」画面の API（`/api/notes` 配下。`files`（一覧）・`file`（GET / PUT（`create` / `overwrite`）/ DELETE）・`search`・`history`・`history/restore`）。パスはクエリ・ボディで受け、失敗は `{"error"}`（400 / 404 / 409 / 413） |
| `notes/dashboard/page.js` | 「ノート」タブの JS モジュール（`mount(el, ctx)` / `unmount()`）。ツリー・閲覧・検索・編集・削除・直前の版。本文は Markdown をレンダリングせず `textContent` で入れる（innerHTML は使わない） |
| `diary/__init__.py` | `DiaryExtension`（`name = "diary"`。他の拡張に依存しない）。`extensions.diary` のモデル `DiaryConfig`（項目なし・`extra="forbid"`）と、ダッシュボードで編集する設定 `DiarySettings`（`settings_model()`。`template`（テンプレの本文そのもの。既定は未設定の `None`）/ `day_rollover`（`HH:MM`。既定 `04:00`。`normalize_hhmm`）/ `faircopy_storage`（`["notes"]` か `[]`。`check_faircopy_storages`）/ `faircopy_path`（notes の `diary/` からの相対パス。既定 `{year}/{month}/{date}.md`。`check_faircopy_path`））。申告は `config_model()`・`settings_model()`・`default_prompt()`（ja / en。コアが Jinja2 で `settings` を入れて展開し、清書がオンのときだけ清書の置き場所を足す）・`startup_repos()`（`get_diary_draft_repo`）・`tool_roots()`（`tools/`）・`tool_config_roots()`（`tool_configs/`。LLM ツール 3 つとタスク 2 つの YAML を同梱）・`locale_dirs()`・`notes_directories()`（`diary`）。サブモジュールはトップレベルで import しない（`DiarySettings` のバリデータは `template_rules` を遅延 import する） |
| `diary/template_rules.py` | テンプレの穴（`<<名前>>`）の正規表現 `HOLE_RE` と、保存時の検証 `check_template`（`DiarySettings` と `service` が共有する） |
| `diary/service.py` | 業務ロジック。設定の読み取り（`load_diary_settings`。処理ごとに 1 回読み、DB から読めない・保存値が不正なら `DiaryDraftError`）、初期ドラフトの生成（`<<date>>` を曜日付きで埋める）、固定文の検証（`validate_content`）、`day_rollover` 基準の書き込み可能時間帯（`writable_window` / `current_writable_date` / `ensure_writable`）、清書（`make_faircopy`。残った穴を `-`、`<<moodscore>>` は残す）、清書のパス（`render_faircopy_path`）。`DiaryDraftError` のメッセージは `tool_error` としてそのまま LLM へ返す |
| `diary/repository.py` | `diary_drafts` コレクション（`_id` が `YYYY-MM-DD`、`content` が Markdown 本文）。`create_if_absent`（`$setOnInsert` の upsert）と `set_content`（丸ごと置換） |
| `diary/tools/llm_diary_draft_{get,set,faircopy_get}.py` | （LLM ツール）下書きの取得（無ければテンプレから作る）・置き換え（日付は引数で受けず `current_writable_date` で決める。固定文が壊れていれば保存しない）・清書の取得（保存しない。YAML は `supported_client_type: task`）。取得の 2 つは `date` を省略するといまの日記日（`resolve_read_date`） |
| `diary/tools/task_diary_llm.py` | 聞き取りタスクのクラス `DiaryLlmTask`（`ScheduledLlmTask` の派生）。`task_hearing_diary` だけを受け付け、YAML で省略した `schedule` / `llm_provider` / `prompt`（同梱の `task_prompts/`）/ `target` / `available_tools`（`$main`）を既定値で埋める |
| `diary/tools/task_diary_faircopy.py` | 清書タスクのクラス `DiaryFaircopyTask`。LLM を通さず、対象日（`current_writable_date`）の清書を `get_file_storage("notes")` で `diary/` の下へ上書きし、書いたパスを `target` へ報告する（`faircopy_storage` がオフなら何もしない。失敗は `notify_error`。文言は `diary.faircopy.*`） |
| `memory/__init__.py` | `MemoryExtension`（`name = "memory"`。`requires = ("notes",)`）。`extensions.memory` のモデル `MemoryConfig`（項目なし・`extra="forbid"`）と、ダッシュボードで編集する設定 `MemorySettings`（`use_in_conversation`（既定オン）/ `day_rollover`（`HH:MM`。既定 `04:00`。`normalize_hhmm`））。申告は `config_model()`・`settings_model()`・`display_name()`・`default_prompt()`（ja / en。`use_in_conversation` がオンのときだけ、使い方と、テンプレートの `notes("memory/core.md")` で読んだ本文を `<long_term_memory>` で囲んで出す。本文中の `<long_term_memory>` / `</long_term_memory>` の形のタグはフィルタ `strip_tag` で取り除く）・`startup_repos()`（`get_remember_repo`）・`tool_roots()`（`tools/`）・`tool_config_roots()`（`tool_configs/`。remember の LLM ツール 2 つと夜間タスク 2 つ）・`notes_directories()`（`memory`）。`memory/core.md` は夜間の整理で頻繁に変わるため `notes_watched_paths()` では申告しない。パスの定数（`CORE_PATH` / `PERSONAL_README_PATH` / `JOURNAL_DIRECTORY`）もここ。サブモジュールはトップレベルで import しない |
| `memory/service.py` | 業務ロジック。設定の読み取り（`load_memory_settings`。読めない・保存値が不正なら `RememberError`）、日付（`parse_date` / `writable_window` / `current_date` / `last_closed_date`（直前に締まった日）/ `ensure_writable` / `journal_path`）、本文の検証（`normalize_content`。`MAX_CONTENT_LENGTH`=2000）、追記・読み取り（`append_entry` / `get_entries`）、夜間タスクへ渡す形（`format_entries_for_prompt`。`<remember_entries>` で囲み、本文中の同名のタグは `strip_tag` で取り除く）。`RememberError` のメッセージは `tool_error` としてそのまま LLM へ返す |
| `memory/repository.py` | `remember` コレクション（`_id` が `YYYY-MM-DD`、`entries` に `{content, created_at}`）。`append_if_absent`（`$setOnInsert` で用意してから「同じ本文を含まない」を条件に `$push`） |
| `memory/tools/llm_remember_{append,get}.py` | （LLM ツール）いまの日付の remember への追記（日付は引数で受けず `current_date` で決める。同じ本文なら `appended: false`）と、追記順の全件の取得（`date` を省略するといまの日付。`resolve_read_date`） |
| `memory/tools/task_memory_llm.py` | 夜間タスクのクラス `MemoryLlmTask`（`ScheduledLlmTask` の派生）。`task_memory_review`（毎日 04:30）と `task_memory_compaction`（毎週月曜 03:30）だけを受け付け、YAML で省略した `schedule` / `llm_provider` / `prompt`（同梱の `task_prompts/`）/ `target` / `available_tools`（notes の 4 つのツール）/ `max_tool_call_iterations`（20）を埋める。`_template_variables()` で、review には `target_date`（`last_closed_date`）と `remember_entries` を（記録が無ければ None で LLM を呼ばない。初回は `templates/` のひな形から `memory/personal/README.md` を作る）、compaction には `journal_path` を（`core.md` が無ければ None）渡す |

### scripts/ — 運用者向け CLI (`src/lilla_core/scripts/`)
運用者が手動で実行する CLI をパッケージ内に置く。wheel に含まれるため `pip install` しただけの
環境（本番イメージ）でも `python -m lilla_core.scripts.<モジュール名>` で動く。設定は bot と
同じ経路（`CONFIG_ROOT` / `.env`）で読む。

| ファイル | 役割 |
|----------|------|
| `issue_client_token.py` | 共有 HTTP サーバーの Bearer 認証（と拡張が `deferred` で載せたルートの接続後認証）用トークンの発行 CLI。`python -m lilla_core.scripts.issue_client_token [--label NAME] [-y]`。`secrets.token_urlsafe(32)` を生成して SHA-256 ハッシュだけを `client_tokens` に保存する（保存は `client_token_repository` の `replace`）。`--label` の既定は `DEFAULT_LABEL`（`default`）。同じ label のトークンが既にあれば上書き確認（`y/N`。`-y` で省略）を出し、承諾されたら置き換える（1 label = 1 token）。平文は実行時に一度だけ表示。標準入力が使えない場合（`docker exec` の `-it` 付け忘れ）は誤って上書きしないよう中止する（終了コード 1） |

### testing/ — 拡張リポジトリ向けのテストヘルパー (`src/lilla_core/testing/`)
拡張を別リポジトリで開発するときに、どのリポジトリも書くことになる「自分の `Extension` を
登録し、設定を合成し、テストが終わったらプロセスの状態を元へ戻す」セットアップを肩代わりする
opt-in のヘルパー。**`__init__.py` は pytest を import しない**（pytest は
`[project.optional-dependencies.dev]` にしかないため、本番依存に混ぜない）。pytest に触るのは
`pytest_plugin.py` だけで、`pytest11` entry point による自動登録もしない（利用側の既存
conftest と黙って干渉しうるため）。利用側は自分のルート `conftest.py` に
`pytest_plugins = ["lilla_core.testing.pytest_plugin"]` と書いて読み込む。

| ファイル | 役割 |
|----------|------|
| `__init__.py` | pytest 非依存のヘルパー。`use_extensions(*extensions, config_root=None)` は登録内容・設定インスタンス（`core/config.py` の `_config_instance`。`get_config()` は未設定でも既定を返すためモジュール変数を直接退避する）・OS 変数名のレジストリ・`CONFIG_ROOT` を退避してから `set_extensions()` → （`config_root` の `extension.yaml` の `config:` を読んで）`compose_config()` → `set_config()` → （同じく `tool_sets` を読んで）`set_extension_tool_sets()` を行い、合成した `AppConfig` を yield して、抜けるとき（例外時も）すべて元へ戻すコンテキストマネージャ。`write_minimal_lilla_yaml(directory, ...)` はコアが必須にしている項目（`discord.my_user_id` / `llm.default` と対応する `llm.providers.<名前>` / `tools.sets.main: []` / `ui.timezone: Asia/Tokyo`）だけの `lilla.yaml` を書き出し、`extra` があれば同じネストで深いマージをする（コア確定の節用。`extensions` / `extension_modules` を渡すと `ValueError`）。`write_extension_yaml(config_root, name, config=None, *, module=None, enabled=None, tool_sets=None)` は `config_root/extensions/<name>/extension.yaml` を書き出す（何も渡さなければ空ファイル） |
| `pytest_plugin.py` | 上記を包む function scope の fixture 2 つ。`lilla_config_root` は `tmp_path` に最小構成の `lilla.yaml` を書いて `CONFIG_ROOT` を向け、`DISCORD_TOKEN` が無ければダミー値を入れてそのディレクトリを返す。`lilla_extensions` は `register(*extensions) -> AppConfig` を返し、内部で `use_extensions()` に入って teardown でまとめて抜ける（複数回呼んだら後入れ先出しで戻す） |

## tests/ — テスト
`tests/` 配下に各モジュールの単体テストを配置（pytest で実行）。`tests/repository/test_mongo_client.py`
のようにサブディレクトリを切ることもある。`tests/conftest.py` が `sys.path` に `src/` とリポジトリ
ルートを追加し、`AppConfig.env` の必須フィールド用にダミーの環境変数（`DISCORD_TOKEN`）と、
YAML 由来の必須セクション（`discord.my_user_id`）を持つ `tests/fixtures/config_root/lilla.yaml` を
指す `CONFIG_ROOT` を設定する。

公式拡張パックのテストは `tests/extensions/<拡張のパッケージ名>/` に置く。`tests/` に `__init__.py` を置いて
いないため、テストモジュールのファイル名はディレクトリをまたいで一意にする
（`test_google_oauth_extension.py` のように拡張のパッケージ名を含める）。拡張単体のテストは他拡張の節を
含む共通の設定に依存させず、`lilla_core.testing.write_minimal_lilla_yaml()` と `write_extension_yaml()` で自分の `extension.yaml` だけを
書いた `tmp_path` を `use_extensions(config_root=...)` に渡す。

## 処理フロー概要
```
起動スクリプト（読み込む拡張は ${CONFIG_ROOT}/extensions/<拡張名>/extension.yaml。無くても起動可能）
  → lilla_core/bot.py 起動
  ├→ load_extensions()（extensions/ の各 extension.yaml を読み、enabled なものの module を import して
  │    module.extension を集め、requires と名前の昇順に並べ替え、衝突を検証 → config_model() / env_fields() の
  │    申告と各 config: を compose_config() で AppConfig へ合成し set_config()。拡張が無くても合成は走る）
  ├→ 設定読み込み（get_config()）+ ログ設定（setup_logging）
  ├→ コマンド読み込み (commands.load_all_commands で commands/ と command_packages() を動的ロード)
  ├→ ツール読み込み (llm_tool_loader + task_tool_loader。探索ルートは tool_paths.resolve_tool_roots())
  ├→ main() 実行
  │    ├→ 各拡張の setup() をロード順に await
  │    ├→ 観測用ダッシュボードを起動（handlers/dashboard_server.start_dashboard_server。
  │    │    組み込み 7 画面 + 拡張の dashboard_page() / dashboard_routes() /
  │    │    dashboard_public_routes() / dashboard_static_dir() を載せる）
  │    ├→ 共有 HTTP サーバーを起動（handlers/http_server.start_http_server。
  │    │    コアの 4 ルート + 拡張の http_routes() を載せる）
  │    └→ Discord へ接続（bot.start。抜けるとき stop_http_server()）
  ├→ 接続完了時 (on_ready):
  │    ├→ コア確定リポジトリ + 拡張の startup_repos() を init_collection() で初期化
  │    └→ 定期スケジューラ開始 (await task_handler.start_scheduler。拡張のタスクには extension_overrides の tasks を重ねる)
  └→ メッセージ受信時 (on_message → handlers/message_handler.py):
       ├→ メッセージフック (dispatch_on_message()。各拡張の on_message をロード順に連鎖。
       │    拡張が 0 個なら常に False)
       ├→ コマンド (!) → command_handler がコマンド名で commands/ のハンドラへ委譲
       ├→ オーナー以外からのメッセージ → 既知コマンド、または FrontMatter に実在する
       │    correlation_id を持つ外部エージェントの結果（→ `!toolresult` へ変換。添付だけの
       │    メッセージは直前の FrontMatter だけのメッセージと組み合わせる）のみ
       │    承認チャンネル（`discord.approval_channel_id`）の承認フローへ。承認後に command_handler が結果を配送する
       └→ 通常会話 → memory_manager で履歴+メモ+セッションメモリ統合 → conversation_service
            （tool_call ループ。拡張経由で会話開始フック・ツール context を注入）
            → LLM 呼び出し → 返信保存・送信
```

## 拡張（`core/extension.py`）まとめ
コアの外から機能を差し込むには `Extension` を継承し、必要なメソッドだけをオーバーライド
して、モジュールから `extension` 属性として 1 つだけ export する。`${CONFIG_ROOT}/extensions/<拡張名>/extension.yaml`
（`config` / `module` / `enabled` / `tool_sets`）を置いた拡張のモジュールを読み、`requires` と名前の昇順に並べ替えてロードする。いずれのメソッドも
「何も貢献しない」デフォルトを持ち、拡張が 0 個でもコア単体で動く。

| メソッド | コア側の参照 | 用途 |
|----------|----------|------|
| `startup_repos` | `get_startup_repos` | `on_ready` で `init_collection()` を呼ぶ追加リポジトリファクトリ |
| `on_message` | `dispatch_on_message` | `on_message` の冒頭でロード順に呼ばれる。`True` で以降を止める |
| `setup` | `run_setup_hooks` | `main()` で `bot.start()` の前に順に await される非同期関数（HTTP サーバー等の起動など）。引数は `SetupContext`（frozen dataclass。`tools` / `llm_tools` / `bot` / `config`）1 つで、`run_setup_hooks` が 1 度だけ組み立てて全拡張へ同じインスタンスを渡す。フィールドの追加は非破壊、削除・改名は破壊的変更として扱う |
| `result_deliveries` | `get_result_delivery` | `!toolresult` が結果を届ける先を `client_type` ごとに差し替える。配送関数（`DeliveryFn`）は `(本文, SavedConversation)` を受け取り、コアは会話履歴へ保存してから呼ぶ（配送関数が例外を投げても履歴は残す）。`(text, saved)` で呼べない形（`inspect.signature().bind()` が `TypeError`）はロード時に fail-fast する（シグネチャを取れないものは検査しない） |
| `client_prompt_providers` | `get_client_prompt_providers` | `client_type` ごとにシステムプロンプトへ追記する文字列を返すプロバイダの **リスト**（`{client_type: [provider, ...]}`）。加算式で、複数の拡張が同じ `client_type` に足せる。コアがロード順に連結し、`memory_manager._resolve_client_prompt()` が空でない戻り値を空行区切りで追記する（呼ぶたびに評価される。プロバイダは同期関数でも非同期関数でもよく、非同期なら await する） |
| `default_prompt` | `get_default_prompts` / `memory_manager._resolve_extension_prompts` | この拡張のデフォルトのプロンプトを言語ごとに返す（`{"ja": ..., "en": ...}`。特定の言語は必須にしない。既定は `None`。1 拡張 1 つ）。形（空でない `dict`・キーと値が文字列）はロード時に検証して fail-fast する。`client_type` が `"task"` 以外の会話で、`ui.locale` → `ja` → `en` → 定義の先頭の順に最初に見つかった言語を選び、MongoDB の `extension_overrides` に `prompt`（`{"mode": "append" | "replace", "text"}`）の上書きがあれば `append` はその後ろへ足し（別々に展開してからつなぐ）、`replace` は置き換えて、ロード順に空行区切りでクライアント固有・会話プロンプトの後ろ、登録チャンネルの一節の前へ注入する（利用者向けの説明は `docs/ja/extension-prompt.md`） |
| `conversation_start_hooks` | `get_conversation_start_hooks` | `run_conversation` の冒頭で `client_type` ごとに呼ばれる非同期関数の **リスト**。加算式。各フックは `ConversationContext`（frozen dataclass。`client_type` / `client_state` / `discord_channel_id` / `llm_name`）1 つを受け取り、ロード順に await される。1 件の失敗は DEBUG ログのみで、後続のフックも会話本体も止めない |
| `tool_context_providers` | `get_tool_context_providers`（全件）/ `build_tool_context` | ツール実行 context へ注入する値を context キー名ごとに供給する。LLM ツールと task ツールの両方に届く。コアが注入するキー（`client_type` / `llm_tools` / `client_state` / `discord_client` / `now` / `params` / `call_tool` など）は予約済みで、同名を提供するとロード時に落ちる |
| `tool_roots` | `get_tool_roots` | `paths.tool_root` に足すツール探索ディレクトリ（ここに含めた時点でロード対象になり、別途の許可設定は要らない） |
| `tool_config_roots` | `get_tool_config_roots` / `tool_paths.resolve_tool_configs` | 拡張が同梱する既定のツール YAML（`llm_*.yaml` / `task_*.yaml`）のディレクトリ。利用者は `config_root/extensions/<拡張名>/tools/` に同じ stem の YAML を置いてトップレベルのキー単位で差分を重ねる（`config_root/tools` に同じ stem を置くと fail-fast）。拡張どうしの同じ stem は fail-fast。`enabled: false` の YAML はロードしない（同梱ツールを止めるには上書きファイルに `enabled: false` と書く）。上書きファイルの `schedule` / `enabled` はダッシュボードの `extension_overrides` の `tasks` より優先する。`type: self` の `.py` が同梱ディレクトリに置かれうるため、`resolve_tool_dirs()` にも含める |
| `locale_dirs` | `get_locale_dirs(extensions=None)` / `ui.messages.validate_catalogs` | 拡張が同梱する UI 文言カタログ（`{locale}.yaml`）のディレクトリ。トップレベルのキーはその拡張の `name` ただ 1 つでなければならず、違反・コアのトップレベルキーとの衝突は登録時に `ValueError` で fail-fast する。1 つの拡張が複数返したらロード順に浅くマージする。存在しないディレクトリは WARNING で読み飛ばす（ロケールごとに 1 回） |
| `command_packages` | `get_command_packages` | `load_all_commands()` が追加で走査するパッケージ |
| `display_name` | `extension_display_name` | ダッシュボードの設定画面に出す表示名（既定 `None`＝`name`）。空でない文字列以外はロード時に落ちる |
| `config_template_dir` | （コアは呼ばない。利用者がコピーする） | `extension.yaml` のひな形を置いたディレクトリ（既定 `None`）。公式拡張パックの拡張はパッケージの `config_template/` を返す |
| `dashboard_page` | `get_dashboard_pages` | 観測用ダッシュボードへ足すタブ 1 つ（`DashboardPage(label, group)`。`group` は `main` / `admin`）。経路は申告せず `Extension.name` から導出する（`#/{name}` / `#/admin/{name}` / `/api/{name}` / `/oauth/{name}` / `/static/ext/{name}/`）。コアが返すのは導出済みの `DashboardPageEntry` |
| `dashboard_static_dir` | `get_dashboard_static_mounts` | ホストが `/static/ext/{name}/` に載せる静的ファイルのディレクトリ。タブを出すなら直下に `page.js` を置く（返さないとロード時に落ちる） |
| `dashboard_routes` | `get_dashboard_routes` | ホストがセッション認証の内側へ足す HTTP ルート（`DashboardRoute(method, path, handler)`）。パスは `/api/{name}` 配下のみ |
| `dashboard_public_routes` | `get_dashboard_public_routes` | ホストが認証の外側へ載せる公開ルート（OAuth の戻り先など）。パスは `/oauth/{name}` 配下のみで、`state` の検証は拡張側の責任 |
| `http_routes` | `get_http_routes` | 共有 HTTP サーバー（`handlers/http_server.py`）へ足すルート（`HttpRoute(method, path, handler, auth)`）。パスの接頭辞に制約は無い。`auth` は `bearer`（既定）/ `public` / `deferred`（ハンドラ側で別方式の認証。WebSocket など）。ハンドラにはコアのレジストリを渡さない。公開にするかは申告する拡張が決める |
| `settings_model` | `get_settings_models`（全件。「拡張名 → モデル」） | ダッシュボードで編集する設定（設定の本体）のモデル 1 つ（持たないなら `None`）。値は MongoDB の `extension_settings` に保存し、`services/extension_settings.py` の `load_settings(name, model)` で処理ごとに読む。全フィールドに既定値（＝未保存時の初期値）が必要で、既定値が検証を通らない・`config_model()` と同名のフィールドを持つ（担当の二重宣言）とロード時に落とす（`_collect_settings_models`）。項目を `lilla.yaml` の `extensions.<節名>` に書くと `ExtensionsConfig._reject_dashboard_managed_keys` が移行先を示して落とす |
| `file_storages` | `get_file_storage` / `list_file_storages` | テキストファイルの保存先（`core/file_storage.py` の `FileStorage`）を「名前 → 実装」で申告する。名前は拡張名と同じ形で、拡張どうしの重複・`FileStorage` 以外の値はロード時に落とす。利用側は実装を import せず名前で引く |
| `notes_directories` | `get_notes_directories`（全件。「名前 → 用途」） | ノート置き場 `notes` で書き込むトップレベルディレクトリと用途（`{"ja": ..., "en": ...}`。両方必須）。notes の書き込みの許可リストは notes 自身の `user/` と全拡張の宣言を合わせたもの（`extensions/notes/paths.py` の `writable_top_level_dirs()`）で、パスの検証・notes のデフォルトのプロンプト・エラー文がこれを使う。名前はノートのパスの 1 要素の形（`_is_valid_notes_directory_name`）でなければならず、notes の `user` を含む拡張どうしの重複とあわせてロード時に落とす（`_collect_notes_directories`）。`default_prompt()` の収集中は同じ登録の宣言が見える。用途には具体的なファイルのパスやパスの形を書かない |
| `notes_watched_paths` | `extensions/notes/service.py` の `watched_paths()`（コミットのたびに全拡張を await） | ノート置き場 `notes` で、変わったら差分を知らせてほしいファイルのパス（非同期。既定は空）。notes のどの書き込みの経路（`service` の書き込み・削除・復元と `git_http` の push）も `notify_changes()` を通り、申告されたファイルの中身が変わっていれば `alert_watched_changes()` が `notify_info`（INFO。お知らせチャンネル）で差分の `.patch` を添えて知らせる。例外・不正なパスは WARNING で飛ばし、書き込みの結果は変えない |
| `config_model` | `get_config_models`（全件。「導いた節名 → モデル」） | `cfg.extensions` の下に足す設定のモデル 1 つ（足さないなら `None`。値は `extension.yaml` の `config:`）。節名は `name` のハイフンをアンダースコアにしたもの（`cfg.extensions.<節名>` で読む。コア確定の節と同名でもよい）。`BaseModel` サブクラス以外・数字始まりの `name` での申告はロード時に落とす |
| `env_fields` | `get_env_fields`（全件） | `EnvConfig` に足すフィールド名 → OS 環境変数名 |
| `required_env_fields` | `set_extensions` の検証 | 自分では提供しないが読む `EnvConfig` のフィールド名（コア確定のフィールドは常に利用可） |
| `required_tool_context_keys` | `set_extensions` の検証 | 自分では提供しないが、自分のツールが読むツール実行 context のキー名（`client_type` / `call_tool` などコアの共通キーは常に利用可） |
| `requires`（クラス属性） | `set_extensions` の検証 | 依存する拡張の `name` のタプル。`load_extensions()` が依存先を先にロードするよう並べ替える。未ロード・循環は fail-fast（`set_extensions()` を直接呼んだときは渡した順で、依存先が後ろなら fail-fast） |
| `api_version`（クラス属性） | `set_extensions` の検証 | 拡張が書かれた契約バージョン（既定は `EXTENSION_API_VERSION`。現在 2）。`SUPPORTED_EXTENSION_API_VERSIONS` に無い値、または整数以外は fail-fast。廃止したメソッド（`config_models` / `required_config_sections`）を定義している拡張も、版の宣言によらず fail-fast（`_REMOVED_EXTENSION_METHODS`） |

### 衝突は fail-fast
拡張どうしで以下が重複したら、静かな後勝ちにせずロード時に例外を投げる。

- `Extension.name`（未設定・空文字も落とす。加えて `^[a-z0-9][a-z0-9-]*$` に合わない形と、
  `RESERVED_EXTENSION_NAMES`（`api` / `oauth` / `static` / `admin` / `dashboard` / `auth` /
  `login` / `logout` / `setup` / `home` / `conversations` / `memos` / `skills` / `usage` / `logs` / `extensions` / `settings`）の予約名も落とす。
  `name` はダッシュボードの URL・ハッシュ・静的ディレクトリ名へそのまま埋まるため）
- `env_fields()` のフィールド名（コア確定の名前との重複も落とす）。`config_model()` の節名は
  一意な `name` から導き、`name` はアンダースコアを含まないため衝突しない（`extensions:` の
  下に置かれるので、コア確定の節と同名でも構わない）
- ツール実行 context プロバイダのキー（コアが注入する共通キーとの重複も落とす）
- `file_storages()` の名前
- `notes_directories()` の名前（notes 自身の `user` との重複も落とす。`_collect_notes_directories` が検出）
- `result_deliveries` の `client_type`（`client_prompt_providers` / `conversation_start_hooks` は
  加算式で、同じ `client_type` に複数の拡張が足せる。値がリストでない場合だけ落とす）
- `command_packages` 経由で登録されるコマンド名（`register_command` が検出）
- 複数のツールルートに同じ名前のツールファイルがあるとき（`find_tool_file` が検出）
- 複数の拡張が同じ stem のツール YAML を同梱しているとき、または `config_root/tools` に同梱分と
  同じ stem の YAML があるとき（`resolve_tool_configs` が検出。上書きは
  `config_root/extensions/<拡張名>/tools/` に差分で置く）
- 拡張の UI 文言カタログのトップレベルキーがその拡張の `name` と異なるとき、または拡張名が
  コアのカタログのトップレベルキー（`selftest` など）と同じとき（`set_extensions()` が
  `ui/messages.py` の `validate_catalogs()` で登録前に検出。拡張どうしの衝突は `name` の
  重複検査で防がれる）
- 共有 HTTP サーバーのルート申告が、コアのルート（`CORE_HTTP_ROUTES`）・他の拡張・自分の別の申告と
  同じメソッド・パスを取り合うとき（パスはテンプレート文字列の完全一致、HEAD は GET と、`*` は
  全メソッドと重なるとみなす。`_collect_http_routes` が検出）
- ダッシュボードのルート申告が自分の接頭辞（`/api/{name}` / `/oauth/{name}`）の外を指すとき、
  または `dashboard_page()` を返すのに `dashboard_static_dir()` を返していないとき
  （`page.js` が 404 になるため）

コア内蔵のデフォルトとの重複は衝突にしない。`client_type="discord"` のシステム
プロンプトは拡張が 1 つでも出していればそれら（連結）を使い、誰も出していなければ
コアの `load_discord_client_prompt()` を使う。逆に `"discord"` の `result_deliveries` はコアが
配送を持つ予約キーで、拡張が登録するとロード時に落ちる。

### `on_message` の実行時例外
ある拡張の `on_message` が例外を投げたときは、その 1 通の処理をそこで打ち切る。
後続の拡張も通常の会話フローも動かさず、ERROR ログと `core/error_notify.py` の
エラー通知チャンネルへ出したうえで「処理済み」として扱う（プロセスは落とさない）。

### 起動順の規約
設定は `config_model()` / `env_fields()` の申告から合成するため、ロード順は設定に影響しない。
順序が効くのは `on_message` の連鎖・`setup()` の await 順・`tool_roots()` の探索順といった
「ロード順に処理するもの」だけ。ロード順は `load_extensions()` が `requires` から決める
（依存先が先、前後が決まらないものは名前の昇順）。読み込むモジュールは同一
プロセスで動く **信頼コード** であり、サンドボックスではない。
