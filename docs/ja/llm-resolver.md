# LLM プロバイダーの回しごと選択（`type: resolver`）

`llm.providers` のエントリに `type: resolver` を書くと、そのキーが選ばれた回しごとに、
ホストが置いた Python スクリプトが具体プロバイダー（`openai_compat` / `ollama`）の名前を
決めます。組み合わせそのもの（同じ `model` で `extra_params.reasoning_effort` だけ違う、
など）は具体プロバイダーのエントリで表し、resolver はそのキーを選ぶだけです。

```yaml
llm:
  default: router
  providers:
    router:
      type: resolver
      script: ${config_root}/llm_resolver.py
      fallback: deepseek-flash-high
      # timeout_seconds: 10   # async def resolve の待ち時間の上限（既定 10 秒）
    deepseek-flash-low:
      type: openai_compat
      url: "https://api.deepseek.com"
      model: "deepseek-flash"
      api_key_env: "DEEPSEEK_API_KEY"
      # timeout_seconds: 300  # LLM の応答を待つ上限（既定 300 秒）
      extra_params:
        reasoning_effort: low
    deepseek-flash-high:
      type: openai_compat
      url: "https://api.deepseek.com"
      model: "deepseek-flash"
      api_key_env: "DEEPSEEK_API_KEY"
      extra_params:
        reasoning_effort: high
```

## 解決順

使うキーの決め方は従来どおりです。

1. 呼び出し側が渡した `llm_name`（task YAML など）
2. `!model` による上書き
3. `llm.default`

そのキーが `type: resolver` ならスクリプトを呼び、返った名前で台帳を引き直します。
具体プロバイダーならそのまま LLM を呼びます。`!model router` は回しごとの自動選択、
`!model deepseek-flash-high` は固定です。task が `llm_name: router` と書けば回し、
具体名なら回しません。上書きを解除して `llm.default` に戻すのは `!model reset` で、
引数なしの `!model` は状態を変えずに定義済みのキーの一覧と今有効なキーを返すだけです。
`reset` は予約語のため `llm.providers` のキーには使えません（使うと起動時に失敗します）。

展開は `run_conversation` の中で、LLM を呼ぶたびにその直前で行います（履歴を
組み立てたあとの最初の呼び出しも、ツールを呼んだあとの続きの呼び出しも同じ）。
Discord・拡張のクライアント・task のどれから呼んでも同じです。キーが具体
プロバイダー（明示の `llm_name` や `!model` での固定）の回は、ツールループ中も
スクリプトを呼びません。
`run_conversation` を通らずに `chat_to_llm` を直接呼ぶ経路（`!selftest` や、
`chat_to_llm` を直に呼ぶタスクなど）に resolver 名が渡った場合は、文脈が無いので
スクリプトは呼ばずに `fallback` を使います。会話開始フックの
`ConversationContext.llm_name` には展開前のキーが載ります。

## 項目

| 項目 | 必須 | 内容 |
|------|------|------|
| `script` | 必須 | `resolve` を定義した Python ファイル。`${config_root}` を展開し、`file:` 接頭は任意、相対パスは `CONFIG_ROOT` 基準。`dir:` は不可 |
| `fallback` | 必須 | `llm.providers` にある具体プロバイダー名（resolver 型は不可） |
| `timeout_seconds` | 任意 | `async def resolve` の待ち時間の上限（秒。既定 10） |
| `max_reselections` | 任意 | 送信が失敗したあとに `resolve` を呼び直して選び直す回数の上限（0 以上の整数。既定 2。0 で選び直さない）。LLM の呼び出し 1 回ごとに数えます（[失敗後の選び直し](#失敗後の選び直し)） |

`timeout_seconds` は具体プロバイダーにも書けますが、意味が違います。具体プロバイダーでは
LLM の応答を待つ上限（秒。既定 300）で、resolver の値は選ばれた具体プロバイダーの送信には
効きません。どちらも 0 以下は起動時に失敗します。

resolver 型は HTTP を出さないため `url` / `model` / `api_key_env` /
`extra_params` / `keep_alive` と再試行の設定（`max_retries` など。[LLM 呼び出しの自動再試行](llm-retry.md)）・
`cooldown_seconds`・`reasoning_field` は書けません。逆に具体プロバイダーは `url` / `model` が必須で、`script` /
`fallback` / `max_reselections` は書けません。モデルごとのシステムプロンプト追記（`prompt`）も具体プロバイダー側に書きます。resolver に
書いても起動は失敗せず無視され、選ばれた具体プロバイダーの `prompt` が使われます
（[プロバイダーごとのシステムプロンプト追記](llm-provider-prompt.md)）。

引き継いだプロバイダーが書いた最終応答をメインのモデルで書き直すには、具体プロバイダー側に
`final_reply_provider` を書きます（[ツールループの最終応答の書き直し](llm-final-reply.md)）。

次は起動時に失敗します（fail-fast）。

- `script` の解決後のパスが `CONFIG_ROOT` の外（`..` や外を指すシンボリックリンクを含む）
- `script` のファイルが無い、import に失敗する、`resolve` が無い
- `fallback` が台帳に無い、または resolver 型
- 上記の項目の型ごとの不整合

`CONFIG_ROOT` は拡張モジュールと同じ信頼レベルです（[`SECURITY.md`](../../SECURITY.md)）。
スクリプトはボットと同じプロセスで動く信頼コードで、サンドボックスではありません。

## 関数の契約

```python
def resolve(ctx) -> str | None: ...
# または
async def resolve(ctx) -> str | None: ...
```

- 関数名は `resolve` で固定です。`def` はイベントループ上で直接呼ばれるので、重い処理
  （判定モデルの呼び出しなど）は `async def` で書いてください
- 具体プロバイダー名を返すとそれが使われます。`None` を返すと `fallback` です
- 未知の名前・別の resolver 名（深さは 1 まで）・文字列以外・例外・タイムアウトは、
  警告ログを出して `fallback` に落ちます。会話は止まりません
- ただし送信の失敗後に呼ばれたとき（`ctx.failure` があるとき）は `fallback` に落ちません。
  詳しくは[失敗後の選び直し](#失敗後の選び直し)を参照してください

`ctx` は `lilla_core.services.llm_resolver.LlmResolveContext`（frozen dataclass）です。
フィールドの追加は非破壊です。

| フィールド | 内容 |
|------------|------|
| `client_type` | `"discord"` / `"task"` / 拡張が増やす種別 |
| `resolver_name` | 今回解決している resolver のキー名 |
| `fallback` | そのエントリの `fallback` |
| `provider_names` | `llm.providers` の名前一覧（resolver を含む） |
| `discord_channel_id` | Discord の会話ならチャンネル ID（無ければ `None`） |
| `channel_name` | `discord.channels` に登録されたチャンネルならその `name` |
| `user_text` | 直近のユーザー発話のテキスト（タイムスタンプを除き、500 文字で切り詰め） |
| `has_image` | 今回のユーザー発言に画像添付があり、LLM へ画像パートを渡すときだけ `True` |
| `called_tool_names` | その回しで既に呼んだツール名のタプル（出現順・重複あり）。最初の呼び出しでは空 |
| `previous_provider` | その回しで前回選んだ具体プロバイダー名。最初の呼び出しでは `None`。失敗後の選び直しでは失敗したプロバイダー名 |
| `unavailable_providers` | しばらく前に送信が失敗し、まだ記憶しているプロバイダーのタプル（名前順）。各要素は `provider` / `until`（記憶を解除する時刻。UTC）/ `error_kind` / `status` を持つ（[失敗したプロバイダーの記憶](#失敗したプロバイダーの記憶)） |
| `failure` | 失敗後の選び直しのときだけ、その失敗の情報（`provider` / `error_kind`（`"http"` / `"connection"` / `"timeout"`）/ `status` / `retry_after`）。通常の呼び出しでは `None` |
| `reselection` | 失敗後の選び直しの何回目か（1 から）。通常の呼び出しでは `0` |

システムプロンプト・ツールの引数や結果の全文、画像本体（data URL・バイト列）は渡しません。
過去ターンの履歴に画像があっただけでは `has_image` は `True` になりません。画像ありの
回しでどのキーを選ぶかはスクリプト側の方針で、プロバイダーごとの vision 対応表は
コアにはありません。

`user_text` はユーザーの発言そのものです。判定モデルに渡す場合は、指示ではなく
データとして扱うプロンプトにしてください（プロンプトインジェクション対策）。

## ツールループ中の切り替え

ツールを呼んだあとの LLM 呼び出しでも `resolve` がもう一度呼ばれます。前回と同じ
プロバイダーを続けるときは `ctx.previous_provider` をそのまま返し、切り替えるときだけ
別のキーを返してください（`None` は前回の続きではなく `fallback` です）。前回の選択は
コアが覚えるので、スクリプトに状態を持たせる必要はありません。

```python
def resolve(ctx):
    # 書き込み系のツールを呼んだあとだけ思考モードのプロバイダーへ切り替える
    if "calendar_create" in ctx.called_tool_names:
        return "deepseek-flash-high"
    return ctx.previous_provider or "deepseek-flash-low"
```

判定モデルの呼び出しのような重い処理は、`ctx.previous_provider` があれば省いて
前回の名前を返すと、ツールのたびに判定が走るのを避けられます。途中でプロバイダーを
変えたとき、コアが合わせるのは次の思考のフィールド名だけです。それ以外の理由で
プロバイダー側が受け付けない場合は、スクリプトとプロバイダー設定の側で合わせてください。

### 思考のフィールド名（`reasoning_field`）

ツール呼び出しを含む応答の思考を、次の送信で送り返すよう求めるプロバイダーがあります
（DeepSeek の thinking モードは、無いと HTTP 400 を返します）。一方、思考を載せる
フィールドの名前はプロバイダーによって違います。既定の `reasoning_content` と違う名前を
使うプロバイダーには、具体プロバイダーのエントリに `reasoning_field` を書いてください。

```yaml
llm:
  providers:
    sakura:
      type: openai_compat
      url: "https://api.ai.sakura.ad.jp/v1"
      model: "gpt-oss-120b"
      api_key_env: "SAKURA_API_KEY"
      reasoning_field: reasoning   # 既定は reasoning_content
```

- ツールループの途中で名前の違うプロバイダーへ変わると、送る直前に、それまでの
  assistant メッセージの思考を送り先の名前のフィールドへコピーします。元のフィールドは
  残し、送り先のフィールドに既に思考があれば上書きしません
- 対象は、`resolve` による切り替え・[失敗後の選び直し](#失敗後の選び直し)・
  [最終応答の書き直し](llm-final-reply.md)・ツール呼び出しの上限に達したときのまとめです
- コピーは送るメッセージだけに行い、会話履歴には保存しません
- 思考を返さないモデルから切り替えたときは、コピーするものが無いので何も足しません。
  送り先が思考を必須にしていれば、そのエラーになります

## 失敗後の選び直し

resolver が選んだ具体プロバイダーへの送信が失敗すると、コアは `resolve` をもう一度呼び、
失敗の情報を `ctx.failure` に載せます。別の具体プロバイダー名が返れば、同じリクエスト
（それまでのツール結果を含むメッセージ列）をそちらへ送り直します。

- 対象の失敗は、同じプロバイダーへの再試行（[LLM 呼び出しの自動再試行](llm-retry.md)）を
  使い切ったあと、または再試行しない設定のまま終わった次の失敗です: HTTP `404` / `408` /
  `429` / `5xx`、接続エラー、タイムアウト（`retry_on_timeout` によらず対象）。
  それ以外の `4xx`（`400` / `401` / `403` / `422` など）・応答の解釈の失敗・
  [送信前の拒否リスト](llm-send-guard.md)による拒否は、リクエストや設定の問題である
  可能性が高いため選び直さず、そのまま失敗させます
- タイムアウトのあとに別のプロバイダーへ送り直すと、元のプロバイダーでも最初のリクエストが
  処理されていて、料金が二重にかかる場合があります（同じプロバイダーへの再試行で
  `retry_on_timeout` を既定で `false` にしているのと同じ理由です）。避けたいときは、
  スクリプトで `ctx.failure.error_kind == "timeout"` のときに `None` を返してください
- `None`・失敗したプロバイダーと同じ名前・未知の名前・別の resolver 名・文字列以外・
  例外・タイムアウトのときは選び直さず、**元のエラーで失敗させます**（`fallback` には
  落としません。`fallback` が失敗したプロバイダーそのものであることが多いため）
- 選び直しの回数の上限は resolver エントリの `max_reselections`（既定 2）です。上限に
  達したら `resolve` を呼ばずに元のエラーで失敗させます。回数は LLM の呼び出し 1 回ごとに
  数え、ツールループの次の呼び出しでは 0 から数え直します
- 選び直したプロバイダーは、その回しの次の呼び出しで `ctx.previous_provider` になります
- 選び直しは `run_conversation`（Discord・拡張のクライアント・task の会話）の中だけで
  行います。`chat_to_llm` を直接呼ぶ経路・`llm_expert`・[最終応答の書き直し](llm-final-reply.md)は
  対象外で、従来どおり失敗させます

```python
def resolve(ctx):
    if ctx.failure is not None:
        # 失敗したら別のプロバイダーへ。2 回目の失敗では諦める
        return "local" if ctx.reselection == 1 else None
    return "deepseek-flash-high"
```

## 失敗したプロバイダーの記憶

上の対象の失敗で終わった具体プロバイダーは、しばらく記憶され、以後の `resolve` の
`ctx.unavailable_providers` に載ります。記憶する長さは、応答に `Retry-After` があれば
その秒数（同じプロバイダーへの再試行を `retry_max_wait_seconds` 超過で見送った回も含む）、
無ければ具体プロバイダーの `cooldown_seconds`（既定 300 秒。0 で記憶しない）です。

```yaml
llm:
  providers:
    deepseek-flash-high:
      type: openai_compat
      url: "https://api.deepseek.com"
      model: "deepseek-flash"
      cooldown_seconds: 300   # 既定 300。0 で記憶しない
```

- 記憶するのは resolver 経由の会話に限らず、具体プロバイダーへの送信が対象の失敗で
  終わったときすべてです（`llm_expert` や `chat_to_llm` の直接の呼び出しも含む）
- コアは記憶するだけで、記憶中のプロバイダーへの送信を止めません。避けるかどうかは
  スクリプトが決めます（固定の `llm_name` や `!model` での固定は、記憶中でもそのまま送ります）
- 同じプロバイダーが再び失敗したら、新しい失敗で置き換えます。成功しても記憶は消えず、
  解除時刻まで残ります
- 保存先はプロセスのメモリで、再起動すると消えます

## テンプレ

コピーして使える見本を `lilla_core/templates/llm_resolver.py` に同梱しています。

```bash
cp "$(python -c 'import lilla_core, pathlib; print(pathlib.Path(lilla_core.__file__).parent / "templates" / "llm_resolver.py")')" \
   "$CONFIG_ROOT/llm_resolver.py"
```

既定では `None` を返して `fallback` に任せます。`CHANNEL_PROVIDERS`（登録チャンネル名 →
キー）と `VISION_PROVIDER`（画像ありのときのキー）を埋めると、それぞれの分岐が効きます。
`FAILOVER_PROVIDERS`（代わりのプロバイダー名の並び）を埋めると、送信が失敗した直後と、
選んだプロバイダーを記憶中のときに、失敗したもの・記憶中のもの以外の最初の名前へ回します。
判定モデルを呼ぶ例はコメントで載せています。
