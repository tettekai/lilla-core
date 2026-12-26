"""コアに同梱する公式拡張パック（`Extension` を実装した拡張の集まり）。

ここに置く拡張は外部の拡張と同じ `Extension` 契約だけで書かれており、コア本体から
import されることはない。有効化は利用者が `${CONFIG_ROOT}/extensions/<拡張名>/extension.yaml` を
置いたときだけで（公式拡張は `module` を省略でき、`lilla_core.extensions.<名前>` を読む）、
1 つも置かなければコアとビルトイン拡張（`core/extension.py` の `BUILTIN_EXTENSIONS`。常に読み込む）だけで起動する。各拡張の `config_template/` に extension.yaml の雛形を同梱している。

- `google_oauth`（`name = "google-oauth"`）: Google OAuth2 のトークン処理・認可フロー・
  コールバック。他の Google API 拡張が継承する `GoogleOAuthClient` を提供する
- `google_calendar`（`name = "google-calendar"`、`requires = ("google-oauth",)`）:
  Google Calendar のクライアントと LLM ツール
- `google_drive`（`name = "google-drive"`、`requires = ("google-oauth",)`）:
  Google Drive のテキストファイルの読み書きと Google Sheets の読み取りのクライアントと
  LLM ツール（フォルダのホワイトリストで範囲を絞る）
- `files`（`name = "files"`）: ローカルのディレクトリのホワイトリスト内のテキストファイルの読み書き
- `web`（`name = "web"`）: ウェブ検索・ページ取得と、それを使う Web 専門家の LLM ツール
- `notes`（`name = "notes"`）: bare Git リポジトリのノート置き場
- `memory`（`name = "memory"`、`requires = ("notes",)`）: 会話で覚えておきたいことの記録と夜間の整理
- `diary`（`name = "diary"`）: 日記ドラフト
"""
