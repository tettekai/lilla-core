<img src="https://raw.githubusercontent.com/tettekai/lilla-core/main/docs/lilla-logo.png" alt="Lilla" width="160" />

# lilla-core

[English](https://github.com/tettekai/lilla-core/blob/main/README.md)

Discord ボットとして常駐し、LLM（Ollama / OpenAI 互換）との tool_call ループ・コマンド
処理・返信を行う、AI エージェントの骨格となるコアランタイムです。

> **注意:** 会話履歴・切り替え中の LLM プロバイダー・セッションメモリは、チャンネルや
> ユーザーで分かれず **プロセス全体で 1 つ** を共有します。単一オーナーが 1 つの bot
> プロセスと会話する構成が前提で、複数ユーザー・マルチテナント向けではありません。

## 動作要件

- Python 3.12 以上（開発・既定の実行環境は 3.14）
- MongoDB
- Discord Bot トークン

## インストールと起動

```bash
pip install lilla-core

export CONFIG_ROOT=/path/to/config   # lilla.yaml を置いたディレクトリ
export DISCORD_TOKEN=...
export MONGODB_URI=mongodb://...

python -m lilla_core.bot
```

`CONFIG_ROOT` のディレクトリには `lilla.yaml` を置きます。書き方と Discord 側の設定は
ドキュメントを参照してください。

## 拡張

拡張は 1 つにつき `${CONFIG_ROOT}/extensions/<拡張名>/extension.yaml` を 1 つ置くと、起動時に
読み込みます。ディレクトリが無い拡張は読み込みません。ただしビルトイン拡張（ノート置き場 `notes` とメモリ `memory`）は
常に読み込み、ディレクトリが無ければ既定値で動きます。何も置かなければコアとビルトイン拡張だけの Discord bot として起動します。ロード順はコアが `requires`（依存する拡張）と
名前の昇順で決めます。

```yaml
# ${CONFIG_ROOT}/extensions/google-calendar/extension.yaml
config:            # 拡張の設定（省略可）
  calendars: []
# module: my_package.my_extension   # 公式拡張パック以外は必須
# enabled: false                    # 一時的に止める
```

`lilla.yaml` の `extension_modules` とトップレベルの `extensions:`、以前の環境変数
`LILLA_EXTENSIONS` は廃止しました。残っていると、移行先を示すエラーで起動を止めます。

拡張は `lilla_core.core.extension.Extension` をサブクラスし、必要なメソッドだけを
オーバーライドして、モジュールから `extension = MyExtension()` として公開します。

公式拡張パックとして、Git リポジトリに保存するノート置き場（`notes`）・長期記憶（`memory`。`notes` が必要）・
Google OAuth（`google-oauth`）・Google Calendar（`google-calendar`）・Google Drive / Sheets（`google-drive`）・
ローカルのファイル読み書き（`files`）・ウェブ検索とページ取得（`web`）・日記（`diary`）を同梱しています。公式拡張パックは `module` を省略でき、
それぞれ `extension.yaml` のひな形（パッケージの `config_template/`）を持っています。

## 任意の判定ヘルパー（Jev）

`lilla_core.tool_support.jev` の `ask_jev()` は、TypeSafe の System One モデル（Jev）に
状態と型のある質問（Choice / Score / Noul）を送り、確率つきの答えを受け取る薄いヘルパーです。
ツール実行前のゲートや LLM resolver のモデル選択など、「定まった答えの中から速く選ぶ」場所で
使えます。コアはこの API に依存せず、TypeSafe の SDK も必須依存に入れていません。import した
コードからだけ呼ばれ、API キーは引数か環境変数 `TYPESAFE_API_KEY` から読みます。詳細は
[判定ヘルパー（Jev）](https://github.com/tettekai/lilla-core/blob/main/docs/ja/jev.md) を参照してください。

## ドキュメント

- [ドキュメント目次](https://github.com/tettekai/lilla-core/blob/main/docs/ja/README.md)
- [Issues](https://github.com/tettekai/lilla-core/issues)

## ライセンス

MIT
