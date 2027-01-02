# ツール契約

ツールは `${CONFIG_ROOT}/tools/` の YAML 設定ファイルをもとに、`${TOOL_ROOT}/**/*.py`
から動的にロードされます。各 YAML のファイル名（stem）がツール名になり、`type`
フィールドから対応する `.py` ファイルを探します（詳細は
`loaders/llm_tool_loader.py` / `loaders/task_tool_loader.py` の実装を参照）。

## ツールの探索ルート

`type` をファイル名で書いたときの探索順は次のとおりです。

1. `paths.tool_root`（ホスト）
2. 各拡張の `tool_roots()`（拡張のロード順）
3. `lilla_core/builtin_tools`（[組み込みツール](#組み込みツール)。常に最後）

同名の `.py` が複数のルートにあるときは、どちらが使われるかが暗黙になるため起動時に
失敗します。ただし組み込みツールは常に負ける側で、ホストまたは拡張に同名ファイルが
あればそちらが使われ、起動は止まりません（同名で差し替えられます）。1 つのルートの
中に同名ファイルが複数ある場合は先頭マッチを使います。

探索ルートに入っていることと、ツールが有効になることは別です。YAML の無いツールは
どのルートにあってもロードされません。

## 拡張が同梱するツール YAML

拡張は `tool_config_roots()` で既定の YAML を同梱できます。同梱した YAML は
`${CONFIG_ROOT}/tools` に置かなくても読み込まれます。2 つの拡張が同じ stem を同梱していると
起動時に失敗します。

たとえば公式拡張パックの [`web`](web.md) は、ウェブ検索・ページ取得と、それを使う Web 専門家
（`llm_web_search` / `llm_web_fetch` / `llm_web_expert`）の YAML を同梱しています。

### 同梱ツールの上書き（上級者向け）

同梱した YAML の値を変えたいときは、`${CONFIG_ROOT}/extensions/<拡張名>/tools/` に同じ stem の
YAML を置きます。ファイルには **変えたいキーだけ** を書き、同梱分へトップレベルのキー単位で重ねます。
`extensions/<拡張名>/` はその拡張を読み込むディレクトリそのもので、`extension.yaml` も必要です
（[拡張の読み込み](extensions.md#拡張の読み込み)）。`extension.yaml` で `enabled: false` にした
拡張の `tools/` は見ません。

```yaml
# ${CONFIG_ROOT}/extensions/notes/tools/llm_notes_write.yaml（type は書かなくてよい）
enabled: false
```

- トップレベルのキーごとに置き換えます。値が辞書やリストでも中までは合わせず、丸ごと置き換えます
  （リストに 1 つ足したいときも、リスト全体を書きます）。
- `type` は省略できます（書けば同梱分の `type` を置き換えます）。
- 同梱ツールを止めるには `enabled: false` を書きます。`enabled: false` は同梱かどうかに関わらず、
  どのツール YAML でも無効化に使えます。
- 次の場合は起動時に失敗します。
  - `${CONFIG_ROOT}/tools` に、拡張が同梱したツールと同じ stem の YAML がある（上書きは
    `extensions/<拡張名>/tools/` に置きます）
  - `extensions/<拡張名>/tools/` に、その拡張が同梱していない stem の YAML がある
  - `extensions/` の下に、`extension.yaml` の無いディレクトリがある
  - YAML の構文が壊れている・トップレベルが辞書でない
- 書いたキーをそのツールが受け付けるか（綴りや値の妥当性）は検査しません。ツールが受け付けない
  キーや値を書いたときの動作は保証しません。上書きは同梱ツールの中身を理解したうえで使う
  上級者向けの手段です。
- 同梱タスクの `schedule` / `enabled` を上書きファイルに書くと、ダッシュボードの
  [拡張のタスクの上書き](extension-task-override.md) より優先します。

## LLM ツール

`${CONFIG_ROOT}/tools/llm_*.yaml`、実装は `${TOOL_ROOT}/**/<type>.py` です。

- `.py` ファイルはモジュールレベルの `SCHEMA`（OpenAI の tools 形式の function
  schema dict）を定義するか、YAML の設定から動的にスキーマを組み立てたい場合は
  `build_schema(config: dict) -> dict` 関数を定義します（`SCHEMA` より先に確認
  されます）。
- `async def execute(tool_input: dict, context: dict) -> dict` も定義する必要があり、
  標準の結果 dict（`success` / `tool_name` / `data` / `error` など。ヘルパーは
  `tool_support/tool_result.py` を参照）を返します。
- LLM が tool メッセージとして受け取るのは、成功時は `data`（無ければ `memory_entry`）です。
  失敗時（`success: False`）は `error` も含め、`memory_entry` と `error` が異なれば
  `"{memory_entry}: {error}"`、同じか `memory_entry` が無ければ `error` だけになります
  （`data` があれば次の行に続けます）。LLM が自分で入力を直せるよう、どこが不正でどう直せば
  よいかは `error` に書いてください。失敗結果はツール名と `error` が WARNING ログにも出ます。
  文字数の上限を設定していれば、超えた分は省かれます
  （[ツール結果の文字数の上限](#ツール結果の文字数の上限)）。
- YAML の `type` が `self` の場合、ローダーは `TOOL_ROOT` 配下の検索を行わず、
  YAML と同じディレクトリ・同名の `.py` をそのままロードします。
- YAML の `type` にドットが含まれる場合（`type: lilla_google_calendar.tools.calendar_get`）は
  **import パス** として扱い、ツールルートを探索する代わりに `importlib` でそのモジュールを
  読み込みます。インストール済みパッケージ（PyPI で配布する拡張など）がツールを同梱する
  ための経路です。通常の import なので、そのドット区切り名で `sys.modules` に登録され
  （stem で解決したファイルは独立したモジュールとして実行され、登録されません）、
  モジュール内の相対 import が使え、ディレクトリの検査も行いません。import に失敗した
  場合はファイルが見つからないときと同じく警告を出し、そのツールだけ読み飛ばします。
- YAML では `description`（スキーマの description を上書き）、
  `supported_client_type`（既定 `"all"`）、`cache` ブロック、`result_max_chars`
  （[ツール結果の文字数の上限](#ツール結果の文字数の上限)）、`execution_timeout_seconds`
  （[ツールの実行時間の上限](#ツールの実行時間の上限)）、その他ツール固有の
  キーを設定できます。ツール固有のキーは、下記の実行時コンテキストキーと衝突
  してはいけません（起動時に検証され、衝突時は fail-fast します）。

### ツール結果の文字数の上限

ツールが予想より大きな結果を返すと、コンテキストの長さを超えて LLM の呼び出しが失敗したり、
トークン使用量が大きく増えたりします。LLM に見せる結果の文字数には上限を付けられます。

```yaml
# lilla.yaml: 全体の既定値（未設定なら上限なし）
tools:
  default_result_max_chars: 50000
```

```yaml
# ツール YAML: このツールだけの上限（全体の既定値より優先）
type: llm_weather
result_max_chars: 100000
```

- どちらも 1 以上の整数です。それ以外の値を書くと起動時に失敗します
- 上限を超えた結果は先頭から上限までを残し、末尾に、元の文字数と省いた文字数を示す英語の注記を
  付けます（注記は上限に数えません）。ツール名・元の文字数・上限は WARNING ログに出ます
- 会話と `llm_expert` の tool メッセージ、[ツールの事前実行](extensions.md#ツールの事前実行pre_tool_calls)の
  結果が対象です。ツールの戻り値そのもの・ツールキャッシュ・`call_tool` で受け取る結果は
  切り詰めません
- 失敗結果のエラー文は、上限より長くても省きません。続く `data` だけを省きます
- JSON の結果は途中で切れるため、正しい JSON ではなくなります。`next_offset` のように結果の
  終わりのほうにある項目も省かれます。自分で続きを読む仕組みを持つツール（`llm_file_read` など）には、
  そのツール自身の上限より大きい値を指定してください
- 上限を小さくしすぎると、必要な情報まで落ちます。大きな結果を返すツールには、ツールごとに
  大きめの上限を指定してください
- 数えるのは文字数で、トークン数とは一致しません

### ツールの実行時間の上限

ツールが外部サービスの応答待ちなどで止まると、会話やスケジュールタスクも待ち続けます。
LLM ツールの `execute()` の実行時間には上限を付けられます。

```yaml
# lilla.yaml: 全体の既定値（秒。未設定なら上限なし）
tools:
  default_execution_timeout_seconds: 120
```

```yaml
# ツール YAML: このツールだけの上限（全体の既定値より優先）
type: llm_expert
execution_timeout_seconds: 600
```

- どちらも 1 以上の整数です。空なら未設定として扱い、それ以外の値を書くと起動時に失敗します
- 上限を超えたツールは打ち切り、例外は出さずに `success: False` の結果を LLM に返します。
  `error` には上限を超えたことと、処理が途中まで実行された可能性があることが入ります。
  ツール名と上限の秒数は WARNING ログに出ます
- **打ち切れるのは非同期の待ちだけです。** 同期処理（`time.sleep` や同期の HTTP クライアントなど）で
  イベントループを止めているツールは打ち切れません。`asyncio.to_thread` などで別スレッドに
  回した処理は、打ち切ったあとも裏で動き続けることがあります
- 書き込み系のツールは、打ち切った時点で処理の一部が終わっていることがあります
- 入れ子の呼び出し（`call_tool` や `llm_expert` の中のツール）には、呼ばれたツールそれぞれの
  上限が効きます。親ツールの上限は子の実行時間も含むので、`llm_expert` のように中で LLM と
  ツールを回すツールには、既定値より長い上限をツール YAML で指定してください
- 上限がかかるのは `execute()` の実行だけで、コマンドの承認を待つ時間にはかかりません

## ツールセット（`tools.sets`）

ツールは YAML を置いてロードしただけでは、通常会話の LLM には見えません。通常会話で
LLM に見せるツールは、`lilla.yaml` の `tools.sets` に書く名前付きツールセットのうち
`main` で決まります。

```yaml
tools:
  sets:
    main:            # 通常会話で LLM に見せるツール
      - llm_weather
      - $health
    health:          # main 以外のセット名は自由
      - llm_health_get
```

- セットの要素はツール YAML の stem か、別セットへの `$` + セット名の参照です。
  `main` が `$health` のように他のセットを含んでもかまいません
- 拡張が `extension.yaml` の `tool_sets` で定義したセットも、`$` + セット名で参照できます
  （`$google-calendar` など。[拡張のツールセット](extensions.md#拡張のツールセットtool_sets)）。
  拡張のセットが `main` へ自動で足されることはありません。拡張のセットと同じ名前を
  `tools.sets` に書くと起動時に失敗します
- セット名に使えるのは半角英数字と `-` `_` だけで、大文字小文字は区別します。予約名は
  `main` だけです。空文字や `$` などを含む名前は起動時に失敗します
- `main` は必須です。`tools:` 節・`tools.sets`・`sets.main` のどれかが無いと起動時に
  失敗します（黙ってツール無しにはしません）。ツール無しで動かすなら `main: []` と
  書きます
- 展開は出現順で、重複は最初の出現を残して除きます。LLM に渡す並びはこの順ではなく
  ツールのロード順です
- 参照が循環している（同じ展開の途中で同じセットに戻る）と起動時に失敗します。
  複数のセットが同じセットを参照する共有は循環ではありません
- どこからも参照されていないセットも起動時に展開して検証します。未知のセット名や
  ロード済みでないツール名があれば起動時に失敗します
- `supported_client_type` による絞り込みは展開のあとで行います。セットに種別の違う
  ツールが混ざっていても起動は失敗せず、実行時にそのクライアント種別で使えるものだけが
  渡ります
- LLM が返したツール呼び出しは、その会話で LLM に渡したツール（セットの展開と
  `supported_client_type` の絞り込みを経たもの）に含まれるものだけを実行します。
  ロード済みでも渡していないツールの名前を LLM が返した場合（名前の取り違えや
  プロンプトインジェクションで指定させられた場合など）は実行せず、
  「ツール '{名前}' はこの会話で使えません」というエラーを結果として LLM に返し、
  WARNING ログを出します。`llm_expert` の `available_tools` でも同じです。
  ツールの中から `call_tool` で別のツールを呼ぶ入れ子の呼び出しはこの制限を受けません

スケジュール LLM（[`available_tools`](scheduled-llm.md#ツールの許可リストavailable_tools)）や
[`llm_expert`](#llm_expert専門家エージェント) の `available_tools` からは、`$main` や
`$health` のように `$` + セット名でセットを参照できます。

以前の `tools.main_available_tools` は廃止しました。残っていると起動時に失敗するので、
中身を `tools.sets.main` へ移してください。

## task ツール

`${CONFIG_ROOT}/tools/task_*.yaml`、実装は `${TOOL_ROOT}/**/<type>.py` です。

- `.py` ファイルはクラスを定義し、`cls(config, name)` の形でインスタンス化されます
  （`config` は `_yaml_path` を加えた YAML の dict、`name` は YAML の stem）。
- インスタンスは `description` / `category` / `schedule`（cron 式の文字列）属性と、
  `async def execute(context: dict) -> None` を持つことが期待されます。
- `schedule` は省略可能です。未設定のツールはスケジューラには登録されませんが、
  `!runtask` による手動実行は可能です。
- `type` が `self` の場合は LLM ツールと同じく、ツールルートを探索せず YAML と同じ
  ディレクトリ・同名の `.py`（`${CONFIG_ROOT}/tools/task_foo.yaml` なら
  `${CONFIG_ROOT}/tools/task_foo.py`）からクラスを読みます。`.py` が無ければ警告を出して
  そのツールだけ読み飛ばします。
- `type` はこちらでも import パスを受け付けます（`type: some_package.tasks.daily_summary`）。
  クラスはファイルから読む場合と同じ規則で、import したモジュールから探します。
  トリガー種別は `type` ではなく YAML のファイル名から判定するため、import パス指定の
  task ツールも `task` ツールのままで、`!runtask` から実行できます。
- 取得したデータを MongoDB へ保存するときは、`lilla_core.tool_support.mongodata` の
  `save_document(collection, payload, key=None)` を使えます。`!mongodata` と同じ書き込み
  （`key` があれば `{key: 値}` を条件に `$set` で upsert、無ければ insert。`_id` は除く）で、
  書き込めるのは `commands.mongodata.allowed_collections` に並べたコレクションだけです。
  許可されていないコレクション・`key` のフィールドが無いときは `MongoDataError` の派生
  （`CollectionNotAllowedError` / `KeyFieldMissingError`）を投げます。

  ```python
  from lilla_core.tool_support.mongodata import save_document

  await save_document("asken_daily", {"date": "2026-11-02", ...}, key="date")
  ```

## `execute` に渡される `context`

内容は呼び出し元によって異なります。LLM ツールでは常に `client_type` と、入れ子呼び出し
用のヘルパー `call_tool(tool_name, tool_input)` に加え、そのツールの YAML 固有のキーと、
拡張の `tool_context_providers()` が返すキー、そして呼び出し元クライアントが
`run_conversation()` に渡した場合は `client_state` が入ります。task ツールにも同じく
拡張が提供するキーが入り、加えてスケジュール実行時は `discord_client` / `now` /
`llm_tools` が、`!runtask` による手動実行時はさらに `params` が渡されます。
どちらのコア確定キーも予約済みで、`tool_context_providers()` が同じ名前を返す拡張は
静かに上書きされる代わりにロード時に失敗します。

## 組み込みツール

`lilla_core` は組み込みツール（`lilla_core/builtin_tools`）を同梱しています。拡張の
ツールと同じように探索ルートの一員なので、`type` にはファイル名を書きます。いずれも
既定では有効化されておらず、`${CONFIG_ROOT}/tools/` に YAML を置いた場合だけ opt-in で
有効になります。

| `type` | 種別 | 内容 |
|--------|------|------|
| `llm_current_datetime` | LLM | 現在日時を返すだけのサンプル |
| `llm_conversation_get` | LLM | [会話履歴の部屋名検索](history-search.md) |
| `task_channel_summary` | task | [部屋のノート（深夜要約）](channel-notes.md) |
| `task_scheduled_llm` | task | [スケジュール実行で LLM に委譲する通知](scheduled-llm.md) |
| `llm_expert` | LLM | 専門家サブエージェントへの委譲（後述） |
| `llm_load_skill` | LLM | [LLM が自分でスキルを読み込む](skills.md#llm-が自分でスキルを読み込む) |

### `llm_expert`（専門家エージェント）

独自のシステムプロンプトとツールセットを持つサブエージェントへ処理を委譲するツールです。
実装はコアが持ち、プロンプト・使えるツール・LLM は YAML（`${CONFIG_ROOT}/tools/llm_*.yaml`）
に書きます。1 つの実装から YAML を増やして複数の専門家を作れます。`type` にはファイル名
`llm_expert` を書きます。

```yaml
type: llm_expert
description: 健康データの専門家。体調や運動についての質問を委譲する
prompt: dir:${config_root}/prompt/experts/health
llm_provider: grok            # 省略可
available_tools: [llm_health_get]   # `$main` などのツールセット参照も書ける
```

`prompt` から読んだ本文は Jinja2 のテンプレートとして展開します（`{{ current_hour }}` など。
[プロンプトのテンプレート](prompt-template.md)）。

`api: responses` と `grok_tools` を組み合わせると、Responses API の組み込みツールを使った
単発呼び出しになります（`api: responses` と `available_tools` の併用は未対応です）。
専門家の中で再認証が必要になった場合は、処理を中断してその要求をそのまま伝えます。
ツール呼び出しのループは通常会話と共通の部品で回るため、引数の JSON が壊れた呼び出しは
エラー内容を LLM へ返して続けます。往復回数が `llm.max_tool_call_iterations` に達したときは
エラーにせず、`llm.on_tool_call_limit` に従って専門家のプロバイダーがツールなしで書いた
ここまでのまとめ（`message` のとき、またはまとめを得られなかったときは `ui.locale` の言語の
中断の文言）を返します（[上限に達したときのまとめ](tool-call-limit.md)）。resolver 型のプロバイダーの再判定と
`final_reply_provider` による書き直しは、専門家の中では行いません。

サンプルを有効化する例（`${CONFIG_ROOT}/tools/llm_current_datetime.yaml`）:

```yaml
type: llm_current_datetime
```

import パス形式（`type: lilla_core.builtin_tools.llm_current_datetime`）も引き続き
使えます。既存の YAML はそのまま動きます。

## ツールを読み込むディレクトリの信頼

ツールを読み込むディレクトリ（`paths.tool_root`・各拡張の `tool_roots()`・
`lilla_core/builtin_tools`・`${CONFIG_ROOT}/tools`）へ書き込める者は、Bot のプロセス内で
コードを実行できます。
そのためツールパスの許可リストは別途持ちません。ローダーは、解決後のツールファイルが
これらのディレクトリの配下にあることだけを確認します（`..` を含む `type` や、外を指す
シンボリックリンクは読み込みません）。
