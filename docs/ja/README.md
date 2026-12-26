# lilla-core ドキュメント

lilla-core の利用者向けドキュメントの目次です。日本語版が正で、
[英語版](../en/README.md) はその翻訳です。

## はじめに

- [概要と設計方針](overview.md) — コアに入れるもの・入れないもの、制約、主な機能
- [インストールと起動](getting-started.md) — 起動手順、`lilla.yaml`、秘匿情報、拡張の読み込み
- [Discord ボットのセットアップ](discord-bot-setup.md) — Intent と招待時の権限

## 機能

- [登録チャンネル](channels.md) — `discord.channels`
- [部屋のノート（深夜要約）](channel-notes.md)
- [会話履歴の部屋名検索](history-search.md)
- [メッセージへのリアクション](reactions.md) — 保存形式、Discord、取得、LLM への渡し方
- [スケジュール実行で LLM に委譲する通知](scheduled-llm.md)
- [外部スケジューラとの連携](external-scheduler.md) — `scheduler.enabled` と `GET /api/tasks`
- [タイムゾーン](timezone.md) — `ui.timezone`
- [LLM プロバイダーの回しごと選択](llm-resolver.md) — `llm.providers` の `type: resolver`
- [プロバイダーごとのシステムプロンプト追記](llm-provider-prompt.md) — `llm.providers.<キー>.prompt`
- [ツールループの最終応答の書き直し](llm-final-reply.md) — `llm.providers.<キー>.final_reply_provider`
- [ツール呼び出しの上限に達したときのまとめ](tool-call-limit.md) — `llm.on_tool_call_limit`
- [Ollama のモデルを載せておく時間](llm-keep-alive.md) — `llm.providers.<キー>.keep_alive`
- [LLM 呼び出しの自動再試行](llm-retry.md) — `llm.providers.<キー>.max_retries` など
- [LLM 送信前の拒否リスト](llm-send-guard.md) — `llm.send_blocklist_path`
- [LLM 応答の先頭 prefix の除去](llm-response-prefix.md) — `llm.response_prefix_strip_patterns`
- [LLM のトークン使用量の記録](llm-usage.md) — `llm.usage_log` と、ダッシュボードの Usage 画面
- [観測用ダッシュボード](dashboard.md) — 公開面への注意を含む
- [スキル](skills.md) — `!skill` と、ダッシュボードの Skills 画面
- [プロンプトの読み込み元（source spec）](prompt-sources.md) — `file:` / `dir:`、`${config_root}`、notes の `$notes`
- [プロンプトのテンプレート（Jinja2）](prompt-template.md) — `{{ current_hour }}`・ノートを読む `notes()` と、展開するプロンプトの範囲
- [共有 HTTP サーバー](http-server.md) — `http:`、Bearer トークン、拡張からのルート追加
- [ツール契約](tools.md) — LLM ツール・task ツール・組み込みツール
- [判定ヘルパー（Jev）](jev.md) — 任意の `lilla_core.tool_support.jev`
- [Google OAuth / Calendar / Drive（公式拡張パック）](google.md) — `lilla_core.extensions` の同梱拡張
- [ローカルのファイル読み書き（公式拡張パック）](files.md) — `lilla_core.extensions.files`
- [ウェブ検索・ページ取得（公式拡張パック）](web.md) — `lilla_core.extensions.web`。検索・取得と Web 専門家
- [日記（公式拡張パック）](diary.md) — `lilla_core.extensions.diary`
- [ノート置き場（公式拡張パック）](notes.md) — `lilla_core.extensions.notes`
- [メモリ（公式拡張パック）](memory.md) — `lilla_core.extensions.memory`。remember と夜間の整理、`memory/core.md`

## 拡張

- [拡張の基本](extensions.md) — 読み込み（`extension.yaml`）、メソッド表、衝突ルール、ロケールカタログ、依存、互換性
- [コマンドの実装と、Discord 以外からの実行](commands.md) — `CommandContext` と `dispatch_command`
- [設定の合成](extension-config.md) — `config_model()` / `env_fields()` / `get_section()`
- [拡張のデフォルトプロンプトと上書き](extension-prompt.md) — `default_prompt()` と `extension_overrides`
- [拡張のタスクの上書き](extension-task-override.md) — `extension_overrides` の `tasks`（`schedule` / `enabled`）
- [画面で管理する拡張の設定](extension-settings.md) — `settings_model()` と `extension_settings`
- [ダッシュボードへの差し込み](extension-dashboard.md)
- [保存先の共通インタフェース（FileStorage）](file-storage.md) — `file_storages()` と `get_file_storage()`
- [拡張のテストの書き方](extension-testing.md) — `lilla_core.testing`

## リポジトリ

- [ディレクトリ構成（概要）](directory-layout.md)
- [コントリビュート](../../CONTRIBUTING.md)
- [変更履歴](../../CHANGELOG.md)
- [セキュリティポリシー](../../SECURITY.md)
