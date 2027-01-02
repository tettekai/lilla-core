# Changelog

このプロジェクトの主な変更点を記録します。
形式は [Keep a Changelog](https://keepachangelog.com/ja/1.1.0/) に、
バージョニングは [Semantic Versioning](https://semver.org/lang/ja/) に、
それぞれ準じています。

## [Unreleased]

### Added

- 公式拡張パックに、ウェブ検索・ページ取得の拡張 `web`（`lilla_core.extensions.web`）を足した（#419）。DeepSeek の Search & Fetch API を使う `llm_web_search` / `llm_web_fetch` と、それを使って調べる専門家 `llm_web_expert`（組み込みの `llm_expert` のラッパー。既定のプロンプトを ja / en で同梱）の 3 つのツールを、YAML ごと同梱する。`${CONFIG_ROOT}/extensions/web/extension.yaml` を置いたときだけ読み込み、API キーは環境変数（既定 `DEEPSEEK_API_KEY`）から読む。検索・取得の結果と専門家の回答は `<external_content>` で囲み、指示ではなくデータとして LLM へ渡す。通常会話には、非公開データと外部のページを分けるため `llm_web_expert` だけを `tools.sets.main` に並べる使い方を推奨する。説明は `docs/ja/web.md`
- LLM に返すツール結果の文字数に上限を付けられるようにした（#279）。全体の既定値は `lilla.yaml` の `tools.default_result_max_chars`、ツールごとの上限はツール YAML の `result_max_chars`（全体の既定値より優先）で、どちらも 1 以上の整数。未設定なら今までどおり上限なし。超えた結果は先頭から上限までを残し、元の文字数と省いた文字数を示す英語の注記を末尾に付けて、WARNING ログを出す。会話・`llm_expert`・ツールの事前実行（`pre_tool_calls`）の結果に効き、失敗結果のエラー文は省かない。ツールの戻り値・ツールキャッシュ・`call_tool` が受け取る結果は切り詰めない。説明は `docs/ja/tools.md`
- LLM ツールの実行時間に上限を付けられるようにした（#278）。全体の既定値は `lilla.yaml` の `tools.default_execution_timeout_seconds`、ツールごとの上限はツール YAML の `execution_timeout_seconds`（全体の既定値より優先）で、どちらも秒単位の 1 以上の整数。未設定なら今までどおり上限なし。超えたツールは打ち切られ、例外ではなく失敗結果（上限を超えたことと、途中まで実行された可能性があること）が LLM に返り、WARNING ログが出る。入れ子の呼び出し（`call_tool` / `llm_expert` の中）にもツールごとの上限が効く。打ち切れるのは非同期の待ちだけ。説明は `docs/ja/tools.md`

### Fixed

- ツールループの途中で LLM プロバイダーが変わったとき（resolver の切り替え・失敗後の選び直し・`final_reply_provider` の書き直し・上限到達時のまとめ）、思考を載せるフィールド名の違いで次の送信が HTTP 400（DeepSeek の `reasoning_content` の送り返しの要求など）になるのを直した（#445）。具体プロバイダーに任意の `reasoning_field`（既定 `reasoning_content`）を足し、送る直前に、前のプロバイダーが返した思考を送り先のフィールド名へコピーする。思考を `reasoning` で返すプロバイダー（さくらの AI Engine など）には `reasoning_field: reasoning` を書く。会話履歴には保存しない。説明は `docs/ja/llm-resolver.md`

## [0.11.0] - 2026-12-24

### Added

- 拡張の `extension.yaml` のトップレベルに `tool_sets` を書けるようにした（#421）。形式は `lilla.yaml` の `tools.sets` と同じ（セット名 → ツール YAML の stem か `$セット名` の並び）で、`tools.sets`（`main` を含む）から `$セット名` で参照できる。拡張のセットの中から他のセットを `$` で参照してもよい。`main` へは自動で足さない。セット名の規則は `tools.sets` と同じで、`main` の定義・`tools.sets` や他の拡張のセットとの名前の衝突は起動を止める。ロード済みでないツール名・未知のセットの参照・循環は `tools.sets` と同じく起動時に検出する。`enabled: false` の拡張のセットは存在しないものとして扱う。ツールを持つ公式拡張パックの拡張（`files` / `google-calendar` / `google-drive` / `diary`）の雛形に、拡張名と同じ名前のセットを書いた。ビルトインの `notes` / `memory` はディレクトリを置かないのが標準のため雛形にはセットを書かず、`config.example/lilla.yaml` の `tools.sets` に `notes` / `memory` のセットの例を足した。`lilla_core.testing.write_extension_yaml()` に `tool_sets` 引数を足し、`use_extensions()` も `tool_sets` を読んで登録する。説明は `docs/ja/extensions.md` と `docs/ja/tools.md`
- `Extension.config_template_dir()` を足した（#420。既定は `None`）。拡張の `extension.yaml` のひな形を置いたディレクトリを返し、利用者はそれを `${CONFIG_ROOT}/extensions/<拡張名>/` へコピーして使う。公式拡張パックの 7 つ（`notes` / `memory` / `google-oauth` / `google-calendar` / `google-drive` / `files` / `diary`）はパッケージの `config_template/` にひな形を持つ。非破壊のため `EXTENSION_API_VERSION` は変えていない。説明は `docs/ja/extensions.md` と `docs/ja/getting-started.md`
- Discord のお知らせチャンネル `discord.info_channel_id`（任意）を足した（#405）。INFO と WARNING の知らせの送信先で、未設定なら Discord へは出さずログだけを出す（`error_channel_id` へはフォールバックしない）。INFO の知らせ用に `core/error_notify.py` の `notify_info(bot, message, *, attachment_name=None, attachment_text=None)` を足した
- notes の LLM ツール `llm_notes_write` の書き込み（定期タスクからの呼び出しを含む）で、FrontMatter の `lilla-` で始まるキーが追加・変更・削除されたら、`notify_warning` で警告するようにした（#387。送信先は下記 #405 の変更によりお知らせチャンネル）。警告にはパス・変わったキーと前後の値・コミットのハッシュを書き、書き込みは止めない。新規作成で `lilla-` キーを持つファイルを作ったときは追加として警告する。`lilla-` 以外のキーの変更・前後で同じ値・ダッシュボードの編集 / 削除 / 復元・Git の push・`NotesStorage` からの書き込みでは警告しない。FrontMatter を読めないときと通知の失敗は WARNING ログだけ。`service.write_note()` / `notify_changes()` にキーワード引数 `source`（既定は LLM 以外）を足した。説明は `docs/ja/notes.md`

### Changed

- ダッシュボードの設定画面「拡張機能」の一覧で、設定する項目の無い拡張のカードから「設定する項目はありません」の行をなくし、どのカードも表示名と拡張の名前の 2 行にした（#429）。項目の無い拡張のカードは薄く表示し、クリックしても個別の設定画面へ移動しない。`#/settings/extensions/{name}` を直接開いたときの表示と `GET /api/admin/extensions` の応答は変えていない
- ダッシュボードの設定画面で、ビルトイン拡張（`notes` / `memory`）に「Built-in」、ほかの公式拡張パックの拡張に「Official」のバッジを付けるようにした（#430。以前はどちらも「公式」）。拡張機能の一覧・拡張 1 つの設定画面の見出し・設定画面「全般」の「読み込んでいる機能」で同じバッジを出し、「読み込んでいる機能」の表示名の下の行は拡張の名前だけにした。`GET /api/admin/extensions` と `GET /api/admin/settings/general` の `kind` は、ビルトイン拡張なら `builtin` を返す（以前は `official`）
- **BREAKING**: 拡張の読み込みを、拡張ごとの設定ディレクトリ `${CONFIG_ROOT}/extensions/<拡張名>/extension.yaml` で決めるようにした（#417 で入れた `lilla.yaml` の `extension_modules` を置き換える。#420）。`extension.yaml` のトップレベルのキーは `config`（拡張の設定。`cfg.extensions.<節名>` になる）・`module`（import パス。公式拡張パックは省略でき、`lilla_core.extensions.<名前の - を _ にしたもの>` になる）・`enabled`（既定 `true`。`false` ならディレクトリの中身を見ずに読み込まない）の 3 つだけ。空のファイルはすべて既定値として扱う。`extension.yaml` の無いディレクトリ（ビルトイン拡張を除く）・未知のキー・ディレクトリ名と拡張の `name` の不一致・import の失敗・公式拡張パックでないのに `module` が無い、はいずれも場所を示すエラーで起動を止める（`extensions/` 直下のファイルと `.` で始まるディレクトリは無視する）。設定ディレクトリは `sys.path` に足さない
- **BREAKING**: `lilla.yaml` の `extension_modules` とトップレベルの `extensions:`（拡張の設定）を廃止した（#420）。どちらかが残っていると、`extension.yaml` への移行を案内するエラーで起動を止める（互換の読み替えはしない）。廃止した環境変数 `LILLA_EXTENSIONS` も、残っていれば同じく起動を止める。拡張の設定は各拡張の `extension.yaml` の `config:` へ移す。`settings_model()` の項目を `config:` に書くと、ダッシュボードへ移すよう案内して起動を止める
- ビルトイン拡張（ノート置き場 `notes` とメモリ `memory`）の読み込み方式を変えた（#420）。import パスの一覧 `BUILTIN_EXTENSION_MODULES` を拡張名の一覧 `BUILTIN_EXTENSIONS` に置き換え、ほかの拡張と同じく `${CONFIG_ROOT}/extensions/<拡張名>/` から読む。今までどおり常に読み込み、無効化できない。ディレクトリや `extension.yaml` が無くても既定値で動き、置いてあればほかの拡張と同じように `config:` を読む（設定の置き場所の移行は上の `extensions:` 廃止の項を参照）。ビルトインの `extension.yaml` に `enabled: false` か `module` があれば起動を止める。`memory` は `requires = ("notes",)` を宣言する。ダッシュボードの設定画面の標準機能のメニュー（`#/settings/{name}`）を無くし、notes / memory も「拡張機能」（`#/settings/extensions/{name}`）に並べる
- `load_extensions()` が各拡張の `requires` を見てロード順を並べ替えるようにした（#417 / #420）。依存先が先に来るようにし、依存関係で前後が決まらない拡張どうしは名前の昇順にする。依存先が読み込まれていない・`enabled: false` で止めてある・`requires` が循環しているときは、関係する拡張の名前を含むエラーで起動を止める。`load_extensions()` の引数は `config_root`（省略時は `CONFIG_ROOT`）だけにした。`set_extensions()` を直接呼ぶ場合は並べ替えず、今までどおり渡した順で検証する
- **BREAKING**: `lilla_core.testing.write_minimal_lilla_yaml()` の `extra` に `extensions` / `extension_modules` を渡すと `ValueError` にした（#420）。拡張の設定は新しい `write_extension_yaml(config_root, name, config=None, *, module=None, enabled=None)` で書き、`use_extensions()` は `config_root` の `extension.yaml` の `config` を読んで合成する
- notes のリポジトリを新規作成するとき、OS が作る不要ファイル（`.DS_Store`・`Thumbs.db`・`desktop.ini`）を無視するルートの `.gitignore` を初期コミットとして入れるようにした（#390）。作ったばかりのリポジトリの `main` は空ではなくなり、一覧に `.gitignore` が出る。既存のリポジトリには足さないため、必要なら clone して手で追加し push する。Git の push に限り、ルートの `.gitignore` の追加・変更・削除を許すようにした（UTF-8・`max_content_chars`・NFC などのほかの検査はかかる）。`.gitattributes` などほかのルート直下のファイルと、LLM ツール・ダッシュボード・保存先 `notes` からのルートの `.gitignore` への書き込みは今までどおり拒否する。説明は `docs/ja/notes.md`
- `notify_warning()`（notes の大量削除の通知・FrontMatter の `lilla-` キーの変更の警告など）の送信先を、エラー通知チャンネル（`discord.error_channel_id`）からお知らせチャンネル（`discord.info_channel_id`）へ変えた（#405）。ログのレベルは WARNING のまま。`info_channel_id` が未設定なら Discord へは出さないため、エラー通知チャンネルだけを設定しているホストでは、これまで Discord に届いていた WARNING が届かなくなる。引き続き受け取るには `info_channel_id` を設定すること。`notify_error()` の送信先は変えていない
- notes の申告されたファイル（`Extension.notes_watched_paths()`）の変更の通知を、WARNING（`notify_warning`）から INFO（`notify_info`）に変えた（#405）。送信先はお知らせチャンネルで、`.patch` の添付は今までどおり。説明は `docs/ja/notes.md`

### Fixed

- `!toolresult` の配送で、依頼レコードの配送先チャンネル ID が整数として解釈できないとき、`ValueError` でコマンドごと失敗していたのを、WARNING を出してオーナーの DM へフォールバックするようにした（`commands/discord_util.py` の `resolve_discord_channel` が docstring どおり None を返す）。`!cleardirty` も同じく、例外ではなくチャンネルを解決できない扱いになる。
- DeepSeek の thinking モードで、`run_conversation()` の `pre_tool_calls`（ツールの事前実行）を使う応答が HTTP 400（`reasoning_content` の送り返しを要求）になるのを直した（#321）。これに伴い LLM に届く入力の形が変わる。これまでは事前実行の呼び出しと結果を、LLM がツールを呼んだときと同じ形（assistant の `tool_calls` と `tool` のメッセージ）で会話のメッセージ列に積んでいたが、今後はシステムプロンプトの末尾に `<pre_tool_results note="…">` の中に `<tool_result name="…" arguments='…'>` を並べた節として入れる。節はそのターンのすべての LLM 呼び出し（ツールループ・打ち切り時のまとめ・`final_reply_provider` の書き直し）に付き、会話履歴には保存しない。`note` の文言は UI 文言カタログの `conversation.pre_tool_results_note`。説明は `docs/ja/extensions.md`
- 起動時の `Extensions loaded: ...` / `Extensions disabled: ...` の INFO ログが、ログの設定より前に `load_extensions()` の中で出ていたため捨てられ、起動ログに現れていなかったのを直した（#426）。`load_extensions()` はこれらのログを出さなくなり、新しく足した `core/extension.py` の `log_loaded_extensions()` を `bot.py` が `setup_logging()` の後に呼んで出す。止めた拡張の名前は `get_disabled_extension_names()` で読める。文言とレベルは変えていない
- 信頼しない本文をタグで囲んで LLM へ渡す 3 か所（`!toolresult` の `<external_agent_response>`・`task_channel_summary` の `<channel_transcript>`・部屋のノートの `<channel_note>`）のタグ抜け出し対策が、`</tag>` / `<tag>` の形しか無害化せず、属性付き（`</channel_note x="y">`）・`<` の直後に空白のある形（`< /channel_note>`）・`>` の無い途中までの形を見逃していたのを、テンプレートのフィルタ `strip_tag` と同じ判定で `[tag名 tag]` に置き換えるようにした。判定は `utils/prompt_tags.py` に共通化した
- `send_to_discord`（`task_scheduled_llm` とその派生の定期タスクの通知・`diary` の清書の報告などが使う）の `target` が `channel:` のとき、チャンネルが Discord クライアントのキャッシュに無いと送信が `AttributeError` で失敗していたのを、`dm:` と同じくキャッシュに無ければ API（`fetch_channel`）へ問い合わせて解決するようにした。チャンネルが無い・権限が無いときは Discord の例外がそのまま呼び出し元へ伝わる

## [0.10.0] - 2026-12-02

### Added

- `type: resolver` 経由の会話で、選んだ具体プロバイダーへの送信が失敗したら（同じプロバイダーへの再試行を使い切ったあと。HTTP `404` / `408` / `429` / `5xx`・接続エラー・タイムアウト）、`resolve` をもう一度呼んで選び直し、別の具体プロバイダー名が返れば同じリクエストをそちらへ送り直すようにした（#393）。`LlmResolveContext` に `failure`（失敗の情報）・`reselection`（何回目の選び直しか）・`unavailable_providers`（記憶中の失敗したプロバイダー）を足した。`None`・失敗したものと同じ名前などのときは `fallback` に落とさず元のエラーで失敗させる。回数の上限は resolver エントリの `max_reselections`（既定 2。0 で選び直さない）。`chat_to_llm` の直接の呼び出し・`llm_expert`・`final_reply_provider` の書き直しは対象外。説明は `docs/ja/llm-resolver.md`
- 送信が上の失敗で終わった具体プロバイダーを、`Retry-After`（`retry_max_wait_seconds` を超えて再試行しなかった回も含む）か具体プロバイダーの `cooldown_seconds`（既定 300 秒。0 で記憶しない）の秒数だけプロセスのメモリに記憶し、resolver スクリプトの `ctx.unavailable_providers` に載せるようにした（#393）。コアは記憶するだけで送信は止めない。`LLMError` に `provider_name` / `error_kind` / `status` / `retry_after` を足した。同梱の resolver テンプレートに、代わりのプロバイダーへ回す `FAILOVER_PROVIDERS` の例を足した
- notes の `llm_notes_read` が、読んだノートの FrontMatter に `lilla-cache-expiration-minutes`（正の整数・分）があれば、その分数のあいだ結果をツールのキャッシュ（`tool_cache`）に残し、会話のコンテキストへ入れるようにした（#385）。同梱の YAML は `cache.mode: auto` で、キーはノートのパス、内容は FrontMatter を除いた本文の全文。値が不正なら WARNING を出してキャッシュしない（読み取り結果は変わらない）。書き込み・削除・復元・Git の push で変わったノートのキャッシュはすぐ消す（失敗は WARNING ログだけ）。`ToolCacheRepository` に 1 件を消す `delete(tool_name, args_key)` を足した。説明は `docs/ja/notes.md`
- 拡張が同梱した LLM の定期タスク（`task_scheduled_llm` とその派生クラス。`memory` の夜間タスク・`diary` の聞き取りなど）のプロンプトを、ダッシュボードの設定画面から上書きできるようにした（#383）。`extension_overrides` の `tasks.<ツール名>.prompt` に `{"mode": "append" | "replace", "text"}` で保存し、拡張のプロンプトと同じ規則でデフォルト（同梱のプロンプト）と合成する。置き換えモードの空の本文は保存できない。上書きファイル（`${CONFIG_ROOT}/extensions/<拡張名>/tools/`）に `prompt` を書いたタスクではファイルが優先し、画面に ⚠️ を出す。プロンプトだけの保存はスケジューラへ反映せず、次の実行（`!runtask` を含む）から使われる。保存値が不正・読み込みに失敗したときは WARNING を出してデフォルトを使う。プレビュー API（`POST /api/admin/prompt-preview`）に `target.type: task` を足し、タスクの変数と `notes()` をダミー値で展開する（実際のデータは読まない）。派生クラスは `prompt_variable_names()` でプロンプトの変数名を申告する。説明は `docs/ja/extension-task-override.md`

- プロンプトの source spec（`prompt.system` / `prompt.conversation` / `prompt.discord`・LLM プロバイダーの `prompt`・`task_scheduled_llm` / `llm_expert` の `prompt` など）で、パスの先頭に `$notes` を書くとノート置き場から読めるようにした（#373）。`file:$notes/memory/core.md` / `dir:$notes/memory/personal` のように書き、ディスクの指定と混在できる。組み立てのたびに最新を読み、無いノートは空、notes のパス規則に合わない指定（`..`・空の要素など）はエラーになる。説明は `docs/ja/prompt-sources.md`
- `client_prompt_providers()` のプロバイダに非同期関数も使えるようにした（#373。非破壊のため `EXTENSION_API_VERSION` は変えていない）
- Jinja2 で展開するどのプロンプトでも、関数 `notes("パス")` でノート置き場 `notes` のファイルの本文を読めるようにした（#378）。拡張のプロンプト・スキルなど source spec を書けない場所でも使える。無いファイルは空文字（ディレクトリのパスも空文字で、WARNING ログを出す）、パスの規則違反（`..`・先頭の `/` など。notes の外は読めない）・読み取りの失敗は展開の失敗（WARNING を出して展開前の本文を使う）、100,000 文字を超える本文は切り詰める。`notes` は共通の名前になり、呼び出し元の変数には使えない。説明は `docs/ja/prompt-template.md`
- Jinja2 で展開するどのプロンプトでも、フィルタ `strip_tag("タグ名")` で値の中から `<タグ名>` / `</タグ名>` の形のタグを取り除けるようにした（#374）。読み込んだ本文をタグで囲むときに、本文が囲みの外へ出られないようにするためのもの。大文字小文字と空白は区別せず、取り除いたら WARNING ログを出す。説明は `docs/ja/prompt-template.md`
- メモリの `memory` 拡張（`lilla_core.extensions.memory`）を標準機能として足した（#374）。notes と同じく `LILLA_EXTENSIONS` によらず常に読み込まれ、並べていたら WARNING を出して読み飛ばす。ダッシュボードの表示名は「メモリ」（#396 で「長期記憶」から改めた。会話向け・夜間タスクのプロンプトとツールの説明の呼び名も同じ。拡張名・ツール名・パス・設定キーは変えていない）。説明は `docs/ja/memory.md`
  - 日中は LLM ツール `llm_remember_append` / `llm_remember_get` で、覚えておきたいことを MongoDB の `remember`（`_id` が日付・`entries` に追記）へその日の分として記録する。通常会話で使うには `tools.sets.main` に並べる
  - 夜間タスク `task_memory_review`（毎日 04:30。直前に締まった日の remember を notes の `memory/core.md` と `memory/personal/` へ振り分ける）と `task_memory_compaction`（毎週月曜 03:30。`core.md` から外すものを `memory/journal/YYYYMM.md` へ移す）を同梱した。対象日などはコードで決めてプロンプトの変数で渡し、remember の中身はタグで囲んだデータとして渡す
  - 会話向けのプロンプトに、使い方と `memory/core.md` の本文（`notes()` で会話のたびに読む）を入れる。ダッシュボードの設定 `use_in_conversation`（既定はオン）で切れる。ほかの設定は `day_rollover`（既定 `04:00`）と `notify_core_changes`（既定はオン）
  - notes のトップレベルディレクトリ `memory` を宣言する
- `Extension.notes_watched_paths()` を足した（#374）。ノート置き場 `notes` で、変わったら差分を知らせてほしいファイルのパスを返すと、どの書き込みの経路（LLM ツール・ダッシュボード・`/notes.git` への push・削除・復元）でも、エラー通知チャンネルへ差分の `.patch` を添えて知らせる（非破壊のため `EXTENSION_API_VERSION` は変えていない）
- `ScheduledLlmTask` に、派生クラスがプロンプトの展開に変数を足す `_template_variables(context)` を足した（#374）。`None` を返すとその回は LLM を呼ばない
- `ConversationRepository.list_for_client()` と `list_reacted()` に `before_id` を足し、指定したメッセージより `(time, _id)` の組で古いものを、基準の直前から `limit` 件・古い順で取れるようにした（#397）。返した先頭の `_id` を次の `before_id` に渡すと、さらに古い続きを重複も取りこぼしもなく取れる。`after_id` との同時指定・不正な形式は `ValueError`。説明は `docs/ja/reactions.md`

### Changed

- メモリの `memory` 拡張が `memory/core.md` を `notes_watched_paths()` で申告しないようにし、夜間の整理などで `core.md` が変わるたびにエラー通知チャンネルへ出ていた変更通知（WARNING）をやめた（#391）。ダッシュボードの設定 `notify_core_changes` も外した（互換のための読み替えは無い）。すでにメモリの設定をダッシュボードで保存していると、保存値に残った `notify_core_changes` が未知の項目として扱われ設定を読めなくなる（会話向けのプロンプト・夜間タスクに影響する）ため、更新後に設定画面で「メモリ」の設定を一度保存し直す。notes の大量削除の警告と `Extension.notes_watched_paths()` の仕組みはそのまま
- **BREAKING**: 書き込みの LLM ツール `llm_remember_append`（`memory`）と `llm_diary_draft_set`（`diary`）から `date` 引数をなくし、書き込む日をツールが各拡張の `day_rollover` から決めるようにした（#392）。戻り値の `data.date` に実際に書いた日付を返す。読み取りの `llm_remember_get` / `llm_diary_draft_get` / `llm_diary_draft_faircopy_get` の `date` は任意になり、省略するといまの日付（日記日）を読む（指定すればいまどおりその日。不正な形式は失敗）。`memory` / `diary` の会話向け既定プロンプトと聞き取りタスクの既定プロンプトから「date を必ず指定する」指示と日付の計算方法を消し、日付が `day_rollover`（`{{ settings.day_rollover }}`）で切り替わることだけを書いた。`date` を受け取って捨てる互換の処理は無いため、これらのツールの上書き YAML やプロンプトの上書きが `date` 引数を前提にしていれば手で直す。`memory.service.append_entry(content)` は `(日付, 追記したか)` を、`diary.service.set_draft(content)` は書いた日付を返すようになり、両 service に `resolve_read_date()` を足した
- **BREAKING**: `list_for_client()` / `list_reacted()` で `after_id` の基準のメッセージが無いとき、`since` があっても `since` だけの絞り込みに落とさず、常に `ConversationNotFoundError` を送出するようにした（#397）。`before_id` も同じ
- **BREAKING**: 拡張が同梱したツール YAML（`tool_config_roots()`）の上書きを、`${CONFIG_ROOT}/extensions/<拡張名>/tools/` に置く差分の YAML に変えた（#382）。同梱分へトップレベルのキー単位で重ね（リストは丸ごと置き換え、`type` は省略できる）、止めるなら `enabled: false` を書く。`${CONFIG_ROOT}/tools` に同梱分と同じ stem の YAML を置いて丸ごと置き換える従来の方法は廃止し、起動時のエラーにした（移行の読み替えは無いので、手で移す）。同梱していない stem の上書き・ロードしていない拡張のディレクトリ・YAML の構文エラーも起動時のエラーになる。同梱タスクの `schedule` / `enabled` は、上書きファイルに書いたものがダッシュボードの `extension_overrides` の `tasks` より優先し、設定画面ではその項目に ⚠️ で知らせる（入力・保存はできるが使われない）。書いたキーをツールが受け付けるかは検査しない上級者向けの手段。説明は `docs/ja/tools.md`
- **BREAKING**: `lilla_core.utils.resource_loader.load_text_resources` を非同期関数にした（#373）。`text = load_text_resources(spec)` は `text = await load_text_resources(spec)` に書き換える。同期版は残していない
- **BREAKING**: `AppConfig` のプロパティ `system_prompt` / `conversation_prompt` / `discord_client_prompt` をやめ、非同期の `load_system_prompt()` / `load_conversation_prompt()` / `load_discord_client_prompt()` に置き換えた（#373）。`cfg.system_prompt` は `await cfg.load_system_prompt()` に書き換える。読む内容と「呼ぶたびに読み直す」意味は変わらない
- **BREAKING**: `ScheduledLlmTask._build_prompt()` を非同期にした（#373）。オーバーライドしているサブクラスは `async def` にする
- **BREAKING**: `lilla_core.services.prompt_template` の `render_template()` / `render_or_raw()` / `render_prompt()` / `preview_skill_prompt()` と、`lilla_core.services.skills.format_skill_instruction()` を非同期関数にした（#378。Jinja2 を async モードで動かすため）。呼び出しは `await` を付けて書き換える。同期版は残していない
- **BREAKING**: メモリの `memory` が常に読み込まれるようになったため、ホストが同じ stem・同じ名前のツール（`llm_remember_append` / `llm_remember_get` など）を自前で持っていると、ツールファイルの重複で起動時に落ちる（#374）。ホスト側の実装を外し、使い続ける記憶は手で notes の `memory/` へコピーする（自動の移行はしない。`remember` コレクションの形は同じなのでそのまま使える）。ホストの `prompt.system` に `file:$notes/memory/core.md` を書いていたら外す（同じ本文が 2 回入る）
- notes の LLM ツール（`llm_notes_list` / `llm_notes_read` / `llm_notes_write` / `llm_notes_search`）の YAML を notes に同梱した（#375）。ホストが `${CONFIG_ROOT}/tools` に YAML を置かなくてもロードされ、タスクの `available_tools` と `POST /api/tools/call` から呼べる。通常会話で使うには引き続き `tools.sets.main` に並べる。ホストの同じ stem の YAML は同梱分を置き換え、`enabled: false` で個別に止められる（いま置いている YAML はそのまま使える）

### Fixed

- `/notes.git` への push にファイルの追加が含まれると、差分の読み取りが失敗して大量削除の通知が出なかったのを直した（#374）

## [0.9.0] - 2026-11-20

### Added

- `Extension.display_name()` を足した（#363）。ダッシュボードの設定画面に出す拡張の表示名で、既定は `None`（`name` を使う）。空でない文字列以外を返すとロード時に落ちる。公式拡張パックと notes には日本語の表示名を付けた（非破壊のため `EXTENSION_API_VERSION` は変えていない）
- ダッシュボードの設定画面に「全般」（`GET /api/admin/settings/general`）を足した（#363）。表示言語・タイムゾーン・LLM のプロバイダー・ツールの無効化・内部スケジューラ・listen 先・読み込んだ拡張を読み取り専用で出す（正本は `lilla.yaml`。秘匿情報とプロバイダーの URL は出さない）
- 公式拡張パックに日記の `diary` 拡張（`lilla_core.extensions.diary`）を足した（#355）。
  - 日ごとの下書き（MongoDB の `diary_drafts`）を読み書きする LLM ツール 3 つ（`llm_diary_draft_get` / `llm_diary_draft_set` / `llm_diary_draft_faircopy_get`）、既定タスク 2 つ（毎日 22:00 の聞き取り `task_hearing_diary`・毎日 03:30 に notes の `diary/` へ清書を書く `task_write_diary`）、会話向けのプロンプト（ja / en）、ダッシュボードで編集する設定（テンプレート・日付の切り替わり時刻・清書の保存先とパス）を持つ。ツールとタスクの YAML は同梱している
  - `LILLA_EXTENSIONS` に `diary`（または `lilla_core.extensions.diary`）を並べると読み込む。通常会話で使うには `tools.sets.main` に `llm_diary_draft_get` / `llm_diary_draft_set` を並べる
  - lilla-agent の `diary` 拡張を移したもので、拡張名・設定の節・コレクション・notes の置き場所は同じ。ツールが返すエラーとダッシュボードに出る設定の検証の文言は英語にした
  - 説明は `docs/ja/diary.md`
- ダッシュボードに Jinja2 テンプレートの共通入力部品を足し、スキルの本文の追加欄・編集欄と拡張のプロンプトの上書き欄で使うようにした（#352）。
  - 「Jinja2 テンプレート」の表示と変数の一覧（`current_hour`、拡張のプロンプトでは秘匿値を除く `settings.名前` も）を出し、クリックで差し込める
  - 入力中に（約 0.4 秒待ってから）保存時と同じ試しの展開を行い、エラー（構文エラーは行番号つき）か展開後のプレビューを出す。`{# … #}` で消える部分も行番号つきで並べる
  - プレビュー用の API `POST /api/admin/prompt-preview`（ログイン必須。本文は保存しない）を足した。展開は保存時の検査と同じ関数（`services/prompt_template.py` の `preview_skill_prompt()` / `preview_extension_prompt()`）で行う
  - 部品は `dashboard/jinja-editor.js` の `Alpine.data('jinjaEditor', …)`。使い方は `docs/ja/dashboard.md`
  - 保存の形式と保存時の検査の合否は変えていない

### Changed

- 開発・既定の実行環境を Python 3.14 にした（#361）。サポートする最低版は 3.12 のまま（`requires-python = ">=3.12"`）。classifier に 3.14 を足し、CI は普段（develop / main への push）は 3.14 だけ、main 向けの PR では 3.12 と 3.14 の両方でテストする
- **BREAKING**: ダッシュボードのナビを整理した（#363）。
  - 組み込みの画面のラベルを日本語にした（ホーム / 会話 / メモ / スキル / 使用量、右上のメニューはログ / 設定 / ログアウト）
  - 管理画面 Extensions（`#/admin/extensions`）を **設定**（`#/settings`）に置き換えた。左のメニューで「全般」・標準機能（今は ノート、`#/settings/notes`）・「拡張機能」（`#/settings/extensions`。設定する項目の無いものも含むすべての拡張の一覧。公式拡張パックには「公式」の印）を切り替え、各拡張の設定は `#/settings/extensions/{name}` で開く
  - 拡張の画面と設定の画面を相互にリンクした（`GET /api/dashboard/nav` の拡張の項目に `settings_hash` を足した）
  - `GET /api/admin/extensions` は編集できない拡張も含むすべての拡張を返し、各要素に `display_name` / `kind` / `settings_hash` / `page_hash` を足した
  - 拡張の名前 `settings` を予約名に加えた
  - 移行手順: 古いハッシュ `#/admin/extensions` の別名は置いていない（開くとホームへ戻る）。ブックマークは `#/settings` に張り直す。API のパスは変えていない

- **BREAKING**: スキルに「LLM から呼べるか」のフラグ `llm_callable`（真偽値）を足し、`llm_load_skill` で読み込めるスキルと
  システムプロンプトのスキル一覧を、有効かつ `llm_callable` が `true` のものだけにした。`false` のスキルは `!skill` での手動呼び出し専用になる
  - 未設定（このフラグを持たない既存のスキル）は LLM から呼べない扱いにする（互換の読み替えはしない）。LLM に読み込ませたい既存のスキルは、
    ダッシュボードの Skills 画面で「LLM から呼べる」をオンにし直す（`llm_load_skill` を使っていなければ対応は不要）
  - `POST /api/skills` と `PATCH /api/skills/{id}` が `llm_callable`（真偽値。POST で省略すると `false`）を受け付けるようにした。真偽値以外は 400
  - Skills 画面に「LLM から呼べる」のチェックボックスを足した（追加フォームと各スキル）
  - `SkillRepository` に `get_llm_callable()` を足し、`add()` / `update()` が `llm_callable` を受け取るようにした。`llm_load_skill` は LLM から呼べないスキルを
    `tool.load_skill.manual_only` の文言でエラーにする
  - `!skill`（呼び出し・一覧）と、拡張が使う `get_enabled()` の挙動は変えていない

- **BREAKING**: 拡張のプロンプトの上書き（`extension_overrides` の `prompt`）を、「デフォルトプロンプトに追加」と「デフォルトプロンプトを置き換える」から選べるようにした（#312）。
  - 保存形式を文字列 1 つから `{"mode": "append" | "replace", "text": 文字列}` に変えた。保存するのはモードと入力した本文だけで、デフォルトとの合成は実行時に行う。`append` はその拡張自身の `default_prompt()`（`ui.locale` で選んだもの）と入力した本文を、それぞれ独立した Jinja2 テンプレートとして展開してから空行区切りでつなぐため、拡張のデフォルトの更新や `ui.locale` の変更に追従する（追加分から既定側の `{% set %}` やマクロは参照できない）。`replace` は入力した本文だけを使い、空文字は従来どおり「注入しない」
  - `PATCH /api/admin/extensions/{name}/overrides` の `prompt` は `{"mode", "text"}` か `null`（解除）になった。文字列・未知のモードやキー・型の違いは 400。保存時の構文チェックと試し展開は、どちらのモードでも入力した本文だけが対象
  - `GET /api/admin/extensions/{name}` の `prompt` から `override` を外し、`mode` / `text` を足した。`effective` はデフォルトと入力した本文を展開前のまま空行でつないだ表示用の本文
  - ダッシュボードにプロンプトの上書きの共通入力部品（`dashboard/prompt-override-editor.js` の `Alpine.data('promptOverrideEditor', …)`）を足し、Extensions 画面のプロンプトの欄で使うようにした。追加モードのときだけ入力欄の上にデフォルトの本文（言語つき・読み取り専用）を出し、従来の欄の下の折りたたみの「デフォルト」欄はなくした。`jinjaEditor` とプレビュー API は変えていない
  - 移行手順: 以前の形式（文字列）の上書きは読み替えず、不正な値として扱って WARNING を出しデフォルトを使う（自動では移行しない）。残っている場合は Extensions 画面で上書きを保存し直すか、「デフォルトに戻す」を押す
- **BREAKING**: `lilla.yaml` の `tools.sets.main` を必須にした（#354）。
  - `tools:` 節・`tools.sets`・`sets.main` のどれかが無いと、起動時に設定エラーで落ちる。これまでは `main` が無いと黙って「ツールなし」になり、通常会話・`task_scheduled_llm` / `llm_expert` の `$main` がエラーも出さずにツール無しで動いていた
  - ツール無しで動かすなら `main: []` と書く（空のリストは許す）。`$main` の展開で `main` が無いときに空として扱う分岐は消した
  - テスト用ヘルパー `lilla_core.testing.write_minimal_lilla_yaml()` が書く最小構成に `tools.sets.main: []` を足した
  - 移行手順: `main` を書いていない `lilla.yaml` に `tools:` / `sets:` / `main: []`（または通常会話で使うツールの stem）を足す。テストで `lilla.yaml` を自前で書いている場合も同じ
- **BREAKING**: 運用者が書くプロンプト全般を Jinja2 のテンプレートとして展開するようにした（#350）。
  - 対象は `prompt.system` / `prompt.conversation` / `prompt.discord`・LLM プロバイダーの `prompt`・`llm_expert` / `task_scheduled_llm` の `prompt`・拡張の `client_prompt_providers()` が返した本文・スキルの本文（`!skill` と `llm_load_skill`）・拡張のプロンプト。会話履歴・ユーザーメモ・ツール結果・`!skill` の追加指示・スキルの名前と説明などのデータは展開しない
  - どのプロンプトにも共通の変数 `current_hour`（今の日時を `ui.timezone` で `YYYY-MM-DD HH:xx` にした文字列。例 `2026-11-14 20:xx`）を渡す。拡張のプロンプトにはこれまでどおり `settings` も渡す。展開の処理は `services/prompt_template.py` の `render_template()` 1 つにまとめ、失敗時に元の本文を使う入口として `render_or_raw()` を足した
  - 展開に失敗したら（構文エラー・未定義の名前など）、どのプロンプトかを含む WARNING を出して展開前の本文をそのまま使う（会話・タスクは止めない）
  - ダッシュボードの Skills 画面でスキルを追加・編集するときは本文を試しに展開し、展開できなければ 400 で保存しない
  - **`task_scheduled_llm` の `{{now}}` の置き換えを廃止した**。`{{now}}` は未定義の名前として展開に失敗し、WARNING を出して `{{now}}` が残ったまま LLM へ渡る。移行手順: プロンプトの `{{now}}` を `{{ current_hour }}` に書き換える（分までは入らなくなる）。あわせて、既存のプロンプト・スキルに `{{` / `{%` / `{#` が文字として含まれていないかを確かめ、含まれていれば `{% raw %}…{% endraw %}` で囲む
- ノート置き場 `notes` の書き込めるトップレベルディレクトリを、拡張が宣言できるようにした（#343）。
  - `Extension` に `notes_directories()` を追加した（既定は空）。「ディレクトリ名 → `{"ja": 用途, "en": 用途}`」を返すと、そのディレクトリの配下へ書ける。名前の形（ノートのパスの要素 1 つ）・用途の形が不正なものと、notes の `user` やほかの拡張と重なる名前は起動時に落ちる
  - notes 自身が持つ許可リストは `user/` だけになり、**`diary/` を外した**。`diary/` へ書く拡張（日記の拡張など）は `notes_directories()` で `diary` を宣言しないと書き込みが失敗する（既存の `diary/` のノートは読み取り・一覧・検索・削除ができる）
  - 許可リストは `user/` と、ロード済みの拡張が宣言したディレクトリを合わせたもの。パスの検証・notes のデフォルトのプロンプト・エラー文はこれを使う。プロンプトの用途の説明には具体的なファイルのパスやパスの形を書かない
  - `lilla_core/extensions/notes/paths.py` の `WRITABLE_TOP_LEVEL_DIRS` は無くなり、notes 自身の分は `CORE_WRITABLE_TOP_LEVEL_DIRS`、合わせた許可リストは `writable_top_level_dirs()` で読む。宣言の一覧は `core/extension.py` の `get_notes_directories()` で引ける
  - エラー文・ツールの説明のパスの例を `user/memo.md` にした
- ノート置き場 `notes` のルート直下への新規作成を禁止し、書き込めるトップレベルディレクトリを `diary/` と `user/` に限った（#341）。
  - ルート直下のファイルと、許可リストに無いトップレベルディレクトリへの書き込み（作成・上書き・追記・直前の版への復元）は、LLM ツール・ダッシュボード・保存先 `notes` のどこからでもパスの誤りとして失敗する。`diary/` と `user/` の配下は人も LLM もこれまでどおり書ける
  - 既存のルート直下のファイルは読み取り・一覧・検索ができ、ダッシュボードから削除できる（自動では移さない）
  - 許可リストは `lilla_core/extensions/notes/paths.py` の `WRITABLE_TOP_LEVEL_DIRS` だけに持つ（設定項目・拡張からの登録 API は無い。#343 で拡張が宣言する形に変えた）
  - notes 拡張にデフォルトのプロンプト（`ja` / `en`）を足した。ルート直下へは書けないことと書けるディレクトリを許可リストから組み立てて伝え、`client_type` が `task` 以外の会話に入る
- ノート置き場 `notes` の保存先を MongoDB から、ディスク上の bare Git リポジトリ（dulwich。作業ツリーなし）に変えた（#338）。
  - 置き場所は新しい設定 `extensions.notes.repo_path`（絶対パス。既定 `/app/data/notes.git`）。無いか空のディレクトリなら起動時に `main` を持つ bare リポジトリを作る。読み取り専用のコンテナでは、書き込めるボリュームをマウントする必要がある
  - リポジトリを開けなくてもボットは止めず、ERROR ログを出して起動を続ける（ノートの操作だけがそのつど失敗する）
  - 1 回の書き込みが 1 コミットになり、作成・更新日時はコミットの時刻から決める。書き込みは 1 つずつ順番に処理する。検索は最新の `main` を順に読む部分一致
  - 「直前の版」は、そのファイルを最後に変えたコミットの 1 つ前の内容を Git から読む。復元も新しいコミットとして書く。LLM ツール・ダッシュボードの API・保存先 `notes` の形は変わらない
  - `notes` / `notes_history` コレクションは使わなくなった（データの移行はしない）。`extensions.notes.history_retention_days` は廃止し、残っていると消すよう案内して起動時に落ちる
  - 新しい設定 `extensions.notes.deletion_alert_lines`（既定 50）。上書き・削除・復元で消える行がこの数以上なら、WARNING ログとエラー通知チャンネルへ、パス・行数・コミットのハッシュと差分の `.patch` 添付で知らせる（書き込みは止めない）
  - 依存に `dulwich` を追加した
- `core/error_notify.py` に、エラーではない知らせをエラー通知チャンネルへ送る `notify_warning(bot, message, *, attachment_name=None, attachment_text=None)` を追加した（WARNING ログつき・テキストの添付可・例外は投げない）
- ノート置き場 `notes` を、`LILLA_EXTENSIONS` に並べたときだけ有効な公式拡張パックの拡張から、常に有効な標準機能にした（#333）。
  - `load_extensions()` が `LILLA_EXTENSIONS` によらず notes を先頭に読み込む（設定 `extensions.notes`・保存先 `notes`・ダッシュボードの
    「ノート」画面・`notes` / `notes_history` の初期化が常に有効）。他の拡張は `requires` を書かずに notes がある前提で使える
  - `LILLA_EXTENSIONS` に `notes` / `lilla_core.extensions.notes` が残っていても起動は失敗せず、二重には読み込まずに WARNING を出して
    読み飛ばす（列挙は外してよい）
  - LLM ツール（`llm_notes_*`）は従来どおり YAML を置いたものだけ有効で、引数・戻り値も変わらない。パッケージは `lilla_core.extensions.notes` のまま
  - 読み込む拡張の一覧（`load_extensions()` / `get_extensions()` の戻り値）の先頭に、常に `notes` が入る

### Added

- 拡張のプロンプト（`default_prompt()` のデフォルトと、ダッシュボードで保存した上書き）を Jinja2 のテンプレートとして展開するようにした（#346）。
  - テンプレートに渡す変数は `settings` だけで、中身はその拡張の画面管理の設定（`settings_model()`）を会話ごとに読み直したもの。`SecretStr` / `SecretBytes` の値は入れ子の中も含めて除く。設定を持たない拡張は DB を読まずに空にする。`settings` は読み取り専用の入れ物で、項目名が `items` / `get` などの dict のメソッド名と同じでも `settings.名前` は値を返す
  - 展開はサンドボックス（`SandboxedEnvironment`）で、自動エスケープなし・未定義の名前は失敗（`StrictUndefined`）・末尾の改行は残す。設定値の中の波括弧はもう一度展開しない
  - 展開に失敗したら拡張名を含む WARNING ログを出し、展開前の本文をそのまま注入する（会話は止めない）。展開後が空白だけなら注入しない
  - **既存のデフォルトや上書きに `{{` / `{%` / `{#` が文字として含まれていると、展開に失敗して展開前のまま注入され、WARNING が出続ける**。文字として書くなら `{% raw %}` で囲む。`notes_directories()` の用途の文も notes のプロンプトとして展開されるため、これらを書かない
  - ダッシュボードの Extensions 画面でプロンプトの上書きを保存するときは、構文と、今の設定での試しの展開を確かめ、通らなければ 400 で保存しない（設定を読めなければ構文だけ）。詳細の `prompt` に `settings.名前` で使える名前の一覧（`template_variables`）を足した
  - 依存に `jinja2` を追加した

- ノート置き場 `notes` の bare Git リポジトリを、共有 HTTP サーバーの `/notes.git` から Git の smart HTTP で clone / fetch / push できるようにした（#345）。
  - 認証は共有 HTTP サーバーの Bearer トークン。Git からは `http.extraHeader` で `Authorization: Bearer <token>` を付ける。有効 / 無効の設定と、読み取り・書き込みの権限の区別は持たない（共有 HTTP サーバーを信頼できるネットワークだけで listen させる前提。理由は `docs/ja/notes.md`）
  - push は通常の書き込みと同じロックで直列化し、`refs/heads/main` の fast-forward だけを受け付ける。push に含まれる全コミットの追加・変更したファイルに、通常の書き込みと同じパスの規則・書けるトップレベルディレクトリ・本文の上限をかけ、通常ファイル・UTF-8 のテキストに限る。1 つでも満たさなければ push 全体を断り、理由は `git push` の出力に出る
  - push で消えた行の合計が `deletion_alert_lines` 以上なら、通常の書き込みと同じ大量削除の通知を出す（複数ファイルのときの文言は `notes.alert.large_deletion_files`）
- ダッシュボードの拡張設定（`settings_model()`）の汎用フォームに、選択肢から複数を選ぶ入力部品（チェックボックス群）を追加した（#335）。
  - `Field` の `json_schema_extra` に `widget: "checkbox-group"` と、静的な `choices`（`{value, title}` か値だけのリスト）または
    動的な `choices_from` を書く。最初の `choices_from` は `writable_file_storages`（`read_only` が偽の保存先）。部品は型から推測しない
  - `describe_fields()` が `widget` / `items_type` / `choices` / `choices_from` / `supported` を返し、`build_settings_detail()` が
    `choices_from` を今の候補へ解決する。全部オフは `[]` を明示して保存し、今の候補に無い保存値は落とさずに注意つきで残す
  - `widget` の宣言が不正（未知の部品・スカラーの配列でない・`choices` と `choices_from` が無い／両方ある・未知の `choices_from`）な
    `settings_model()` は拡張のロード時に落とす
  - `widget` の無い配列・入れ子のモデルは、テキスト入力に落とさず「このフォームでは未対応」と表示する（保存時は今の値をそのまま送る）

- 会話履歴 1 件の今の `reactions` を返す `ConversationRepository.get_reactions(conversation_id)` を追加した（#329）。
  会話履歴が無ければ `ConversationNotFoundError`、`conversation_id` が ObjectId として不正な形式なら `ValueError` を送出する。
  利用側がリポジトリの非公開属性 `_collection` を読まずに済むようにするため

- 会話履歴のメッセージに付いたリアクションを保存し、LLM のコンテキストに含めるようにした（#325）。
  - `conversations` の各ドキュメントに `reactions` 配列（`emoji`・カスタム絵文字なら `emoji_id`・`source`・`reacted_at`）を
    保存する。同じメッセージに同じ絵文字は 1 つまで。`message.content` には混ぜない
  - 経路に依存しない追加・削除 `lilla_core.services.reactions.add_reaction` / `remove_reaction` と、変更を受け取るフックの
    登録 `register_reaction_hook` を追加した。対象の会話履歴が無ければ `ConversationNotFoundError` を送出し、重複した追加・
    付いていない絵文字の削除（`False`）と区別できる。フックへ渡す `ReactionChange` は変更後のそのメッセージの
    `reactions` 全体を持つ
  - Discord の Bot の発言へのリアクションの追加・削除（キャッシュ外のメッセージ・DM を含む）を保存する。Bot 自身と
    オーナー以外のリアクションは無視する。`bot_client.py` でリアクションのインテントを明示的に有効にした（特権インテントではない）
  - `ConversationRepository.list_for_client()` の各要素に `reactions`（無ければ空配列）を含めるようにした。既存の項目の形は変えない
  - リアクション付きのメッセージだけを絵文字で絞り込み・ページングして返す `list_reacted()` と、絵文字ごとの件数を全期間で
    集計する `count_reactions()` を追加した。`reactions` を持つドキュメントだけの部分インデックスと、`discord_message_ids` の
    インデックスを起動時に作る
  - システムプロンプトの末尾に、送る会話履歴に含まれるメッセージへのリアクションだけを載せる「最近のリアクション」
    （`## Recent Reactions`）の節を足す（対象が無ければ出さない。メッセージの ID は渡さない）

- テキストファイルの保存先の共通インタフェース `lilla_core.core.file_storage.FileStorage` を追加した（#313）。
  - `read` / `write`（`mode` は `create` / `overwrite` / `append`）/ `list` / `exists` と `read_only` を持ち、失敗は
    `FileStorageError` の派生（パス・不在・権限・既存・テキストでない）で分かる
  - `Extension` に `file_storages()`（「名前 → `FileStorage`」。既定は空）を追加した。名前は拡張名と同じ形で、拡張どうしの
    重複・`FileStorage` 以外の値はロード時に落とす。利用側は `get_file_storage(name)` / `list_file_storages()` で引く
  - `files` 拡張が、ホワイトリストのディレクトリを保存先 `files` として申告するようにした（ツールと同じ検証を通る）
- 公式拡張パックに、MongoDB に保存する汎用のノート置き場 `notes` 拡張（`lilla_core.extensions.notes`）を追加した（#313）。
  - `files` と同じ形の LLM ツール `llm_notes_list` / `llm_notes_read` / `llm_notes_write` / `llm_notes_search`（YAML を置いた
    ものだけ有効）と、ダッシュボードの「ノート」画面（ツリー・閲覧・検索・編集・削除・直前の版への復元）を持つ
  - 保存先 `notes` として `FileStorage` を申告する
  - 上書き・削除の直前の版を `notes_history` に TTL 付きで 1 件残す。設定は任意の `extensions.notes`
    （`max_content_chars` / `max_read_chars` / `history_retention_days`）

### Changed

- LLM が返したツール呼び出しは、その会話で LLM に渡したツール（`tools.sets` / `allowed_tool_names` の展開と
  `supported_client_type` の絞り込みを経た tools パラメータ。`llm_expert` では `available_tools`）に含まれるものだけを
  実行するようにした（#290）。これまでは読み込んだ全ツールから名前で探して実行していたため、渡していないツールの名前を
  LLM が返す（取り違えやプロンプトインジェクション）と実行されていた。含まれない呼び出しは引数の解釈より先に弾き、
  `execute_tool_call` を呼ばずに「ツール '{名前}' はこの会話で使えません」のエラーを tool メッセージで返して WARNING ログを
  出す（ループは続け、`called_tool_names` には含めない）。拡張が `run_tool_loop` を直接使う場合も同じで、`tools` に
  渡していないツールは実行されない。ツールの中から `call_tool` で別のツールを呼ぶ入れ子の呼び出しは対象外

### Removed

- PR のマージを外部の Webhook へ通知する GitHub Actions workflow `notify-grok-bot-merged.yml` を削除した（#330）。
  受け取り側が GitHub の PR マージイベントを直接受け取る方式に移ったため。Secrets
  `GROK_BOT_CORE_MERGED_WEBHOOK_URL` / `GROK_BOT_CORE_MERGED_WEBHOOK_AUTHORIZATION` も不要になった。
  リリース通知（`release.yml`）は変わらない

## [0.8.0] - 2026-11-08

### Added

- 外部のスケジューラへ時刻の管理を任せるための設定と API を追加した（#309）。
  - `lilla.yaml` に `scheduler.enabled`（既定 `true`。真偽値のみ）を追加した。`false` にすると APScheduler による定期起動
    だけを始めず、タスクのロード・共有 HTTP サーバー・`POST /api/runtask`・`!runtask` は従来どおり使える。起動時にだけ読む
  - 共有 HTTP サーバーに `GET /api/tasks`（Bearer 必須）を追加した。ロード済みの定期タスクごとに、拡張の上書きを重ねた
    実効の `schedule` / `enabled` と `timezone`（`ui.timezone` の IANA 名。未指定なら `+09:00` 形式の UTC オフセット）を返し、
    `scheduler_enabled` と `cron_format`（`apscheduler3`）も付ける。上書きは呼ぶたびに DB から読み、読み込み失敗は 503、
    実効スケジュールを解決できないタスクがあれば 500 で返す（空の一覧にはしない）
  - 実効値の解決を `lilla_core.services.task_schedules` にまとめ、内部スケジューラ・ダッシュボード・`GET /api/tasks` で共有した
  - `task_handler.apply_task_overrides()` は内部スケジューラが無効な設定のとき `scheduler_disabled` を返す
    （ダッシュボードの反映結果にも出る）。`task_handler.is_scheduler_enabled()` を追加した
  - 拡張の `http_routes()` は `GET /api/tasks` を申告できなくなった（コアのルートと重なるため）

- task ツールなどから `!mongodata` と同じ形で MongoDB へ書き込むヘルパー `lilla_core.tool_support.mongodata.save_document()` を
  追加した。`key` を渡すと `{key: 値}` を条件に `$set` で upsert し、省略すると insert する。書き込めるのは
  `commands.mongodata.allowed_collections` に並べたコレクションだけで、`!mongodata` もこの関数で書き込むようにした
  （コマンドの挙動は変えていない）

- `send_http_request()` に省略可能な引数 `cookie_jar`（`aiohttp.abc.AbstractCookieJar`）を追加した。渡すとそのクッキージャーで
  セッションを作るため、同じ `aiohttp.CookieJar` を続けて渡せば、ログインで受け取ったセッションクッキーをその後のリクエストへ
  引き継げる（プロキシの適用は従来どおり）。省略時の挙動は変えていない

- task ツールの YAML でも `type: self` を使えるようにした。LLM ツールと同じく、ツールルートを探索せず YAML と同じディレクトリ・
  同名の `.py`（`${CONFIG_ROOT}/tools/task_foo.yaml` なら `task_foo.py`）からクラスを読む。ロードはツールを置いてよいディレクトリ
  （探索ルート・拡張の同梱 YAML ディレクトリ・`${CONFIG_ROOT}/tools`）の配下に限り、外を指すシンボリックリンクは読まない。
  同名の `.py` が無ければ WARNING を出してそのツールだけスキップする

- `ConversationRepository.list_for_client()` に省略可能な差分取得の引数 `after_id` / `since` を追加した（#288）。
  `after_id` はそのドキュメントより `(time, _id)` の組で新しいもの（自身は含まない。同じ `time` の後続も含む）、`since` は
  その時刻以降（境界ちょうどを含む）を返し、どちらかを渡したときは古い順に返す。`after_id` が ObjectId として不正なら
  `ValueError`、存在しなければ `since` があれば `since` だけで絞り込み、無ければ新しい例外 `ConversationNotFoundError`
  （`lilla_core.core.exceptions`。`LookupError` の派生）を送出する。引数を省略した場合は従来どおり新しい順
- `ConversationRepository.save_entry()` と `MemoryManager.add_conversation_entry()` を追加した（#288）。引数は `save()` /
  `add_conversation()` と同じで、保存したエントリの `_id`（`str`）と `time`（UTC の timezone-aware な `datetime`）を持つ
  `SavedConversation` を返す。返す `time` は `list_for_client()` が返す値と `==` で一致する。既存の `save()` /
  `add_conversation()` の引数と戻り値（`_id` の `str`）は変えていない

- `run_conversation()` に任意の引数 `pre_tool_calls`（`[{"tool": str, "args": dict}]`。`args` は省略可）を追加した（#286）。
  LLM を呼ぶ前に書かれた順にツールを実行し、LLM が自分で呼んだときと同じ形の呼び出しと結果を最新の user メッセージのあとに積んでから
  通常のツールループに入る。実行できるのはその会話で LLM に渡すツールだけで、使えないツール・不正な引数・実行中の例外はエラーの結果として
  LLM に渡す（会話は止めない）。往復回数の上限には数えず、会話履歴にも保存しない。実行したツール名は resolver に渡す `called_tool_names` に含める。ツールなしの会話では WARNING ログを出して無視する。
  渡さなければ従来どおり

- 拡張がデフォルトのプロンプトを持てるようにした（#281）。`Extension.default_prompt()` が言語ごとの本文
  （`{"ja": "...", "en": "..."}`。特定の言語は必須ではない。既定は `None`）を返すと、`client_type` が `task` 以外の会話で、既存の
  システムプロンプト・クライアント固有プロンプト・会話プロンプトの後ろ、登録チャンネルの一節の前に、拡張のロード順で
  空行区切りに注入する。本文は `ui.locale` に一致する言語、無ければ `ja` → `en` → 定義の先頭の言語の順に選ぶ。形が不正（`dict` でない・空・
  文字列以外を含む）な拡張はロード時に失敗する。メソッドの追加のため `EXTENSION_API_VERSION` は変えていない
- MongoDB の新しいコレクション `extension_overrides`（`extension` にユニークインデックス。起動時に作成）で、拡張ごとに
  プロンプトを上書きできるようにした（#281）。ドキュメントの `prompt`（文字列）がデフォルトの全文を置き換え、空文字は
  「注入しない」を意味する。`prompt` が文字列でない場合と読み込みに失敗した場合は WARNING ログを出してデフォルトを使う。
  上書きは言語を区別せず、キャッシュもしない（組み立てのたびに読む）。書き込み API・ダッシュボードの編集画面はまだ無い
- `extension_overrides` の拡張ごとのドキュメントの `tasks` キー（`{"<ツール名>": {"schedule": "<crontab>", "enabled": false}}`）で、
  拡張が `tool_config_roots()` で同梱したタスクの実行スケジュールと定期実行の有効・無効を、タスクごと・項目ごとに上書きできるようにした
  （#284）。上書きは起動時にスケジューラへジョブを登録するときに読む（キャッシュしない）。`enabled: false` はジョブを登録しないだけで、
  ツール YAML の `enabled: false` と違いツールはロードされ `!runtask` で実行できる。不正な値・拡張が同梱していないツール名・読み込みの
  失敗は、拡張名とツール名を含む WARNING ログを出してデフォルトにフォールバックする（起動は止めない）。コア組み込みのタスクは対象外。
  稼働中のスケジューラへ再起動なしで反映する非同期関数 `handlers/task_handler.py` の `apply_task_overrides(extension_name, task_name=None)`
  を追加した（#305 でダッシュボードの編集画面から呼ぶようになった）
- `loaders/tool_paths.py` に、拡張が同梱したツール YAML の stem と拡張名の対応を返す `resolve_tool_config_owners()` を追加し、
  `load_all_tools()` の各エントリに同梱した拡張の名前（`extension`。無ければ `None`）を入れるようにした（#284）

- 拡張の設定をダッシュボードで編集し、再起動なしで使える **画面管理の設定** を追加した（#306）。拡張は新しい任意のメソッド
  `Extension.settings_model()` で設定のモデルを宣言し、値は MongoDB の `extension_settings`（拡張ごとに 1 ドキュメント、起動時に
  ユニークインデックスを作る）に保存する。読み取りは `services/extension_settings.py` の `load_settings(name, model)`（非同期・呼ぶたびに
  DB を読む）で、未保存なら宣言した初期値を返し、DB から読めないときは `SettingsUnavailableError`、保存値が不正なときは
  `InvalidStoredSettingsError` を投げる（初期値で黙って置き換えない）。全項目に既定値が無い・既定値が検証を通らない・`config_model()`
  と同じ項目を持つ拡張はロード時に失敗し、画面管理の項目を `lilla.yaml` の `extensions.<節名>` に書くと移行先を示して起動時に失敗する。
  ダッシュボードの Extensions 画面に設定の汎用編集欄と `PUT /api/admin/extensions/{name}/settings` を追加した。`settings_model()` を
  定義しない拡張の挙動は変わらない
- 観測用ダッシュボードに、拡張の上書き（`extension_overrides`）を編集する管理画面 **Extensions**（`#/admin/extensions`）を
  追加した（#305）。ロード済みの拡張ごとに、デフォルトのプロンプト（`ui.locale` に合うデフォルト・上書きの有無・実効値）と、
  拡張が同梱した定期タスクの `schedule` / `enabled` を編集できる。API はログイン必須の
  `GET /api/admin/extensions`・`GET /api/admin/extensions/{name}`・`PATCH /api/admin/extensions/{name}/overrides`・
  `POST /api/admin/extensions/{name}/tasks/apply`。保存はリクエスト全体を検証してから 1 回の更新で行い（不正なら何も保存しない）、
  指定したキーだけを書き換える。タスクを保存すると稼働中のスケジューラへ再起動なしで反映し、保存の成否と反映の成否を分けて返す
  （反映に失敗しても成功とは表示せず、再反映できる）。`repository/extension_override_repository.py` に `find_one()` と
  `update_overrides()` を追加した
- `handlers/task_handler.py` の `apply_task_overrides()` にキーワード引数 `strict`（既定 `False`）を追加し、結果
  （`APPLY_APPLIED` / `APPLY_SCHEDULER_NOT_RUNNING` / `APPLY_NOT_FOUND` / `APPLY_FAILED`）を返すようにした。`strict=True` では
  上書きの読み込みに失敗してもジョブをデフォルトへ戻さず、反映中の例外も `APPLY_FAILED` として返す。状態を読む
  `is_scheduler_running()` / `get_applied_schedules()` も追加した
- `services/memory_manager.py` の拡張のデフォルトプロンプトを選ぶ関数を `select_default_prompt()` として公開した
  （旧名 `_select_default_prompt` も残している）

### Changed

- **BREAKING**: `!toolresult` の結果を Discord 以外の配送先（拡張が `result_deliveries()` で登録したもの）へ届けるときは、
  先に会話履歴へ保存してから配送関数を呼ぶようにし、配送関数の型 `DeliveryFn` を
  `Callable[[str], Awaitable[None]]` から `Callable[[str, SavedConversation], Awaitable[None]]` に変えた（#291）。
  2 つ目の引数は保存したエントリの `_id` と `time` で、`list_for_client()` が返す同じ項目の値と一致する。配送関数が例外を
  投げても保存済みの履歴は残す。Discord への配送は従来どおり送信してから保存する。`(text, saved)` の 2 引数で呼べない形の配送関数
  （1 引数のものなど）は、拡張名と `client_type` を示してロード時に失敗する（`*args` や 2 つ目の引数に既定値がある関数は読み込む）。
  `EXTENSION_API_VERSION` は 2 のまま
- `start_dashboard_server()` が省略可能な引数 `tools`（task ツールのレジストリ）を受け取るようにし、`bot.py` が渡すようにした（#305）。
  拡張の名前 `extensions` を予約名（`RESERVED_EXTENSION_NAMES`）に加えた（ダッシュボードの `#/admin/extensions` と衝突するため）
- `handlers/task_handler.py` の `start_scheduler()` を非同期関数にした（#284。起動時に MongoDB の上書きを読むため）。
  呼び出し側は `await` が必要
- 会話履歴の `time` をミリ秒単位に切り捨てて保存するようにした（MongoDB の保存精度と同じ。#288）
- `ConversationRepository.list_for_client()` の並び順を `(time, _id)` の複合キーにし、同じ `time` のドキュメントの順序を
  決定的にした（#288）。あわせて起動時に `conversations` へ `(time, _id)` の複合インデックスを作る

## [0.7.1] - 2026-10-25

### Added

- LLM 呼び出しが一時的に失敗したとき（HTTP `429` / `500` / `502` / `503` / `504`・接続エラー）、同じ具体プロバイダーへ
  同じリクエストを自動で送り直すようにした（#253）。**既定で有効**（2 回まで）で、Chat Completions・Responses API・
  Ollama ネイティブのすべての経路に効く。具体プロバイダーごとに `llm.providers.<キー>.max_retries`（既定 `2`。`0` で従来どおり
  再試行しない）・`retry_backoff_seconds`（既定 `1`。指数バックオフ＋ジッターの基準秒数）・`retry_max_wait_seconds`（既定 `30`。
  1 回の待ちの上限で、`Retry-After` がこれを超えたら再試行せずに失敗させる）・`retry_on_timeout`（既定 `false`。料金の二重計上を
  避けるため、タイムアウトは既定で再試行しない）を書ける。それ以外の `4xx`・応答の解釈失敗・送信前検査の拒否は再試行しない。
  送信前検査は最初の 1 回だけ行う。再試行のたびに WARNING ログを出し、最終的な失敗は従来どおり `LLMError` になる。使用量は
  成功した 1 回分だけを記録する。`type: resolver` に書くと起動時に失敗する。再試行の残りがある試行の HTTP エラーは ERROR では
  なく WARNING で記録する（最後の試行は従来どおり ERROR）
- `send_http_request()` に任意引数 `http_error_log_level`（既定 `logging.ERROR`）を追加した（#253）。HTTP エラーを記録するログ
  レベルを呼び出し側で下げられる

- `type: ollama` のプロバイダーに `llm.providers.<キー>.keep_alive` を追加した（#261）。文字列（`30m` など）か
  整数（秒。`-1` は無期限、`0` は即時アンロード）で、設定するとそのプロバイダーへの呼び出し（tools なしの
  `/api/chat`、tools 付きの `/v1/chat/completions`）のボディのトップレベルに付く。未指定なら送らない。
  `openai_compat` / `resolver` に書いた場合と、文字列・整数以外（`bool` など）の値は起動時に失敗する
- `llm.on_tool_call_limit`（`summarize` / `message`。**既定 `summarize`**）を追加した（#255）。ツール呼び出しの往復が
  上限に達したとき、ツールなしのまとめを返すか（`summarize`）、従来の固定文言だけを返すか（`message`）を選ぶ。
  それ以外の値は起動時に失敗する

### Changed

- ツールが失敗結果（`success: False`）を返したとき、`error` の詳細も LLM への tool メッセージに含めるようにした（#258）。
  これまでは `data` → `memory_entry` しか見なかったため、`tool_error()` に渡したエラー詳細が LLM に届かず
  （`memory_entry` が `None` のツールでは空文字になっていた）、LLM が失敗理由を推測するしかなかった。`memory_entry` と
  `error` が異なれば `"{memory_entry}: {error}"`、同じか `memory_entry` が無ければ `error` だけを載せ、失敗時に `data` が
  あれば次の行に続ける。成功時は変わらない。あわせて、ツールループ（会話・`llm_expert` 共通の `services/tool_loop.py`）で
  失敗結果を受け取ったら、ツール名と `error` を WARNING ログに出す
- ツール呼び出しの往復が上限（`llm.max_tool_call_iterations`・定期タスクの `max_tool_call_iterations`）に達したとき、
  既定では固定文言の代わりに、ツールなしで LLM を 1 回だけ呼んでここまでの結果をまとめさせた本文を返すようにした（#255）。
  指示文で、冒頭での打ち切りの伝達・分かったこと / できたこと / できていないことの区別・未完了を完了と書かないこと・
  続きを依頼できる旨を求め、本文の後ろに固定文言は付けない。META アクションの適用と再認証案内の付け足しは通常の
  最終応答と同じ。まとめは最後のループの具体プロバイダーが書き、`final_reply_provider` があれば指定先が書く（書き直しは
  重ねない。`llm_expert` の中では専門家のプロバイダーのまま）。まとめの呼び出しが失敗した・応答が空なら従来の固定文言を
  返す。共通部品 `services/tool_loop.py` で行うため通常会話と `llm_expert` の両方に効く。上限に達した回は LLM の呼び出しが
  1 回増える。従来の挙動に戻すには `llm.on_tool_call_limit: message` を書く。`run_tool_loop()` に任意引数
  `summarize_with_final_reply_provider` を足し、上限到達時は `ToolLoopResult.content` にまとめが入る（得られなければ None）

- LLM のツール呼び出しループを `services/tool_loop.py` の `run_tool_loop()` に共通化し、通常会話と組み込みツール
  `llm_expert` の両方がこれを使うようにした（#254）。拡張が自前のエージェント的なツールを作るときにも使える。
  これにより `llm_expert` の挙動が会話側に揃う: ツール呼び出しを `finish_reason` ではなく `tool_calls` の有無で
  判定し、引数の JSON が壊れた呼び出しはツール全体を失敗させずにエラー内容を LLM へ返して続ける。上限到達時の
  中断の文言は `ui.locale` のカタログ（`tool.llm_expert.tool_call_limit`）から出す。`needs_auth` での打ち切り・
  固定のプロバイダー・戻り値の形は変わらず、resolver の再判定と `final_reply_provider` による書き直しは引き続き
  会話の経路だけで動く。`build_tool_message_content` の実体は `services/tool_loop.py` へ移した
  （`services/conversation_service.py` からも従来どおり import できる）
- `llm.providers.<キー>.final_reply_provider` の書き直しで、書き直し先にも元のツールループと同じツールを渡すようにした（#259）。
  書き直し先がツールを呼べば実行し、そのまま書き直し先でツールループを続ける（以降は resolver で再判定せず、
  書き直し先の `final_reply_provider` も見ない）。往復回数は元のツールループと通算で `llm.max_tool_call_iterations`
  まで。書き直しの指示文（user メッセージ）は足さなくなり、捨てた最終応答を除いたメッセージ列をそのまま渡す。
  書き直し先がツールを呼ばなければ、従来どおり問い合わせ 1 回で最終応答になる

### Removed

- Ollama の起動確認（WOL）処理と、`llm.providers.<キー>.wakeup_file` / `wol_sleep_seconds` 設定を削除した（#256）。
  `type: ollama` のプロバイダーへ送る前に `/api/version` へ疎通確認を送らなくなり、本来のエンドポイントへの
  1 回だけを送る。ホストの起動が必要なら利用側で用意する。設定に `wakeup_file` / `wol_sleep_seconds` が
  残っていても起動は失敗せず、無視される

## [0.7.0] - 2026-10-18

### Added

- ツールループの最終応答を別プロバイダーで書き直す `llm.providers.<キー>.final_reply_provider` を追加した（#247）。
  具体プロバイダーに書くと、`run_conversation` のツールループでそのプロバイダーが最終応答（tool_calls なし）を
  返したとき、その本文を捨て、指定先の具体プロバイダーへツールなしで 1 回だけ問い合わせた結果を最終応答にする。
  入力は捨てた最終応答を除いたメッセージ列に、口調を揃え事実を変えないよう求める指示を足したもの。書き直し先の
  `final_reply_provider` は見ない（連鎖しない）。台帳に無い名前・resolver 型を指す場合と、resolver 型のエントリに
  書いた場合は起動時に落とす。未設定なら従来どおりで、ツールなしの会話・`llm_expert`・`chat_to_llm` を直接呼ぶ
  経路には効かない。説明は `docs/ja/llm-final-reply.md`
- `send_http_request` にキーワード引数 `allow_redirects`（既定 `True`＝従来どおり追従）を追加した。`False` にするとリダイレクトを
  追従せず、3xx を `aiohttp.ClientResponseError` として送出する（`status` に 3xx、`headers` に `Location`）。
  POST が 301 / 302 / 303 で GET に変わりボディを失ったまま成功扱いになるのを避けたい呼び出し側向け。
  `stream_http_request` は対象外。
- LLM のトークン使用量の記録を追加した（#239）。Chat Completions（tools 付きを含む）・Responses API・
  Ollama ネイティブのどの経路でも、応答の入力・出力・合計トークン数（応答に無ければ不明として残し、推定は
  しない）と生の `usage`（数値だけ）を、プロバイダー名・モデル名・入口・所要時間とともに MongoDB の
  `llm_usage` コレクションへ 1 呼び出し 1 件で記録する。メッセージ本文・プロンプト・ツール結果は記録しない。
  書き込みは非同期で、失敗しても WARNING ログだけで LLM 呼び出しは成功扱いのまま。入口は `contextvars`
  （新設の `lilla_core.core.llm_call_origin`）で渡し、会話（`conversation:<client_type>`）・定期タスク
  （`task:<YAML stem>`。`!runtask` / `POST /api/runtask` を含む）・LLM ツール（`tool:<YAML stem>`）・
  `selftest` / `toolresult` を区別する。公開関数の引数は変えていない。設定は `llm.usage_log`
  （`enabled` 既定 `true` / `retention_days` 既定 90。各記録の `expire_at` に反映し TTL インデックスで消す）。
  具体プロバイダーに任意の単価 `input_price_per_million_tokens` / `output_price_per_million_tokens`
  （100 万トークンあたり。0 以上。resolver 型には書けない）を書くと概算コストも記録・表示する。
  ダッシュボードに Usage 画面（`#/usage`、`GET /api/usage?days=N`）を足し、日別・プロバイダー別・入口別の
  集計を出す。Home には直近 24 時間の合計を一行足した（`GET /api/dashboard/status` の `llm_usage`）。
  説明は `docs/ja/llm-usage.md`
- LLM が自分でスキルを読み込む組み込みツール `llm_load_skill` を追加した（#227）。`${CONFIG_ROOT}/tools/` に
  `type: llm_load_skill` の YAML を置き `tools.sets` に含めた場合だけ使える opt-in で、引数は `name`（必須。
  `!skill` と同じ規則で大文字小文字を区別しない）と `reason`（任意。結果には使わない）。結果は `!skill` と同じ
  「システムからの動作指示」の形式（追加指示なし）で、キャッシュしない。このツールが LLM に渡される会話では、
  有効なスキルの名前と説明の一覧（本文は含めない）をシステムプロンプトへ足す。一覧の上限はツール YAML の
  `max_skills`（既定 50）/ `max_description_chars`（既定 200）/ `max_list_chars`（既定 4000）で変えられ、
  0 以下や数値でない値は起動時に落とす。説明は `docs/ja/skills.md`
- 公式拡張パックにローカルのファイル読み書きの拡張 `lilla_core.extensions.files`（`name = "files"`。
  他の拡張に依存しない）を追加した（#233）。`lilla.yaml` の `extensions.files` にホワイトリストの
  ディレクトリ（`read_only_dirs` / `writable_dirs`。絶対パスの文字列か `{path, name}`。入れ子にすると
  最も深いディレクトリで判定する）と `max_read_chars`（既定 100,000 文字）を書く。ホワイトリストが
  空ならすべて拒否する。LLM ツールは `llm_file_list`（直下の一覧）・`llm_file_read`（UTF-8 テキストの
  読み取り。BOM は除去、`offset` / `limit` で続きを読む、バイナリ・非 UTF-8 は中身を返さない）・
  `llm_file_write`（`create` / `overwrite` / `append`。書き込み可能ディレクトリの配下だけ。UTF-8 として読めないファイルには追記しない）・
  `llm_file_search`（中身のキーワード検索）の 4 つで、YAML は利用者の `${CONFIG_ROOT}/tools` に置く。
  パスは「ディレクトリの名前/相対パス」の形でやりとりし、`..`・絶対パス・シンボリックリンクで外へ出る
  アクセスは実体パスで判定して拒否する。想定外の例外は文字列を LLM へ返さず、エラー通知チャンネルへ
  流す。説明は `docs/ja/files.md`
- 公式拡張パックに Google Drive / Google Sheets の拡張 `lilla_core.extensions.google_drive`
  （`name = "google-drive"`、`requires = ("google-oauth",)`）を追加した（#231）。`LILLA_EXTENSIONS` に
  `google_oauth` より後ろで並べ、`lilla.yaml` の `extensions.google_drive` にアクセスを許すフォルダ ID
  （`read_only_folders` / `writable_folders`。配下すべてが対象で、最も近いフォルダで判定する。
  共有ドライブはドライブ ID を書けば対象になる）を書く。ホワイトリストが空ならすべて拒否する。
  LLM ツールは `llm_google_drive_search_text`（テキストファイルの全文検索）・
  `llm_google_drive_get_text`（本文の取得）・`llm_google_drive_write_text`（新規作成・上書き。
  新規作成では作成先フォルダが必須）・`llm_google_sheets_get_range`（スプレッドシートの範囲の
  読み取り）の 4 つで、YAML は利用者の `${CONFIG_ROOT}/tools` に置く。扱うのは `text/*` の
  ファイルだけで、それ以外とゴミ箱のファイルは存在しないものとして扱う。スコープは
  `drive.readonly` と `spreadsheets.readonly` を基本に、書き込み可能フォルダがあれば
  `write_scope`（`file` 既定で `drive.file`＝この拡張が作ったファイルしか上書きできない /
  `full` で `drive`）に応じて足す（`file` では、この拡張が作っていないフォルダへの新規作成も
  拒否される可能性があり、拒否されたときはその旨のエラーを返す）。設定変更で必要なスコープが増えたら次の呼び出しで再認証を求める。
  本文と Sheets の値は `max_read_chars`（既定 100,000 文字）で切り詰める。説明は `docs/ja/google.md`
- `send_http_request` に生のボディを送る `body`（str / bytes）引数を追加した（#231）。Content-Type は
  `headers` で渡し、`data` / `form_data` より優先する。DEBUG ログには中身を出さず長さだけを出す

- `!` コマンドを Discord 以外のクライアントから実行できるようにした（#229）。トランスポート
  非依存の入口 `lilla_core.handlers.command_handler.dispatch_command(text, ctx)` と、呼び出し元を
  表すコマンドコンテキスト `lilla_core.commands.context.CommandContext`（`reply` / `reply_error` /
  `start_conversation` / `mark_failed`、`client_type` / `author_id` / `is_owner` / `attachments` /
  `discord_message`）を追加した。拡張は `CommandContext` を継承して `deliver_reply` /
  `deliver_error` / `deliver_conversation` を実装し、認証済みの接続についてのみ `is_owner=True` で
  `dispatch_command` を呼ぶ（承認判定は行わず、`is_owner` が `False` なら何も実行しない）。
  戻り値の `CommandResult`（`status` が `ok` / `error`、`replied`、`conversation_started`）で、
  コマンドが何も返信しなかった場合も完了・失敗を判別できる。未知のコマンド・ハンドラ内の例外は
  従来どおり `notify_error` に出て結果が `error` になり、例外の文字列は呼び出し元へ渡さない。
  `tools` / `bot` を省略したときは起動時に `set_command_runtime()` で登録した値を使う
  （`bot.py` がツールのロード直後に登録する）。説明は `docs/ja/commands.md`
- `register_command(name, discord_only=True)` で Discord 専用のコマンドを宣言できるようにした
  （#229。判定は `is_discord_only()`）。Discord 以外から呼ばれると実行せず、
  `command.handler.discord_only` の文言を `reply_error` で返す。`!selftest` は添付付きで結果を
  返すため Discord 専用にした

- 引数なし（空白のみを含む）の `!skill` で、呼び出せるスキルの一覧を返すようにした（#224）。
  LLM は呼ばず、有効なスキルだけを名前の昇順で、説明があれば `` - `名前`: 説明 ``（説明の改行は
  空白に置き換える）、無ければ `` - `名前` `` の行で並べ、見出しと呼び出し方の案内を添えて同じ
  チャンネルへ返信する。0 件なら `command.skill.list_empty` の文言を返す。1 メッセージに収まらない
  一覧は行の境界で 1900 文字以内に分割して続けて送る。これに伴い、以前の使い方案内
  `command.skill.usage` をカタログから削除し、`command.skill.list_header` / `list_footer` /
  `list_empty` を足した

- スキル機能を追加した（#222）。名前付きの再利用プロンプトを MongoDB の `skills` コレクション
  （`name` にユニークインデックス）へ保存し、`!skill <スキル名> [追加指示]` で呼び出す。スキルは
  ユーザーの発言ではなくシステムからの動作指示と分かるラッパー（ja なら
  `[システム指示: スキル「<スキル名>」]`・前置き文・本文・`[/システム指示]`。文言は `ui.locale` の
  カタログ `command.skill.instruction_*` から取る）で囲んで展開され（追加指示は空行を挟んで
  `追加指示: ` のラベル付きで後ろに続き、空なら付けない。#225）、展開形式は
  `services/skills.py` の `format_skill_instruction` 1 か所で組み立てる。#225 より前の
  `---SKILL: <スキル名>---` 〜 `---END_SKILL---` 形式で保存済みの会話履歴は移行しない。展開した内容は
  そのターンの最新の user メッセージとして通常の会話と同じ流れ（履歴保存・入力中表示・分割送信・
  同じチャンネルの返答中タスクのキャンセル）で LLM へ渡り、展開後の内容が会話履歴に残る
  （システムプロンプトには入れない）。スキル名は半角英数字・`_`・`-` のみの 64 文字以内で、大文字
  小文字を区別せず小文字に正規化して照合する。存在しない・無効なスキルは LLM を呼ばずに元の
  チャンネルへエラーを返す。オーナー以外からの `!skill` は他のコマンドと同じく承認フローの対象。
  観測用ダッシュボードに組み込みの **Skills** 画面（`#/skills`。`GET` / `POST /api/skills`、
  `PATCH` / `DELETE /api/skills/{id}`）を足し、一覧・追加・編集・削除・有効 / 無効の切り替えが
  できる（規則に合わない名前は 400、重複は 409）。これに伴い `skills` を拡張の予約名
  （`RESERVED_EXTENSION_NAMES`）に加えたため、`name = "skills"` の拡張はロード時に失敗する

- `llm.response_prefix_strip_patterns`（正規表現のリスト）を追加した（#217）。Discord の通常会話で
  LLM 応答を分割した各ブロックの先頭から、書いた順にパターンを除去する（先頭にだけマッチさせるため
  `^` は不要。文中・末尾の一致は残す。除去して空になったブロックは送らない）。省略時の既定は従来の
  英語月名形式 `[Apr 28 11:22]` に加えて `[HH:MM]` 形式で、モデルが自発的に付けた `[19:14] ` のような
  prefix も消えるようになった。空リストなら除去しない。不正な正規表現は起動時に失敗する

- PR がマージされたとき、外部の Webhook へ要点を JSON で POST する GitHub Actions workflow
  `notify-grok-bot-merged.yml` を追加した（#213）。対象は `develop` 向け（主）と `main` 向けの
  マージで、マージされずに閉じた PR・fork からの PR・`release-prep` PR・`develop` ↔ `main` の
  同期 / リリース PR（リリース通知は `release.yml` が担当）は通知しない。送り先と認証は
  レビュー用・リリース用とは別の Secrets `GROK_BOT_CORE_MERGED_WEBHOOK_URL` /
  `GROK_BOT_CORE_MERGED_WEBHOOK_AUTHORIZATION` で、どちらか一方でも未設定なら警告を出して
  スキップする（ジョブは失敗しない）。送信の失敗はジョブを失敗させる。payload は
  `action`（`"merged"` 固定）/ `owner` / `repo` / `repository` / `pr_number` / `title` / `url` /
  `base` / `head` / `author` / `merged_by` / `merged_at` / `merge_commit_sha` / `labels`（ラベル名の
  配列）/ `body`（無ければ空文字。4000 文字で切り詰め）/ `body_truncated`（切り詰めたら `true`）

- 具体プロバイダー（`ollama` / `openai_compat`）のエントリに `timeout_seconds`（LLM の応答を待つ上限の
  秒数。既定 300 秒で、これまでの固定値と同じ）を書けるようにした（#238）。これまで resolver だけが
  読んでいた項目で、resolver の既定は従来どおり 10 秒。0 以下はどの型でも起動時に落ちる

### Changed

- **BREAKING**: `google-calendar` 拡張の LLM ツールを、提供元を接頭辞に含む名前へ改名した（#242）。
  ツール名（YAML の `type:`・`tools.sets` に書く名前）は `llm_calendar_get` → `llm_google_calendar_get`、
  `llm_calendar_create` → `llm_google_calendar_create`、LLM に渡す関数名は `get_calendar_events` →
  `google_calendar_get_events`、`create_calendar_event` → `google_calendar_create_event`。旧名の互換
  エイリアスは無く、旧名の `type:` は未知のツールとして扱われる。`${CONFIG_ROOT}/tools/` の YAML の
  ファイル名と `type:`、`lilla.yaml` の `tools.sets` を書き換えること。`Extension` 契約の変更ではないため
  `EXTENSION_API_VERSION` は上げていない

- 拡張の `name` の予約名（`RESERVED_EXTENSION_NAMES`）に `usage` を足した（#239）。ダッシュボードの
  組み込み画面 Usage（`#/usage`）と経路が重なるため。`name = "usage"` の拡張はロード時に落ちる

- `api/llm_client.py` の LLM 送信経路をプロバイダーアダプターに統一した（#238）。Ollama ネイティブ
  （`/api/chat`）・Chat Completions・Responses API をそれぞれアダプター（リクエストの組み立てと応答の
  解釈）にし、送信前検査 → Ollama の WOL → HTTP 送信 → 例外ラップは共通の送信関数 1 か所で行う。
  `type` からアダプターへの対応表も 1 か所にまとめた。`chat_to_llm` / `chat_to_llm_with_tools` /
  `chat_to_llm_responses` のシグネチャと戻り値の形、送るリクエストの内容は変えていない

- **BREAKING**: コマンドハンドラの第 1 引数を Discord のメッセージからコマンドコンテキスト
  （`CommandContext`）に変え、シグネチャを `(ctx, arg, tools, bot)` にした（#229）。拡張が
  `command_packages()` などで登録したコマンドも書き換えが必要で、返信は `message.reply` ではなく
  `ctx.reply` / `ctx.reply_error`、添付は `ctx.attachments` を使う。ボタン付きメッセージの書き換え
  など Discord のメッセージそのものが要るコマンドは `discord_only=True` で登録して
  `ctx.discord_message` を使う。`Extension` のメソッドではないため `EXTENSION_API_VERSION` は
  上げていない。Discord での各コマンドの返信先・承認フロー・`notify_error` への出力は変わらない
  - `handle_command(message, content, tools, bot)` は Discord 用のコンテキストを組み立てて
    `dispatch_command` を呼ぶ薄いラッパーになり、`CommandResult` を返す。`content` が `!` で
    始まらないと `ValueError` になる（以前は先頭 1 文字を捨てて未知のコマンドとして扱っていた）
  - `!model` の未定義名、`!skill` の存在しない・無効なスキル、`!` だけの入力は `ctx.reply_error`
    で返す（Discord では従来どおり元メッセージへの返信）
  - `!skill` は展開した内容を `ctx.start_conversation` へ渡す（Discord では従来どおり
    `message_handler.start_conversation` の会話フロー）。スキル一覧の分割送信は Discord 用の
    コンテキストが行う（1 通目は返信、2 通目以降は同じチャンネルへ送信。従来と同じ）
  - `!runtask` / `!mongodata` / `!toolresult` の、`notify_error` だけで報告していた入力エラー
    （`!toolresult` の correlation_id なし・依頼が見つからない場合を含む）は、Discord では
    従来どおり `notify_error` のみで、結果を `error` にする
  - `commands.runtask.run_task` は実行できたら `True`、ツールが見つからない・手動実行に
    非対応・実行中の例外（`notify_error` 済み）なら `False` を返すようにした

- LLM へ渡す会話履歴が `memory.max_history_turns` の件数制限に掛かったとき、切り出し位置を
  「時の境界」（`ui.timezone` の HH:00）に揃えるようにした（#219）。直近 `max_history_turns` 件の
  うち最も古い発言が属する時の開始で切り、その時刻以降の発言は件数制限で切られていたものも含めて
  すべて渡す。これにより同じ時の中では新しい発言が来ても履歴の先頭が動かず、LLM の前綴キャッシュが
  効きやすくなる（時刻表示が時単位でマスクされているのと揃えた）。そのため返す件数は
  `max_history_turns` を超えることがあり、`max_history_turns` は上限ではなく「最低でもこの件数まで
  さかのぼる」目安になる（絶対上限は設けない）。件数制限が効かない場合と `max_history_turns` が 0 以下の
  場合は従来と同じ結果になる。`memory.history_days` の日数制限（日数制限で落ちた発言は時の境界の
  基準にも使わない）とタイムスタンプの付与は変わらない

- `google-calendar` 拡張の LLM ツール `llm_calendar_get` / `llm_calendar_create` の戻り値（`data`）を、
  予定ごとに `calendar`（取得元・作成先の `friendly_name`。`calendars` が空の後方互換モードでは
  `calendar_1` などの汎用名）・`summary`・`start`・`end`（文字列。終日の `end` は最終日を含む日付）・
  `all_day` と、値があるときだけ `status`・`location`・`description` に絞った（#236）。
  `organizer` / `creator` / `attendees` / `htmlLink` / `iCalUID` / `id` などそれ以外の項目は返さない。
  `primary` カレンダーの予定に入っている本人のメールアドレスが LLM へ渡り、送信ブロックリストで
  会話が止まっていたため。作成ツールの `memory_entry` にも `htmlLink` を載せない。説明は `docs/ja/google.md`
  - **BREAKING**: `GoogleCalendarClient.get_events()` の戻り値を、予定の dict のリストから
    （取得元カレンダー ID, 予定）の組 `CalendarEvent`（`calendar_id` / `event`）のリストに変えた。
    このメソッドを直接呼んでいる拡張は書き換えが必要。`Extension` 契約の変更ではないため
    `EXTENSION_API_VERSION` は上げていない

## [0.6.0] - 2026-10-10

### Added

- `llm.providers` の具体プロバイダー（`ollama` / `openai_compat`）に任意の `prompt` を追加した
  （#209）。値は `prompt.system` と同じ source spec（`file:` / `dir:`、`${config_root}` 展開、
  相対パスは `CONFIG_ROOT` 基準）で、そのプロバイダーへ実際に送る回だけ、システムプロンプトの
  末尾（`client_type` の追記のあと）へ空行区切りで足す。`chat_to_llm` / `chat_to_llm_with_tools` /
  `chat_to_llm_responses` の中で、送る具体プロバイダーが決まってから呼び出しのたびにディスクから
  読むため、`run_conversation` のツールループで resolver がプロバイダーを替えた呼び出しや、
  resolver 名の直呼びで `fallback` に落ちた回も、実際に送るキーの追記になる。`file:` / `dir:` で
  始まらない値と空の指定は起動時に落とす。`type: resolver` のエントリに書いた `prompt` は
  起動を落とさずに無視する

- `type: resolver` の展開を、`run_conversation` のツールループ内で LLM を呼ぶたびに
  （最初の呼び出しを含む）やり直すようにした（#207）。`LlmResolveContext` に、その回しで
  既に呼んだツール名（出現順・重複あり。引数や結果は載せない）の `called_tool_names` と、
  前回選んだ具体プロバイダー名の `previous_provider`（最初は `None`）を足した。同じ
  プロバイダーを続けるにはスクリプトが `previous_provider` を返す（`None` は従来どおり
  `fallback`）。これまで 1 回目の判定だけで足りていたスクリプトもそのまま動くが、ツールを
  呼んだ回しでは複数回呼ばれるため、判定モデルを呼ぶような重いスクリプトは
  `previous_provider` があれば前回の名前を返すようにするとよい。具体プロバイダーのキー
  （明示の `llm_name` や `!model` での固定）と、`chat_to_llm` を直接呼ぶ経路は従来どおり
  スクリプトを呼ばない

- `llm.send_blocklist_path`（任意）を追加した（#204）。JSON の文字列配列ファイルの絶対パスを
  書くと、`chat_to_llm` / `chat_to_llm_with_tools` / `chat_to_llm_responses` が送る直前に
  リクエストボディ内の文字列（ヘッダーと画像の data URL は除く）を NFKC 正規化・大文字小文字を
  無視して調べ、リストの語（部分一致）を含む回は送信せず `LlmSendBlockedError`
  （`LLMError` の派生）を送出する。一致した語・本文はログにも例外にも出さない。Discord の
  通常会話では止めた回のユーザー発言を会話履歴から取り除き、次の会話まで止め続けないようにする。リストは
  起動時に一度だけ読み、読めない・形式が不正な場合は起動を止める
  （`LlmSendGuardUnavailableError`）。相対パス・`file:` / `dir:`・`${config_root}` は
  起動時に拒否する。未設定なら従来どおり送る

- MongoDB に書くログで、例外付きのレコード（`logger.exception` / `exc_info=True`）は
  traceback を新しい `exception` フィールドに保存するようにした（#202）。`message` は従来と
  同じで、例外なしのログの文書は変わらない。長い traceback は末尾（例外の種類とメッセージ）を
  残して `MAX_EXCEPTION_TEXT_CHARS`（8000 文字）に切り詰める

- `lilla_core.handlers.http_server` の `LLM_TOOLS_KEY` を、拡張が `http_routes()` で
  載せたハンドラから LLM ツールレジストリを読むための公開名にした（#197）。
  `request.app[LLM_TOOLS_KEY]` で読める（文字列 `"llm_tools"` では読めない）。
  `TOOLS_KEY` / `BOT_KEY` / `ROUTE_AUTH_KEY` は従来どおり非公開
- 観測用ダッシュボードの Home に、生存確認（ダッシュボードの応答と MongoDB への ping。
  LLM は呼ばない）と直近 24 時間の `ERROR` / `WARNING` 件数を表示するようにした（#185）。
  取得元はログイン必須の `GET /api/dashboard/status` で、ログの本文は返さない。
  MongoDB に届かなくても Home は落ちず、該当の項目だけが失敗表示になる
- `task_scheduled_llm` の YAML に任意キー `max_tool_call_iterations` を追加した（#184）。
  そのタスクだけツール呼び出しの往復上限を上書きできる（正の整数。省略時は従来どおり
  `llm.max_tool_call_iterations`）。整数以外・bool・1 未満は起動時に失敗する
- `run_conversation` に任意引数 `max_tool_call_iterations` を追加した。`None`（既定）なら
  従来どおり `llm.max_tool_call_iterations` を使う

### Changed

- **BREAKING**: `run_conversation` の `tool_call_notifier` は、整形済みの文字列ではなく
  `(tool_name, depth)` を受け取るコールバック（`Callable[[str, int], Awaitable[None]]`）に
  なった（#200）。depth は直接呼び出しが 0 で、ネストするたびに 1 増える。あわせて
  `client_type` が `discord` 以外でも、notifier を渡せばツール呼び出しが通知されるように
  した（渡さなければ従来どおり通知しない）。Discord の `-# 🔧 {tool_name}` 行とネスト時の
  インデントは Discord 側（`handlers/message_handler.py` の `format_tool_call_line`）で
  組み立てるため、Discord の表示は変わらない
- **BREAKING**: 引数なしの `!model` は上書きを解除しなくなった（#186）。状態を変えずに、
  `llm.providers` に定義済みのプロバイダー一覧と今有効なモデル（上書きが無ければ
  `llm.default`）を返す。上書きの解除は `!model reset` で行い、解除後は従来どおり
  `llm.default` に戻る
  - `reset` は予約語になり、`llm.providers` のキーに使うと起動時に失敗する
  - 未定義の名前を指定したときに状態を変えず一覧を返す挙動・切り替えが効く範囲は変わらない
- **BREAKING**: 通常会話で LLM に見せるツールの許可リストを、名前付きツールセット
  `tools.sets` の `main` セットに置き換えた（#189）。`tools.main_available_tools` は廃止し、
  残っていると起動時に失敗する。中身を `tools.sets.main` へ移すこと
  - `main` が未設定（`tools.sets` が無い・`sets.main` が無い・`main: []`）なら、通常会話は
    **ツールなし** になった（以前の `main_available_tools` 未設定はロード済みの全ツールだった）。
    `$main` の展開結果も空になる。通常会話でツールを使うには `tools.sets.main` に stem を並べること
  - `main` 以外のセット名は自由（半角英数字と `-` `_` のみ。大文字小文字は区別）。
    空文字や `$` などを含む名前は起動時に失敗する
  - セットの要素はツール YAML の stem か、別セットへの `$` + セット名の参照。スケジュール LLM や
    `llm_expert` の `available_tools` からも `$main` と同じ形で `$health` のように参照できる
  - 展開は出現順・重複は先勝ち（LLM に渡す並びは従来どおりロード順）。参照の循環・未知のセット名・
    ロード済みでないツール名は、どこからも参照されていないセットも含めて起動時に失敗する
    （`lilla_core.loaders.llm_tool_loader.validate_tool_sets()`）
  - 利用側アプリケーションは `config.example/lilla.yaml` の `tools:` 節も更新すること

- MongoDB の非同期ドライバーを deprecated になった Motor から PyMongo Async
  （`pymongo.AsyncMongoClient`）へ移行した（#3）。依存は `motor==3.7.0` を外して
  `pymongo==4.18.2` に固定した。利用側アプリケーションも `motor` を外し、同じ `pymongo` の版に揃えること
  - クライアントの共通ファクトリ `lilla_core.repository.motor_client.create_motor_client` を
    `lilla_core.repository.mongo_client.create_mongo_client` に改名した。旧名の別名は残さないため、
    旧名を import している拡張・ホストは新名へ書き換えること。戻り値は `AsyncMongoClient`
    （`tz_aware=True`・プロセス内で 1 インスタンス共有は従来どおり）
  - 戻り値のコレクションを直接使う側は、`aggregate()` が Motor と違ってコルーチンになった点に
    注意すること（`cursor = await collection.aggregate(pipeline)`）。それ以外の
    `find` / `to_list` / `insert_one` / `update_one` / `find_one_and_update` などは書き方を変えずに使える
  - クライアントはスレッドセーフではなく、最初に使ったイベントループに結び付く。
    別スレッドへ渡さないこと
  - `config.example/logging.yaml` から `motor` ロガーの設定を外した（手元の `logging.yaml` に
    残っていても害は無い）
- 依存を更新した（`==` 固定は維持。Motor は据え置き）: aiohttp 3.11.14 → 3.14.3、
  discord.py 2.4.0 → 2.7.1、pydantic 2.11.1 → 2.13.5、pydantic-settings 2.8.1 → 2.15.0、
  tiktoken 0.9.0 → 0.14.0。利用側アプリケーションも同じ版に揃えること
- プロキシ認証を aiohttp 3.14 で非推奨になった `proxy_auth` / `BasicAuth` から、
  `Proxy-Authorization` ヘッダー（`aiohttp.encode_basic_auth(..., encoding="latin-1")`）を
  `proxy_headers` へ渡す形に変えた（`core/http_util.py`・`services/attachment_download.py`）。
  `services/attachment_download.py` の `resolve_proxy_settings()` の 2 番目の戻り値と
  `download_attachment_bytes()` の 3 番目の引数が `aiohttp.BasicAuth | None` から
  `dict[str, str] | None`（`proxy_headers`）に変わった。なお `bot.http.proxy_auth` は
  discord.py 2.7.1 が `BasicAuth` を要求するためそのまま
- 外部エージェントが結果を「FrontMatter だけ」と「本文なしのテキスト添付だけ」の 2 通に
  分けて送ってきた場合も `!toolresult` の承認フローへ載せるようにした（#187）。添付だけの
  メッセージを受けたときだけ同じチャンネルの直前 1 件を見て、同じ送信者の FrontMatter だけの
  メッセージ（UUID の `correlation_id`・本文も添付も無い）で、その ID が pending として実在する
  ときに限り添付の中身を BODY にする。待ち状態は持たず、条件を満たさない添付つきメッセージは無視する
  - FrontMatter だけ（本文も添付も無い）のメッセージは、`BODY未検出` のエラー通知を出さず何もしなくなった
  - 1 通の中に FrontMatter（または `!toolresult`）と添付がある場合、本文がある場合は従来どおり
  - `commands/attachment_body.py` の `_is_textual_attachment` / `_get_attachments` を
    `is_textual_attachment` / `get_attachments` として公開した

## [0.5.2] - 2026-10-03

### Added

- 共有 HTTP サーバー向け Bearer トークンの発行 CLI `python -m lilla_core.scripts.issue_client_token`
  を追加した（#176）。パッケージに同梱されるため `pip install` だけで使える。発行対象名
  （`--label`）の既定は `client_token_repository.DEFAULT_LABEL`（`default`）で、同じ label の
  既存トークンは上書き確認（`-y` で省略）のうえ置き換える（1 label = 1 token）。平文は実行時に
  一度だけ表示し、DB にはハッシュだけを保存する。詳細は `docs/ja/http-server.md`
  - ホストが別の label（例: `lilla-client`）で発行済みの環境は、`--label` で同じ名前を指定するか
    `default` で再発行して利用側の設定を揃える

- 共有 HTTP サーバーに `!selftest` 相当の診断 API `GET /api/selftest` を追加した（#168）。
  Bearer 必須で、`?full=true`（値なしの `?full` も同じ）を付けると LLM 疎通確認も行う
  （LLM API の課金が 1 往復分発生する）。本文は `{"ok", "mode", "summary", "checks"}` の
  JSON で、`summary` が Discord 本文の要約・`checks`（`name` / `ok` / `detail` /
  `elapsed_ms`）が添付ファイルの詳細に相当する。全チェック成功で 200、1 件でも失敗すれば 503
  - 実行するチェックの組み合わせは `services/system_checks.py` の新しい
    `run_selftest_checks(tools, full_mode)` に 1 か所だけ持ち、`!selftest` と共有する
    （Discord と HTTP で結果が食い違わない）
  - 公開の `GET /` は生存確認のまま変えていない（MongoDB 疎通だけを見て `{"status": ...}`
    のみ返す）。診断の詳細を返すのは認証の内側のこのエンドポイントだけ
  - 詳細は `docs/ja/http-server.md`

- 機械向けクライアントの共有 HTTP サーバー（`handlers/http_server.py`）を追加した（#172）。
  `bot.py` の `main()` が拡張の `setup()`・ダッシュボードのあとに起こし、Discord から
  抜けるときに止める。ダッシュボードとは別ポート・別認証で、設定は新しいコア確定の
  `http:` 節（`host` 既定 `0.0.0.0` / `port` 既定 `8080` / `cors_allowed_origins` 既定は空）。
  節を省略しても起動するため、**既存の構成でも 8080 番ポートを新たに listen する**
  （使っているポートと重なる場合は `http.port` を変える）
  - コアのエンドポイントは `GET /`（生存確認。公開）・`POST /api/tools/call`（LLM ツールの
    直接呼び出し）・`POST /api/runtask`（task ツールの手動実行）の 3 本。後ろ 2 本は Bearer 必須
  - 認証は既定拒否の Bearer トークン。トークンは新しい `repository/client_token_repository.py`
    が `client_tokens` コレクションに SHA-256 ハッシュだけを保持し（期限なし・同じ label の
    再発行で置き換え）、照合は `verify_client_token()`。発行の CLI はホスト側で用意する
  - 拡張は新しいメソッド `Extension.http_routes()` で `HttpRoute(method, path, handler, auth)`
    を申告してルートを足せる。パスの接頭辞に制約は無く、`auth` は `bearer`（既定）/
    `public` / `deferred`（ハンドラ側で別方式の認証）。コアのルートや他の拡張とメソッド・
    パスが重なるとロード時に失敗する。メソッドの追加なので `EXTENSION_API_VERSION` は据え置き
  - 詳細は `docs/ja/http-server.md`

- 専門家サブエージェントへ委譲する LLM ツール `llm_expert` をコア組み込みツール
  （`lilla_core/builtin_tools/llm_expert.py`）として追加した（#163）。lilla-agent の
  `tools/experts/llm_expert.py` から移したもので、`SCHEMA` / `execute` の契約は変えていない。
  YAML（`prompt` / `llm_provider` / `available_tools` / `api` / `grok_tools`）は従来どおり
  `${CONFIG_ROOT}/tools` に置き、`type: llm_expert`（ファイル名）と書く。ホストや拡張に同名の
  `llm_expert.py` があればそちらが優先される。詳細は `docs/ja/tools.md`

### Changed

- コア組み込みツール（`lilla_core/builtin_tools`）を**常に最後のツール探索ルート**として
  足した（#161）。ツール YAML の `type` にファイル名（`type: task_scheduled_llm` など）を
  書けるようになり、文書もそちらを正の書き方にした。従来の import パス形式
  （`type: lilla_core.builtin_tools.task_scheduled_llm`）も引き続き使えるため、既存の YAML は
  そのまま動く。探索ルートに入るだけでは有効にならず、`${CONFIG_ROOT}/tools/` に YAML を
  置いたときだけロードする opt-in は変わらない。同名ファイルの扱いは、ホストや拡張に同名が
  あればそちらが勝ち（組み込みは常に負ける側で、起動は止まらない）、組み込み以外どうしの
  同名は従来どおり起動時に失敗する
- 依存の版上げ（第1弾・パッチ／小幅）。pyyaml 6.0.3、python-dotenv 1.2.3、apscheduler 3.11.3、
  開発依存の pytest 9.1.1、pytest-asyncio 1.4.0 へ更新した（`==` 固定は維持）（#167）

### Fixed

- `type: task_scheduled_llm` で `available_tools` キーが無いときに起動が落ちていたのを修正し、
  省略時はツールなしとしてロードするようにした（#170）。`available_tools: []` は従来どおり
  ツールなしで、キーがあり値が不正なときは引き続き起動時に失敗する

### Added

- スケジュール実行で LLM に処理を委譲する組み込みタスクツール
  `lilla_core.builtin_tools.task_scheduled_llm` を足した（#157）。既定では読み込まれず、
  `${CONFIG_ROOT}/tools/task_*.yaml` に `type` を書いたときだけ opt-in で有効になる。
  YAML から `schedule`（cron）・`target`（通知先。`{DISCORD_MY_USER_ID}` は
  `discord.my_user_id` に置換）・`llm_provider`（必須）・`prompt`（必須。`file:` / `dir:` の
  source spec）・`available_tools`（必須。この実行で LLM に見せるツールの許可リスト。#159）を
  読み、`client_type="task"` で 1 往復させたうえで、返答が
  `NO_NOTIFICATION`（`*` で囲んだ形も含む）または空なら会話履歴にも残さず Discord へも
  送らない。それ以外の返答はアシスタント発言として会話履歴へ追記して `target` へ送る。
  プロンプト中の `{{now}}` は `ui.timezone` で解決した実行時刻に置き換わる。
  詳細は `docs/ja/scheduled-llm.md`（英訳 `docs/en/scheduled-llm.md`）
  - `available_tools` はキーが無ければ起動時に失敗し、`main_available_tools` を継承しない。
    空リストはツールなし、`$main` はその位置で `tools.main_available_tools` の中身（未設定なら
    ロード済みの LLM ツールすべて）に展開され、並べた stem と合わせて許可リストになる。
    ロード済みでない stem・`$main` 以外のトークンは起動時に失敗する。実際に渡すのはそのうち
    `supported_client_type` が `task` / `all` のツールだけで、`supported_client_type: task` の
    ツールをこのリストにだけ書けば、それを並べたタスクにだけ見せられる
- ツールの許可リストを展開する `lilla_core.loaders.llm_tool_loader.resolve_available_tools()`
  を足した（#159）。YAML stem と `$main` の並びを受け取り、`build_tools_param` の
  `allowed_names` に渡せる stem のリストを返す（`supported_client_type` ではここで絞らない）
- `run_conversation()` に `allowed_tool_names` 引数を足した（#159）。その回だけ LLM に見せる
  ツールの許可リストで、省略（`None`）時は従来どおり `tools.main_available_tools`、空リストなら
  ツールを渡さない
- `LILLA_EXTENSIONS` で公式拡張パックをモジュール名だけの短縮記法で指定できるようにした
  （#153）。例えば `google_oauth` は `lilla_core.extensions.google_oauth` と同じ意味になる。
  `.` を含まない項目がそのまま import できないときだけ `lilla_core.extensions.` を補って
  もう一度だけ import を試み、フォールバック対象は「その名前自体が見つからない」
  `ModuleNotFoundError` に限る（同名モジュールが見つかったうえで初期化に失敗した場合は
  公式へ逃げずその場で失敗する）。`.` を含むパス（第三者パックや、すでにフルパスで書いた
  公式拡張）はそのままのパスとして扱われ、フォールバックの対象にならない

## [0.5.1] - 2026-09-27

### Added

- 任意の判定ヘルパー `lilla_core.tool_support.jev` を足した（#134）。`ask_jev(state, questions)`
  が TypeSafe の System One モデル（Jev）へ POST を 1 本送り、Choice / Score / Noul の答えを
  型つき（`ChoiceAnswer` / `ScoreAnswer` / `NoulAnswer`）で返す。コアのどこからも import せず、
  TypeSafe SDK などの新しい依存も足していない。API キーは引数か環境変数 `TYPESAFE_API_KEY`、
  エンドポイント（既定 `https://api.typesafe.ai/v1/systemone`）とモデル（既定 `jev-latest`）は
  引数で上書きできる。キー欠落・HTTP 失敗・タイムアウト・応答破損は `JevError` の派生で投げる。
  詳細は `docs/ja/jev.md`（英訳 `docs/en/jev.md`）

- `llm.providers` に `type: resolver` を足し、回しごとに具体プロバイダーをホストの
  スクリプトで選べるようにした（#132）。キーの決め方（呼び出し側の `llm_name` →
  `!model` → `llm.default`）は変えず、決まったキーが resolver 型のときだけ
  `run_conversation` がスクリプトの `resolve(ctx)`（`LlmResolveContext`。`client_type` /
  チャンネル / 直近発話の要約 / `has_image` など）を呼んで展開する
  - 項目は `script`（`CONFIG_ROOT` 配下の `.py`。必須）・`fallback`（具体プロバイダー名。
    必須）・`timeout_seconds`（任意。既定 10 秒）。`None`・未知名・別の resolver 名・
    例外・タイムアウトは警告ログを出して `fallback` に落ち、会話は止まらない（深さ 1）
  - `script` が `CONFIG_ROOT` の外・ファイル不在・`resolve` 不在、`fallback` が台帳に
    無い / resolver 型、は起動時に失敗する
  - `run_conversation` を通らず `chat_to_llm` などへ resolver 名が直接渡った場合は、
    スクリプトを呼ばずに `fallback` を使う
  - コピーして使えるテンプレを `lilla_core/templates/llm_resolver.py` に同梱した。
    詳細は `docs/ja/llm-resolver.md`（英訳 `docs/en/llm-resolver.md`）

- 公式拡張パックの第 1 段として、Google OAuth2 と Google Calendar の拡張をコアに同梱した
  （#126）。ソースは `lilla_core/extensions/` 下で、`LILLA_EXTENSIONS` に import パス
  （`lilla_core.extensions.google_oauth` / `lilla_core.extensions.google_calendar`）を
  並べたときだけ読み込まれる。未指定なら今までどおりコア単体で起動する（別パッケージや
  extras にはしていない）
  - `google-oauth`: YAML の `extensions.google_oauth`（`client_id` / `redirect_uri`）と
    `GOOGLE_CLIENT_SECRET`（`cfg.env.google_client_secret`）を申告し、認可コードの戻り先
    `GET /oauth/google-oauth/callback` をダッシュボードの公開ルートとして載せる。
    他の Google API 拡張が継承する `GoogleOAuthClient`
    （`lilla_core.extensions.google_oauth.client`）を提供し、サブクラスは
    `CREDENTIAL_TYPE` と `SCOPES` だけを持てばよい。Calendar を載せなくても単独で使える
  - `google-calendar`（`requires = ("google-oauth",)`）: YAML の
    `extensions.google_calendar.calendars` と、LLM ツール `llm_calendar_get` /
    `llm_calendar_create`（YAML は利用者の `${CONFIG_ROOT}/tools` に置く）。タイムゾーンは
    `ui.timezone` を使い、独自の TZ 設定は持たない
  - コールバックは `state` を保存済みの値との完全一致だけで検証し、credential_type を
    固定の一覧で絞らない（`GoogleOAuthClient` を継承する任意の拡張の種別を受け付ける）
  - 詳細は `docs/ja/google.md`（英訳 `docs/en/google.md`）

### Changed

- MongoDB ログハンドラの書き込みをイベントループから外した（#2）。`setup_logging()` が
  `logging.yaml` の `mongodb` ハンドラを `QueueHandler` + `QueueListener` 経由に付け替え、
  `insert_one` は別スレッドで行う（ロガーに付くのは `QueueHandler`。`logging.yaml` の書き方は
  変わらない）。ログ文書の形・レベル別 TTL は従来どおり
- `mongodb` ハンドラがあるとき、起動時に MongoDB へ届かなければ約 5 秒
  （`serverSelectionTimeoutMS=5000`）で起動を失敗させるようにした（従来は pymongo 既定の
  約 30 秒待ってから落ちていた）。`mongodb` ハンドラが無ければ従来どおり接続しない
- `llm.providers` の `url` / `model` は `ollama` / `openai_compat` のときだけ必須になった
  （resolver 型では書けない）。具体プロバイダーに `script` / `fallback` を書くと起動時に
  失敗する（#132）
- `README.md` / `README.ja.md` を「何か・インストール・最低限の起動・拡張の紹介・ドキュメント
  目次へのリンク」までに短くし、登録チャンネル・部屋のノート・部屋名検索・タイムゾーン・
  観測用ダッシュボード・Discord ボットの設定・ツール契約・拡張 API などの詳細を `docs/ja/`
  （正）と `docs/en/`（英訳）へ移した（#121）。目次は `docs/ja/README.md` /
  `docs/en/README.md`。PyPI 上でもリンクが切れないよう、README からのリンクは GitHub の
  絶対 URL にした
- Message Content Intent が未有効のときの ERROR ログが案内する先を、README の節から
  `docs/en/discord-bot-setup.md` の URL に変えた

### Fixed

- 承認後に実行したコマンド（`!model` / `!cleardirty` / `!enable_tools` / `!disable_tools` など）の
  完了メッセージが、元の依頼チャンネルではなく承認チャンネルに付いていたのを直した（#5）。
  `ApprovedMessage.reply` が承認依頼メッセージへ委譲していたため、差し替えた `channel` が
  discord.py の `Message.reply()` に使われていなかった。自前の `reply` を持たせ、`custom_id` から
  解決した元チャンネルへ `send` する（解決できないときは従来どおり承認チャンネルへ落とす）。
  送信は元メッセージへの参照付き返信にしないので、相手 bot が「自分への返信」と見なして
  再応答することもない。実行内容の信頼境界は変わらず、元メッセージの再取得もしない

### Security

- 観測用ダッシュボードの初期設定（`POST /api/setup`）に一度きりのセットアップトークンを
  必須にした（#125）。管理パスワードが未登録のあいだ、起動時に推測できないトークンを生成して
  起動ログへ WARNING で一度だけ出し、ボディの `setup_token` がそれと一致したときだけ登録を
  受け付ける（不足・不一致は 403 でパスワードを作らない。ヘッダでの代替は無い）。初期設定画面
  にトークンの入力欄を足した。トークンは画面の HTML にも認証前の API 応答にも載せないので、
  ポートに先着しただけでは管理者パスワードを決められない（ログを読める人は決められる）。
  登録に成功したらトークンは捨て、未登録のまま再起動すると新しいトークンになる。既に
  パスワードを登録済みのデプロイは動作が変わらない

## [0.5.0] - 2026-09-25

### Added

- 観測用ダッシュボードの HTTP サーバーをコアが起動するようになった
  （`handlers/dashboard_server.py`）。`bot.py` の `main()` が拡張の `setup()` を
  await したあと、Discord へ接続する前に起こす（申告の集約が `load_extensions()` で
  済んでいること・拡張の起動が失敗したら観測窓も開かないこと、の 2 つが理由）。
  提供するのは初期設定 / ログイン / セッション Cookie による認証と、会話履歴・
  ユーザーメモ・ログの API、拡張のページを並べる `GET /api/dashboard/nav`、および
  #105 で入った拡張の申告の配線（`/static/ext/{name}/`（認証不要）・`/api/{name}`
  （Cookie 必須）・`/oauth/{name}`（認証の外側））。SPA（Alpine.js・ハッシュ
  ルーティング・拡張ページの `import()` + `mount()` / `unmount()`）は
  `src/lilla_core/dashboard/` にパッケージ同梱し、`locales/` と同じく wheel へ入る。
  拡張が 0 個でも組み込み 4 画面（Home / Conversations / Memos / Logs）で起動する
  （`Extension` の契約は変えていないので `EXTENSION_API_VERSION` は 1 のまま）
- コア確定の YAML セクション `dashboard:` を追加（`DashboardConfig`）。`host`
  （既定 `0.0.0.0`）・`port`（既定 `8765`）・`cookie_secure`（既定 `true`）の 3 つで、
  全項目に既定があるため `lilla.yaml` に節そのものが無くても起動する。
  **このポートは管理画面を開く。** パスワード未登録の間は `POST /api/setup` に
  先に到達した者が管理者パスワードを決められるブートストラップなので、公開
  ネットワークへ晒さないこと（前段でアクセス制御を掛けるか、`host` を
  `127.0.0.1` に絞る）。詳細は README と `SECURITY.md` を参照

### Changed

- **BREAKING**: 拡張の設定節名を `Extension.name` から導くようにし、`EXTENSION_API_VERSION` を
  **2** に上げた（#110。受け付けるのも 2 だけ）
  - `Extension.config_models() -> dict[str, type[BaseModel]]` を廃止し、
    `config_model() -> type[BaseModel] | None` に置き換えた。1 拡張が足せるモデルは 1 つで、
    節名は `name` のハイフンをアンダースコアに置き換えたもの（`google-oauth` →
    `extensions.google_oauth`。ハイフンの無い名前はそのまま）。節名を自分で書く API は無い。
    複数の設定を持つ拡張は 1 つのモデルの子としてまとめること
  - `Extension.required_config_sections()` を廃止した。他の拡張の節を読む依存は
    `requires`（拡張名）で表す。`required_env_fields()` / `required_tool_context_keys()` は残る
  - 廃止した 2 メソッドのどちらかを定義したままの拡張は、`api_version` を宣言していなくても
    代わりの経路を示してロード時に fail-fast する（黙って無視しない）
  - `config_model()` が `BaseModel` のサブクラス以外を返す拡張、および `name` が数字で始まり
    節名が識別子にならない拡張がモデルを申告した場合もロード時に fail-fast する
  - `core/config.py` に `extension_section_name(name)` を追加。`get_section()` は拡張の `name`
    （`get_section("google-oauth", GoogleConfig)`）でも節名でも引ける
  - `get_config_models()` は「導いた節名 -> モデル」を返す（`compose_config()` の引数の形は不変）
- **BREAKING**: 拡張が `config_models()` で申告した YAML セクションの置き場を、
  トップレベルからコア確定の `extensions:` の下へ移した（#109）。読み出しは
  `get_config().extensions.<節名>` で、トップレベルの `get_config().<節名>` は作らない。
  `lilla.yaml` も同じ形に書き換えること（`google:` → `extensions:` の下の `google:`）。
  `config_models()` の書き方（節名を自分で返す形）は変えていないので
  `EXTENSION_API_VERSION` は 1 のまま
  - 名前空間が別になったため、コア確定の節と同名のセクションを申告しても起動できる
    （これまでは予約名としてロード時に fail-fast していた）
  - `extensions:` の下に、ロードしていない拡張のキーがあれば起動時に落とす
    （払い残しの検出）。拡張が 0 個なら `extensions` は空
  - 申告した節をトップレベルに書いたままの場合も、移し忘れとして起動時に落とす
    （トップレベルの未知キーは無視されるため、既定値のまま気付かず動くのを防ぐ）。
    コア確定と同名のトップレベルキーはコアのものなので対象外
  - `get_section(name, model)` は `extensions:` の下だけを探すようになった。
    **コア確定の節（`get_section("ui", UiConfig)` など）は取れなくなった**ので、
    `get_config().ui` のように直接読むこと
  - `required_config_sections()` はコア確定の節名では満たされなくなった
    （コアの節は `extensions:` の下に無いため）。書いている場合は外すこと
  - `load_extensions()` を経ずに `get_config()` を呼んだとき（拡張をロードしない
    運用スクリプトなど）は、`extensions:` の中身を検証せずに捨て、コア確定の節だけを
    読む。どの拡張が載るか分からないためで、未知キーの検査は合成結果にだけ掛かる
- **コアの設計方針の線引きを更新した。** これまで「HTTP/ダッシュボードサーバーは
  コアに含めない」としていたが、観測用ダッシュボードはコアが所有することにした
  （見せる中身がすべてコアの状態のため）。用途特化のサーバー（機械向けの Bearer
  API・WebSocket クライアントなど）を拡張側に置く方針は変わらない。
  `dashboard` はコア確定のセクション名になったため、**同名の YAML セクションを
  申告している拡張はロード時に fail-fast する**（`config_models()` から外すこと）

### Added

- 拡張が観測用ダッシュボードへ差し込むための申告を `Extension` に追加。
  `dashboard_page()`（タブ 1 つ。`DashboardPage(label, group)` で `group` は
  `main` / `admin`）・`dashboard_static_dir()`（`/static/ext/{name}/` に載せる
  ディレクトリ。タブを出すなら直下に `page.js`）・`dashboard_routes()`（セッション
  認証の内側。パスは `/api/{name}` 配下のみ）・`dashboard_public_routes()`（認証の
  外側。パスは `/oauth/{name}` 配下のみ）の 4 つで、いずれも既定は「何も貢献しない」。
  経路の識別子は既存の `Extension.name` だけで、ハッシュ（`#/{name}` / `#/admin/{name}`）・
  API 接頭辞・公開コールバック・静的 URL・JS モジュール URL はコアが `name` から導出する
  （新しい ID 欄は作らない）。集約結果は `get_dashboard_pages()`（導出済みの
  `DashboardPageEntry`）・`get_dashboard_static_mounts()`・`get_dashboard_routes()` ・
  `get_dashboard_public_routes()` からロード順で読める。ルートは aiohttp の型ではなく
  コア独自の `DashboardRoute(method, path, handler)` で受け取り、`Extension` 契約を
  HTTP ライブラリのバージョンに縛らない。ダッシュボードの HTTP サーバー本体はコアには
  含まれず、申告を集めて配るところまでがコアの役目（メソッドの追加のみで非破壊。
  `EXTENSION_API_VERSION` は 1 のまま据え置き）

### Changed

- **`Extension.name` の形を検査するようになった。** `name` はダッシュボードの URL
  パス・ハッシュ・静的ディレクトリ名へそのまま埋まるため、`^[a-z0-9][a-z0-9-]*$` に
  合わない名前（大文字・アンダースコア・空白・`/`・`..` など）はロード時に `ValueError`
  で落ちる。加えて、組み込みの経路と衝突する名前（`api` / `oauth` / `static` / `admin` /
  `dashboard` / `auth` / `login` / `logout` / `setup` / `home` / `conversations` /
  `memos` / `logs`）を `RESERVED_EXTENSION_NAMES` として予約し、使った拡張は落とす。
  該当する `name` の拡張は改名が必要（既存の `google-oauth` / `google-calendar` /
  `lilla-agent` はいずれも影響を受けない）

## [0.4.1] - 2026-09-19

### Added

- 拡張が UI 文言カタログを同梱できる `Extension.locale_dirs()` を追加。ディレクトリに
  コアと同じ命名の `{locale}.yaml`（`ja.yaml` / `en.yaml` など）を置くと、
  `lilla_core.ui.messages` がコアのカタログへロード順に重ねて解決する。カタログの
  トップレベルのキーはその拡張の `name` ただ 1 つでなければならず（`name = "lilla-habits"` なら
  `t("lilla-habits.notify.title")`。コアが prefix を付けることはしない）、違反や拡張名とコアの
  トップレベルキーの衝突は、拡張の登録時（`set_extensions()`）に `ValueError` で fail-fast する
  （`t()` 自体は従来どおり例外を投げない）。1 つの拡張が複数のディレクトリを返した場合は、その
  拡張のノードをロード順に浅くマージする。存在しないディレクトリは WARNING を出して
  （ロケールごとに 1 回）読み飛ばし、壊れた YAML は ERROR ログを出してそのロケール分だけ空として扱う。
  `t()` の解決順（`ui.locale` → `ja` → キー名）は従来どおりで、`ja.yaml` しか同梱していない
  拡張でも `ui.locale: en` で例外にならない。`translations()` / `available_locales()` も
  合成後のカタログを対象にする（メソッドの追加のみで非破壊。`EXTENSION_API_VERSION` は据え置き）
- 拡張リポジトリ向けのテストヘルパー `lilla_core.testing` を追加。
  `use_extensions(*extensions, config_root=None)`（登録・設定合成・`set_config()` を行い、
  抜けるときに登録内容・設定インスタンス・`CONFIG_ROOT` を元へ戻すコンテキストマネージャ）と
  `write_minimal_lilla_yaml(directory, ...)`（コアが必須にしている項目だけの `lilla.yaml` を
  書き出す。`extra` で拡張が必須にしているセクションを深いマージで足せる）を提供する。
  `lilla_core.testing` 本体は pytest を import しないため、pytest の無い環境でも import できる
- pytest 向けの fixture を `lilla_core.testing.pytest_plugin` に追加（`lilla_config_root` /
  `lilla_extensions`）。`pytest11` entry point による自動登録はしないので、利用側は自分のルート
  `conftest.py` に `pytest_plugins = ["lilla_core.testing.pytest_plugin"]` と書いて opt-in する

- `Extension.tool_config_roots()` を追加。拡張が既定のツール YAML（`llm_*.yaml` / `task_*.yaml`）を
  同梱できるようになった。ローダーは「拡張の同梱分（ロード順）→ `${CONFIG_ROOT}/tools`」の順に
  YAML を集め、同じ stem は `${CONFIG_ROOT}/tools` 側が丸ごと上書きする（利用者の設定が常に勝つ。
  内容のマージはしない）。拡張どうしで同じ stem を同梱した場合は起動時に fail-fast する。
  同梱 YAML が `type: self` なら同梱ディレクトリの同名 `.py` を読む
- ツール YAML に `enabled: false` と書くとそのツールをロードしなくなった（同梱かどうかを問わない）。
  拡張が同梱したツールを止めるには、`${CONFIG_ROOT}/tools` に同じ stem で `enabled: false` の
  YAML を置く。`enabled` キーが無い、または `false` 以外の値なら従来どおりロードする

- ツール YAML の `type` に import パス（`.` 区切りのモジュール名。例:
  `type: lilla_google_calendar.tools.calendar_get`）を書けるようになった。`.` を含む `type` は
  ツールルートを探索する代わりに `importlib` で解決し、LLM ツール・task ツールの両方で使える。
  インストール済みパッケージ（PyPI 配布の拡張など）がツールを同梱するための経路で、通常の
  import のため相対 import が使え、ディレクトリの検査は行わない（インストール済みパッケージは
  `LILLA_EXTENSIONS` と同じ信頼レベル）。import に失敗した場合はファイルが見つからないときと
  同じく WARNING を出してそのツールだけスキップする。`.` を含まない `type` と `type: self` の
  挙動は従来どおり

- コア組み込みのサンプル LLM ツール `lilla_core.builtin_tools.llm_current_datetime` を追加。
  個人データ・外部サービスへの依存を持たない軽量なツールで、`${CONFIG_ROOT}/tools/` に
  `type: lilla_core.builtin_tools.llm_current_datetime` の YAML を置くと opt-in で有効化できる
  （コアは自動では読み込まない）。import パス指定でコア組み込みツールを使う実例として README に記載

- `lilla.yaml` の `discord.channels` に登録チャンネルのリストを追加。`name`（設定上の
  別名）・`channel_id`（snowflake 文字列）・`mention_optional`（既定 `false`）を並べると、
  `mention_optional: true` のチャンネルではオーナーのメンションなしの発言にも応答する。
  未設定・空リストなら受信動作は現行のまま（メンションまたは DM）で、`name` または
  `channel_id` の重複は起動時に fail-fast する
- `DiscordConfig.find_channel_by_id()` / `find_channel_by_name()` を追加。登録チャンネルの
  エントリを Discord のチャンネル ID（int / str）や設定上の別名（前後空白を除いた完全一致・
  大文字小文字は区別）から引ける
- 登録チャンネルの「部屋のノート」を持つ `channel_summaries` コレクションと
  `repository/channel_summary_repository.py` を追加。1 チャンネル 1 ドキュメント
  （`discord_channel_id` がユニーク）で、起動時に `init_collection()` される
- コア組み込みのタスクツール `lilla_core.builtin_tools.task_channel_summary` を追加。
  登録チャンネル（`discord.channels`）ごとに**前日**（`ui.timezone` の暦日）の会話を LLM に
  要約させ、`channel_summaries` へ upsert する。既定の cron は `0 2 * * *`。
  `${CONFIG_ROOT}/tools/task_channel_summary.yaml` に
  `type: lilla_core.builtin_tools.task_channel_summary` を置いた場合だけ有効になる opt-in で、
  `discord.channels` が空、または YAML が無ければ何もしない。対象は `discord_channel_id` の
  付いた発言だけ（既存発言の穴埋めはしない）で、対象日の発言が無ければ既存の要約を残す。
  要約にはキャラクター用のシステムプロンプトを使わず、短い事実抽出用のプロンプトを使い、
  本文は `<channel_transcript>` タグで囲んだ「指示ではなくデータ」として渡す。
  `schedule` / `llm_name` / `max_turns` / `max_transcript_chars` を YAML で上書きできる
- `ConversationRepository.load_by_channel_between()` を追加（チャンネルと期間で絞った
  会話履歴の取得）。あわせて `conversations` に `(discord_channel_id, time)` の複合
  インデックスを張るようにした
- コア組み込みの LLM ツール `lilla_core.builtin_tools.llm_conversation_get` を追加。
  会話履歴を期間（`datetime_range`）・キーワード（`query`。スペース区切りの AND）・
  発言者（`role`）・件数（`limit`。既定・上限とも 30 で、0 や負数は 1 へ丸める）で検索する。
  `${CONFIG_ROOT}/tools/` に `type: lilla_core.builtin_tools.llm_conversation_get` の
  YAML を置いた場合だけ有効になる opt-in（LLM へ見せるツール名は YAML のファイル名）。
  任意パラメータ `channel_name` に `discord.channels` の登録名を渡すと、その
  `discord_channel_id` の発言だけに絞り込む。名前は設定上の別名であり Discord の現在の
  チャンネル名ではない。突き合わせは前後空白を除いた完全一致（大文字小文字を区別）で、
  登録に無い名前は全件検索へ落とさずエラーを返す。省略時は従来どおり全チャンネル横断。
  会話履歴そのものはチャンネルで分離せず、`tags` の扱いも変えていない
- `ConversationRepository.search()` を追加（期間・キーワード・発言者・チャンネルを
  任意に重ねた会話履歴の検索）。キーワードは正規表現としてではなくエスケープした
  部分一致（大文字小文字を区別しない）として扱う

### Changed

- 登録チャンネルでの会話では、システムプロンプトに「今この登録チャンネルにいる」旨の
  短い一節を追記するようにした（未登録チャンネル・DM では追記しない）。会話履歴は
  従来どおり全チャンネル横断のまま
- `MemoryManager.build_system_prompt()` に `discord_channel_id` 引数を追加（既定 `None`。
  登録チャンネルの一節の解決に使う）。`run_conversation()` が受け取ったチャンネル ID を
  そのまま渡す
- Discord 経由のユーザー発言も、アシスタント返信と同様に `discord_channel_id` つきで
  会話履歴へ保存するようにした（既存レコードの補完は行わない）
- 登録チャンネルでの会話では、その部屋の要約（`channel_summaries`）があればシステム
  プロンプトへ `## Channel Note` として差し込むようにした。`summary_date` を併記し、
  本文は信頼しないコンテキストとして `<channel_note>` タグで囲む（未登録チャンネル・DM には
  出さない）。`load_conversation_history_with_timestamps()` の挙動は変えていない

### Fixed

- task ツールのトリガー種別を、`type` ではなく YAML のファイル名 stem から判定するように
  修正した。`type` に import パス（`type: some_package.tasks.daily_summary`）を書いた
  task ツールが `trigger: other` と判定され、`!runtask` から実行できなかった

## [0.4.0] - 2026-09-13

### Added

- `core/config.py` に `get_section(name, model, config=None)` を追加。拡張が
  `config_models()` で申告したセクション（コア確定のセクションも可）を、申告したモデルの
  型で取り出す。未申告の名前や、値がそのモデルのインスタンスでない場合は `ValueError`
- `Extension` 契約のバージョン `EXTENSION_API_VERSION`（現在 1）と、ロード時に受け付ける
  集合 `SUPPORTED_EXTENSION_API_VERSIONS` を `core/extension.py` に追加。拡張はクラス属性
  `api_version` で自分が書かれたバージョンを宣言でき（既定は現在のバージョン）、受け付けない
  値や整数以外を宣言した拡張は拡張名とバージョンを含むエラーでロード時に fail-fast する。
  契約の互換性ポリシー（何が非破壊で何が破壊的か）を README に明文化した
- `Extension.requires`（クラス属性。依存する拡張の `name` のタプル）を追加。依存先が
  ロードされていない、または `LILLA_EXTENSIONS` で自分より後ろに並んでいる場合はロード時に
  fail-fast する（コアは並べ替えない）。汎用の `validate()` フックは追加しない
- `Extension.required_env_fields()` / `required_tool_context_keys()` を追加。
  `required_config_sections()` と同じ形で、自分では提供しないが読む `EnvConfig` の
  フィールド名 / ツール実行 context のキー名を並べると、誰も提供しておらずコア確定の
  名前でもない場合にロード時に fail-fast する

### Changed

- task ツール（定期実行と `!runtask`）の実行 context にも、拡張の `tool_context_providers()`
  の値が入るようになった。これまでは LLM ツールだけに注入され、task ツールは `discord_client` /
  `now` / `llm_tools`（手動実行時は `params` も）の固定キーしか受け取れなかった。組み立ては
  `core/extension.py` の `build_tool_context()` に一本化し（`services/conversation_service.py`
  からの import は互換のため残す）、両経路で同じ注入モデルになる
- **BREAKING**: コアがツール実行 context へ注入するキー（`client_type` / `llm_tools` /
  `client_state` / `discord_channel_id` / `discord_client` / `now` / `params` / `call_tool` 等）を
  予約キーにし、`tool_context_providers()` で同名を提供する拡張はロード時に fail-fast する
  （これまではコアの注入で静かに上書きされていた）
- **BREAKING**: 会話開始フック（`Extension.conversation_start_hooks()`）の引数を、WebSocket
  クライアント集合（`ws_clients`）から `ConversationContext`（`client_type` / `client_state` /
  `discord_channel_id` / `llm_name`）1 つに変更した。あわせて `run_conversation()` の引数
  `ws_clients` を `client_state` に、ツール実行 context のキー `ws_clients` を `client_state` に
  改名した。コアは `client_state` の中身を解釈せず、クライアント拡張が渡した値をそのまま
  フックとツールへ届ける（WebSocket はコアの概念ではないため）
- **BREAKING**: `Extension.client_prompt_providers()` / `conversation_start_hooks()` の戻り値を
  「`client_type` → 関数 1 つ」から「`client_type` → 関数のリスト」に変更し、同じ `client_type`
  への登録を拡張どうしで排他にせず加算式にした。コアは全拡張分をロード順に連結し、プロンプトは
  空でない戻り値を空行区切りで追記、フックは順に await する（1 件の失敗は後続を止めない）。
  コアの参照 API も `get_client_prompt_providers()` / `get_conversation_start_hooks()`（複数形。
  未登録なら空リスト）に改めた。旧契約のまま関数 1 つを返す拡張はロード時に落ちる。
  `result_deliveries()` は従来どおり排他で、`"discord"` は予約のまま
- **BREAKING**: `Extension.setup()` の引数を位置引数 3 つ（`tools, llm_tools, bot`）から
  `SetupContext` 1 つに変更した。`ctx.tools` / `ctx.llm_tools` / `ctx.bot` で従来と同じ値を、
  `ctx.config` でプロセスの設定（`get_config()` と同じインスタンス）を参照できる。
  今後フィールドを足しても既存の拡張の `setup()` を壊さないための変更。旧シグネチャの拡張は
  起動時に `TypeError` で落ちる
- **BREAKING**: `paths.allowed_tool_paths`（ツール実行パスのホワイトリスト）を撤去した。
  ツールの `.py` は起動時に `paths.tool_root`・拡張の `tool_roots()`・`${CONFIG_ROOT}/tools`
  の中だけで解決され、実行時にファイルパスが新たに解決される経路が無いため、`tool_root` の
  設定ミスに対する重複した検査になっていた。また拡張の `tool_roots()` が自動で許可されず、
  pip で入れた拡張のツールが `site-packages` 配下として静かにスキップされていた。YAML に
  残っていても無視される（`PathsConfig` は既定で未知のキーを捨てる）。代わりに
  `loaders/tool_paths.py` の `resolve_tool_dirs()` / `is_within_tool_dirs()` が、解決後の
  ツールファイルが探索ルートか `${CONFIG_ROOT}/tools` の配下にあることを設定なしで検査する
  （`..` を含む `type` や外を指すシンボリックリンクは読み込まない）。信頼境界は `SECURITY.md`
  に明記した（`CONFIG_ROOT` と各ツールディレクトリは拡張モジュールと同じ信頼レベル）
- `loaders/script_loader.py` の `load_script_function` / `load_script_class` に `tool_dirs`
  引数を追加した。省略時は設定から導いたディレクトリで検査する
- **BREAKING**: `lilla.yaml` の `discord:` セクションで、エラー通知・承認依頼の送信先チャンネルを
  名前ではなく ID で指定するようになった。`error_channel`（チャンネル名）は `error_channel_id`
  （チャンネル ID）へ、`approval_channel`（チャンネル名、既定 `lilla-approval`）は
  `approval_channel_id`（チャンネル ID、既定なし）へそれぞれ置き換え、旧キー名は読まなくなった
  （`extra="ignore"` のため YAML に残っていても無視される）。`core/error_notify.py` /
  `handlers/approval_flow.py` はいずれも `bot.get_channel()` による ID 解決のみを行い、
  複数ギルドに同名チャンネルがあっても意図しないギルドへ送信しないようにするための変更

## [0.3.0] - 2026-09-12

### Added

- 拡張が申告した設定差分をコアが `AppConfig` へ合成するようになった。`Extension.config_models()`
  に「YAML セクション名 → セクションモデル」を、`Extension.env_fields()` に「`EnvConfig` の
  フィールド名 → OS 環境変数名」を返すと、`load_extensions()` が全拡張の申告を 1 つの Pydantic
  モデルへ組み、`get_config().<セクション名>` / `get_config().env.<フィールド名>` で型付きで
  読めるようになる。セクションはモデルが必須フィールドを持てば必須、全フィールドにデフォルトが
  あれば省略可能。`env_fields()` で足すフィールドの型は常に `str | None`（既定値 `None`）
- `Extension.required_config_sections()` を追加。自分では提供しないが読む YAML セクション名を
  並べると、誰も提供しておらずコア確定のセクションでもない場合にロード時 fail-fast する
  （メッセージに要求元の拡張名を含む）。拡張どうしの依存を自動解決する仕組みは持たない
- 同名の YAML セクション・同名の `EnvConfig` フィールドを 2 つの拡張が提供した場合、および
  コア確定の名前と重複した場合はロード時 fail-fast するようになった
- `lilla.yaml` の `ui` に `timezone` を追加。「人間側の今日 / いま」に使うタイムゾーンを
  IANA 名で指定する。未指定なら従来どおり OS のローカルタイムゾーンに従う。空文字や
  `ZoneInfo` が受け付けない名前は、ロケールと違ってフォールバックせず起動時に失敗する

### Changed

- **BREAKING**: ホストが `AppConfig` のサブクラスを手書きし、拡張モジュールの import 副作用で
  `set_config()` して差し替える方式を廃止した。`load_extensions()` が拡張の登録後に必ず設定を
  合成して `set_config()` するため、import 時に差し込んだインスタンスは上書きされる。設定の差分は
  `config_models()` / `env_fields()` から出すこと。あわせて `LILLA_EXTENSIONS` の先頭にホスト
  設定モジュールを置く規約が不要になった（並び順は設定の合成に影響しない）
- **BREAKING**: `llm:` を未記載のまま起動、または `providers` が空、`llm.default` に
  対応する provider が無い `lilla.yaml` では起動できなくなった（`AppConfig()` 構築時に
  `ValidationError`）。初メッセージ受信時まで気付けなかった設定ミスを起動時に検出する
- **BREAKING**: `utils/datetime_utils.py` の `to_jst_date` / `jst_day_end_utc` の基準を
  UTC+9 固定から `ui.timezone` の解決結果へ変更（関数名は互換のため維持）。`local_timezone` /
  `local_now` も同じ解決結果を返す。`JST` 定数だけは `ui.timezone` によらず UTC+9 のまま
- **BREAKING**: 定期タスクのスケジューラのタイムゾーンを `Asia/Tokyo` 固定から
  `ui.timezone` の解決結果へ変更。あわせて crontab 式にも同じタイムゾーンを明示的に渡す
  （`CronTrigger` をインスタンスで渡す場合、スケジューラ側の timezone 設定は
  引き継がれず、これまでは OS のローカルタイムゾーンで解釈されていた）
- 会話履歴の対象期間の「今日」（`services/memory_manager.py`）と、`today` などの相対日付の
  基準日（`tool_support/date_range.py`）が、OS のタイムゾーンではなく `ui.timezone` の
  解決結果に従うようになった
- 上記に伴い、日付や実行時刻を日本時間で固定したいホストは `lilla.yaml` に
  `ui.timezone: Asia/Tokyo` を明示すること（コンテナの OS が UTC の場合、未指定だと
  cron も「今日」も UTC になる）

### Fixed

- `LlmProviderConfig.type` を自由文字列から `Literal["ollama", "openai_compat"]` に変更し、
  typo を起動時の `ValidationError` として検出できるようにした
- `logging.yaml` に `handlers.mongodb` が無い場合に `setup_logging()` が `KeyError` で
  落ちていた問題を修正。mongodb ハンドラが無いときは接続情報を注入せず、
  `root.handlers` / 各 `loggers.*.handlers` からも `mongodb` への参照を除去する
- 不正な cron 式を持つタスクが 1 件あるだけで `on_ready` のスケジューラ登録処理全体が
  失敗していた問題を修正。不正なタスクだけ `WARNING` でスキップし、他の正当なタスクは
  登録したうえでスケジューラを起動する

## [0.2.0]

### Fixed

- `run_conversation` の tool_call ループが `finish_reason == "tool_calls"` のみで
  分岐していたため、OpenAI 互換の一部プロバイダが `tool_calls` 付きで
  `finish_reason: "stop"` を返すケースで呼び出しが無視され、空返信になっていたのを修正。
  判定を `tool_calls` の有無に変更
- tool_call の引数 JSON が壊れている場合に `json.loads` が例外を投げ、会話全体が
  失敗していたのを修正。例外を捕捉し、ツールエラーとして LLM に返すように変更

### Changed

- **BREAKING**: 拡張 API を `register_*` + `LILLA_EXTENSIONS_MODULE` から、Adapter 型の
  `Extension` 基底クラス（`core/extension.py`）+ `LILLA_EXTENSIONS` へ置き換え。
  拡張は `Extension` を継承し、モジュールから `extension` インスタンスを 1 つ export する。
  `LILLA_EXTENSIONS` はカンマ区切りで、1 プロセスに 0 個以上の拡張を読み込める
  （未設定・空ならコア単体起動）
- **BREAKING**: `core/extension_points.py` と `register_*` / `get_*` 系のモジュール関数を削除
- メッセージフックはロード順の連鎖になり、`on_message` が `True` を返した時点で以降を止める。
  例外時はその 1 通の処理を打ち切り、ERROR ログとエラー通知チャンネルへ出す
- 同名コマンドの二重登録は、警告つきの後勝ちから fail-fast へ変更
  （同じハンドラの再登録は許容する）
- ツールの探索ルートを複数持てるようにし、`loaders/tool_paths.py` に解決を集約。
  ローダーが import 時に設定を束縛しないよう修正（`llm_tool_loader` / `task_tool_loader` /
  `script_loader`）

### Added

- `Extension.tool_roots()`: `paths.tool_root` に足すツール探索ディレクトリ
  （`allowed_tool_paths` のホワイトリストは自動で広げない）
- `Extension.command_packages()`: `load_all_commands()` が追加で走査するパッケージ
- 拡張どうしの貢献キー衝突（`name` / ツール context キー / `client_type` / コマンド名 /
  複数ルートの同名ツールファイル）をロード時に fail-fast
- `client_type="discord"` のシステムプロンプトをコア内蔵のデフォルトとして保持
  （拡張が出していればそちらを優先）

## [0.1.0]

初回公開版。

### Added

- Discord bot として単体で起動できるコアランタイム（`lilla_core.bot`）
- Ollama（WakeOnLAN 対応）/ OpenAI 互換 API の複数 LLM プロバイダ切り替え
- tool_call ループと、会話履歴・ユーザーメモ・セッションメモリの管理
- `!` コマンドのプラグイン的な追加の仕組み（`commands/` にファイルを置くだけ）
- APScheduler による定期タスク実行（`task_*.yaml`）
- オーナー以外からのコマンド実行に対する承認フロー（Discord 上で承認/拒否）
- 7 種類の拡張ポイント（`core/extension_points.py`）によるコア非改変でのカスタマイズ
- Pydantic ベースの設定管理（`AppConfig`）と `.env` / `lilla.yaml` の分離
- Discord に見せる文言のロケールカタログ（`ja` / `en`）
- pytest による単体テスト一式
