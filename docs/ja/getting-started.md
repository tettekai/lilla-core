# インストールと起動

## 動作要件

- Python 3.12 以上（開発・既定の実行環境は 3.14）
- MongoDB（会話履歴・ユーザーメモ等の永続化に使用）
- Discord Bot トークン（Discord 側の設定は [Discord ボットのセットアップ](discord-bot-setup.md) を参照）

## 起動

```bash
pip install lilla-core

export CONFIG_ROOT=/path/to/config
export DISCORD_TOKEN=...
export MONGODB_URI=mongodb://xxx

python -m lilla_core.bot
```

リポジトリを clone して開発する場合は `pip install -e ".[dev]"` で入れ、
`CONFIG_ROOT=./config.example` を指定すればサンプル設定のまま起動を試せます
（開発の進め方は [`CONTRIBUTING.md`](../../CONTRIBUTING.md) を参照）。

## 設定ファイル（`CONFIG_ROOT`）

`CONFIG_ROOT` が指すディレクトリには `lilla.yaml`（非秘匿の構造設定）と、必要に応じて
`logging.yaml` を配置します。サンプルは [`config.example/`](../../config.example/) を
参照してください。

`CONFIG_ROOT` は OS 環境変数と `.env` のどちらで指定しても構いません（OS 環境変数が
優先）。どちらにも無ければ `/app/config` を探します。

`lilla.yaml` には `llm.providers` に少なくとも 1 つの provider を定義し、
`llm.default` がそのいずれかの provider 名と一致している必要があります。
一致しない場合は起動時に `ValidationError` で失敗します。
通常会話で LLM に見せるツールの一覧 `tools.sets.main` も必須です（ツール無しで動かすなら
`main: []`。詳しくは [ツール](tools.md#ツールセットtoolssets)）。回しごとにプロバイダーを
選ぶ `type: resolver` のエントリについては [LLM プロバイダーの回しごと選択](llm-resolver.md)
を参照してください。

> **プライバシーに関する注意:** `config.example/logging.yaml` は root ロガーを
> `DEBUG` に設定しています。この場合 `core/http_util.py` がリクエスト/レスポンス
> 本文を標準出力にログ出力し、LLM へのリクエスト本文（システムプロンプトや会話
> 履歴を含む）が出力されることがあります。標準出力を収集する環境では特に
> 注意してください。

## 秘匿情報（環境変数・`.env`）

秘匿情報（トークン・接続文字列など）は環境変数または `.env` から読み込みます。
OS 環境変数が `.env` より優先されます。

| 環境変数 | 必須 | 内容 |
|----------|------|------|
| `DISCORD_TOKEN` | 必須 | Discord Bot のトークン |
| `MONGODB_URI` | 任意 | MongoDB の接続文字列（既定 `mongodb://localhost:27017`） |
| `CONFIG_ROOT` | 任意 | `lilla.yaml` を置いたディレクトリ（既定 `/app/config`） |
| `HTTP_PROXY_USER` / `HTTP_PROXY_PASS` | 任意 | HTTP プロキシの認証情報 |

開発時は、`.env` の値が起動時にプロセスの環境変数へも反映されます（既に export
済みの値が優先されます）。これは LLM プロバイダーの API キー（`GROK_API_KEY` など、
`lilla.yaml` の `api_key_env` で指定した名前）にも当てはまり、`AppConfig` 経由ではなく
`api/llm_client.py` が環境変数から直接読み取ります。

## 拡張を読み込んで起動する

拡張は、`${CONFIG_ROOT}/extensions/<拡張名>/extension.yaml` を置いたものだけが読み込まれます
（1 つも置かなければコア単体で起動します）。ノート置き場（[`notes`](notes.md)）とメモリ
（[`memory`](memory.md)）も同じで、使うならディレクトリを置きます。公式拡張パックの拡張は
同梱の雛形をコピーして始められます。

```bash
LILLA_CORE=$(python -c "import lilla_core, pathlib; print(pathlib.Path(lilla_core.__file__).parent)")
mkdir -p "$CONFIG_ROOT/extensions"
for name in notes memory; do
  cp -r "$LILLA_CORE/extensions/$name/config_template" "$CONFIG_ROOT/extensions/$name"
done
```

自作の拡張は、`module` に import パスを書きます。

```yaml
# ${CONFIG_ROOT}/extensions/my-extension/extension.yaml
module: my_extension_package
```

```bash
python -m lilla_core.bot
```

ロード順はコアが各拡張の `requires`（依存する拡張）を見て決めます（依存関係で前後が
決まらないものは名前の昇順）。`extension.yaml` の書き方は
[拡張の基本](extensions.md#拡張の読み込み) を参照してください。

### `extension_modules` / `extensions:` からの移行

`lilla.yaml` の `extension_modules`（拡張の一覧）とトップレベルの `extensions:`（拡張の設定）は
廃止しました。どちらかが残っていると、移行先を示すエラーで起動を止めます。以前の環境変数
`LILLA_EXTENSIONS` も、残っていれば同じく起動を止めます。

```yaml
# 変更前（lilla.yaml）
extension_modules:
  - google_oauth
  - my_extension_package
extensions:
  google_oauth:
    client_id: xxx
  notes:
    repo_path: /app/data/notes.git
```

```yaml
# 変更後: ${CONFIG_ROOT}/extensions/google-oauth/extension.yaml
config:
  client_id: xxx
```

```yaml
# 変更後: ${CONFIG_ROOT}/extensions/my-extension/extension.yaml
module: my_extension_package
```

```yaml
# 変更後: ${CONFIG_ROOT}/extensions/notes/extension.yaml
config:
  repo_path: /app/data/notes.git
```

```yaml
# 変更後: ${CONFIG_ROOT}/extensions/memory/extension.yaml（空でよい）
```

- ディレクトリ名は拡張の `name` です（`google_oauth` ではなく `google-oauth`）
- 以前は常に読み込まれていた `notes` と `memory` も、ディレクトリを置かないと読み込まれません
- `${CONFIG_ROOT}/extensions/<拡張名>/tools/` に同梱ツールの上書きを置いていた場合は、
  同じディレクトリに `extension.yaml` も置きます（無いと起動時に落ちます）

## テスト

リポジトリを clone して開発する場合のテストは次のとおりです。

```bash
pytest tests/
```
