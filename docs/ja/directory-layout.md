# ディレクトリ構成（概要）

```
src/lilla_core/
├── bot.py                # Discord bot エントリポイント
├── bot_client.py         # commands.Bot インスタンスの共有モジュール
├── core/                 # 設定管理・Extension 基底クラス・共通ユーティリティ
├── commands/             # `!コマンド名` の実装（1 コマンド 1 ファイル）
├── handlers/             # Discord イベント/コマンドのディスパッチ、定期タスク管理、ダッシュボード・共有 HTTP サーバー
├── services/             # tool_call ループ・会話履歴・システムプロンプト構築など
├── dashboard/            # 観測用ダッシュボードの SPA（静的ファイル）
├── ui/ locales/          # Discord に見せる文言のカタログ（ja / en）
├── utils/                # 日付・パス・ハッシュ等の共通ユーティリティ
├── loaders/              # ツール（llm_*.yaml / task_*.yaml）の動的ロード
├── api/                  # LLM クライアント（Ollama / OpenAI 互換）
├── repository/           # MongoDB へのデータ永続化
├── builtin_tools/        # コア組み込みツール（opt-in）
├── extensions/           # 公式拡張パック（${CONFIG_ROOT}/extensions/<拡張名>/extension.yaml を置いたときだけ有効。ビルトインの notes / memory は常に有効）
├── tool_support/         # ツール実装向けの opt-in ヘルパー群
└── testing/              # 拡張リポジトリ向けのテストヘルパー（opt-in）
tests/                    # pytest による単体テスト
config.example/           # lilla.yaml / logging.yaml のサンプル
docs/                     # ドキュメント（ja が正、en は翻訳）
```

利用者が用意する設定ディレクトリ（`CONFIG_ROOT`）は次の形です。

```
${CONFIG_ROOT}/
├── lilla.yaml            # コア確定の設定
├── logging.yaml          # ログ設定（任意）
├── tools/                # 利用者のツール YAML（llm_*.yaml / task_*.yaml）
└── extensions/           # 読み込む拡張（ディレクトリ名 = 拡張の name）
    └── <拡張名>/
        ├── extension.yaml  # 必須（module / enabled / config。ビルトインの notes / memory は任意で config だけ）
        └── tools/          # 拡張が同梱するツール YAML の上書き（任意）
```

詳しくは [拡張の基本](extensions.md#拡張の読み込み) を参照してください。

各ファイルの役割や詳細な設計は [`CLAUDE.md`](../../CLAUDE.md) にまとめています。
