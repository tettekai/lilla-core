# Choosing the LLM provider per turn (`type: resolver`)

When an entry in `llm.providers` has `type: resolver`, a Python script provided by
the host picks the name of a concrete provider (`openai_compat` / `ollama`) on every
turn that selects that key. The combinations themselves (the same `model` with a
different `extra_params.reasoning_effort`, for example) are expressed as concrete
provider entries; the resolver only picks one of those keys.

```yaml
llm:
  default: router
  providers:
    router:
      type: resolver
      script: ${config_root}/llm_resolver.py
      fallback: deepseek-flash-high
      # timeout_seconds: 10   # upper bound for an async def resolve (default 10 s)
    deepseek-flash-low:
      type: openai_compat
      url: "https://api.deepseek.com"
      model: "deepseek-flash"
      api_key_env: "DEEPSEEK_API_KEY"
      # timeout_seconds: 300  # upper bound for waiting on the LLM response (default 300 s)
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

## Resolution order

The key is chosen exactly as before:

1. The `llm_name` passed by the caller (a task YAML, for instance)
2. The `!model` override
3. `llm.default`

If that key has `type: resolver`, the script is called and the returned name is
looked up again. A concrete provider is called directly. `!model router` means
per-turn selection; `!model deepseek-flash-high` pins a provider. A task that
writes `llm_name: router` goes through the resolver; a concrete name does not.
`!model reset` clears the override and returns to `llm.default`; `!model` with no
argument changes nothing and only lists the defined keys and the key in effect.
`reset` is reserved and cannot be used as a key in `llm.providers` (startup fails
if it is).

The expansion happens inside `run_conversation`, right before every LLM call (both
the first call after the history is built and each follow-up call after tools have
run), so Discord, extension clients and tasks all follow the same order. When the
key is a concrete provider (an explicit `llm_name` or a `!model` pin), the script is
not called, even during the tool loop. When a resolver name reaches `chat_to_llm` without going through
`run_conversation` (`!selftest`, or a task that calls `chat_to_llm` directly),
there is no context to pass, so the script is not called and `fallback` is used.
`ConversationContext.llm_name` in conversation start hooks carries the key before
expansion.

## Fields

| Field | Required | Meaning |
|-------|----------|---------|
| `script` | Yes | The Python file defining `resolve`. `${config_root}` is expanded, a `file:` prefix is optional, relative paths are relative to `CONFIG_ROOT`. `dir:` is not allowed |
| `fallback` | Yes | A concrete provider name in `llm.providers` (not a resolver) |
| `timeout_seconds` | No | Upper bound in seconds for an `async def resolve` (default 10) |
| `max_reselections` | No | Upper bound on how many times `resolve` is called again to choose another provider after a send fails (an integer of 0 or more; default 2; 0 disables reselection). Counted per LLM call (see [Reselection after a failure](#reselection-after-a-failure)) |

Concrete providers also accept `timeout_seconds`, with a different meaning: there it is the
upper bound in seconds for waiting on the LLM response (default 300). A resolver's value does
not apply to the request sent to the chosen concrete provider. Zero or negative values fail
startup for both.

A resolver makes no HTTP calls, so `url` / `model` / `api_key_env` /
`extra_params` / `keep_alive`, the retry settings (`max_retries` and so on; see [Automatic retries for LLM calls](llm-retry.md))
and `cooldown_seconds` are not allowed on it. Conversely, concrete providers require `url`
/ `model` and may not set `script` / `fallback` / `max_reselections`. Per-model system prompt additions (`prompt`) also go on
concrete providers. Writing one on a resolver does not fail startup; it is ignored, and
the chosen concrete provider's `prompt` is used instead (see
[Per-provider system prompt additions](llm-provider-prompt.md)).

To have the main model rewrite a final reply written by the provider you handed over to,
set `final_reply_provider` on the concrete provider ([Rewriting the tool loop's final reply](llm-final-reply.md)).

Startup fails (fail-fast) when:

- `script` resolves outside `CONFIG_ROOT` (including via `..` or a symlink pointing out)
- the `script` file is missing, fails to import, or has no `resolve`
- `fallback` is not in the table, or is itself a resolver
- the fields above do not match the type

`CONFIG_ROOT` has the same trust level as extension modules (see
[`SECURITY.md`](../../SECURITY.md)). The script is trusted code running in the bot's
process, not a sandbox.

## Function contract

```python
def resolve(ctx) -> str | None: ...
# or
async def resolve(ctx) -> str | None: ...
```

- The function name is fixed to `resolve`. A plain `def` runs directly on the event
  loop, so write heavy work (such as calling a judge model) as `async def`
- Return a concrete provider name to use it; return `None` to use `fallback`
- An unknown name, another resolver's name (depth is limited to 1), a non-string,
  an exception or a timeout logs a warning and falls back to `fallback`. The
  conversation keeps going
- However, when called after a send failure (when `ctx.failure` is set), it does not fall back to
  `fallback`. See [Reselection after a failure](#reselection-after-a-failure)

`ctx` is `lilla_core.services.llm_resolver.LlmResolveContext` (a frozen dataclass).
Adding fields is non-breaking.

| Field | Meaning |
|-------|---------|
| `client_type` | `"discord"` / `"task"` / a kind added by an extension |
| `resolver_name` | The resolver key being resolved |
| `fallback` | That entry's `fallback` |
| `provider_names` | The names in `llm.providers` (resolvers included) |
| `discord_channel_id` | The channel ID for Discord conversations (`None` otherwise) |
| `channel_name` | The `name` from `discord.channels` if the channel is registered |
| `user_text` | Text of the latest user message (timestamp removed, truncated to 500 characters) |
| `has_image` | `True` only when this turn's user message has an image attachment passed to the LLM as an image part |
| `called_tool_names` | Tuple of tool names already called in this turn (in order, duplicates kept). Empty on the first call |
| `previous_provider` | The concrete provider chosen for the previous call in this turn. `None` on the first call. During reselection after a failure, the name of the provider that failed |
| `unavailable_providers` | Tuple of providers whose sends failed a while ago and that are still remembered (sorted by name). Each element has `provider` / `until` (when it is forgotten; UTC) / `error_kind` / `status` (see [Remembering failed providers](#remembering-failed-providers)) |
| `failure` | Only during reselection after a failure, information about that failure (`provider` / `error_kind` (`"http"` / `"connection"` / `"timeout"`) / `status` / `retry_after`). `None` on normal calls |
| `reselection` | Which reselection after a failure this is (starting at 1). `0` on normal calls |

The full system prompt, tool arguments and results, and image data (data URLs, bytes) are never
passed. An image in an earlier turn of the history does not make `has_image`
`True`. Which key to choose for images is up to the script; the core keeps no
per-provider vision table.

`user_text` is the user's own words. If you pass it to a judge model, frame it as
data rather than instructions (prompt-injection hygiene).

## Switching during the tool loop

`resolve` is called again before each LLM call that follows tool calls. To keep the
same provider, return `ctx.previous_provider` as is; return a different key only
when you want to switch (`None` means `fallback`, not "keep the previous one"). The
core remembers the previous choice, so the script does not need to keep state.

```python
def resolve(ctx):
    # Switch to the thinking-mode provider only after a write tool has been called
    if "calendar_create" in ctx.called_tool_names:
        return "deepseek-flash-high"
    return ctx.previous_provider or "deepseek-flash-low"
```

For heavy work such as calling a judge model, skip it and return the previous name
when `ctx.previous_provider` is set, so the judgement does not run after every tool.
Whether a provider accepts a mid-turn switch (for example, an error when thinking
mode changes) is not handled by the core; align it in your script and provider
settings.

## Reselection after a failure

When a send to the concrete provider chosen by the resolver fails, the core calls `resolve` again
with the failure information in `ctx.failure`. If it returns a different concrete provider name, the
same request (the message list including the tool results so far) is sent again to that provider.

- The failures covered are those left after retries to the same provider
  ([Automatic retries for LLM calls](llm-retry.md)) are used up, or that ended with retries not
  configured: HTTP `404` / `408` / `429` / `5xx`, connection errors, and timeouts (covered
  regardless of `retry_on_timeout`). Other `4xx` (`400` / `401` / `403` / `422`, etc.), failures to
  parse the response, and rejection by the [pre-send blocklist](llm-send-guard.md) are likely to be
  problems with the request or the settings, so no reselection happens and they fail as they are
- Resending to another provider after a timeout may mean the original provider also processed the
  first request, so you may be charged twice (the same reason `retry_on_timeout` defaults to
  `false` for retries to the same provider). To avoid this, return `None` from the script when
  `ctx.failure.error_kind == "timeout"`
- If it returns `None`, the same name as the failed provider, an unknown name, another resolver's
  name or a non-string, or raises an exception or times out, no reselection happens and **the call
  fails with the original error** (it does not fall back to `fallback`, since `fallback` is often
  the very provider that failed)
- The upper bound on reselections is the resolver entry's `max_reselections` (default 2). Once it is
  reached, `resolve` is not called and the call fails with the original error. The count is per LLM
  call and restarts from 0 on the next call in the tool loop
- The reselected provider becomes `ctx.previous_provider` on the next call in the turn
- Reselection happens only inside `run_conversation` (conversations from Discord, extension
  clients and tasks). Paths that call `chat_to_llm` directly, `llm_expert`, and
  [rewriting the final reply](llm-final-reply.md) are not covered and fail as before

```python
def resolve(ctx):
    if ctx.failure is not None:
        # 失敗したら別のプロバイダーへ。2 回目の失敗では諦める
        return "local" if ctx.reselection == 1 else None
    return "deepseek-flash-high"
```

## Remembering failed providers

A concrete provider whose send ended with one of the failures covered above is remembered for a
while and appears in `ctx.unavailable_providers` in later `resolve` calls. It is remembered for the
`Retry-After` seconds if the response had one (including when a retry to the same provider was
skipped because it exceeded `retry_max_wait_seconds`), otherwise for the concrete provider's
`cooldown_seconds` (default 300 seconds; 0 means it is not remembered).

```yaml
llm:
  providers:
    deepseek-flash-high:
      type: openai_compat
      url: "https://api.deepseek.com"
      model: "deepseek-flash"
      cooldown_seconds: 300   # 既定 300。0 で記憶しない
```

- Remembering is not limited to conversations through a resolver; it happens whenever a send to a
  concrete provider ends with a covered failure (including `llm_expert` and direct `chat_to_llm` calls)
- The core only remembers; it does not stop sends to remembered providers. Whether to avoid them is
  up to the script (a fixed `llm_name` or a `!model` pin still sends even while remembered)
- If the same provider fails again, the new failure replaces the old one. A success does not clear
  the memory; it stays until the release time
- It is stored in process memory and is lost on restart

## Template

A copy-ready sample ships as `lilla_core/templates/llm_resolver.py`:

```bash
cp "$(python -c 'import lilla_core, pathlib; print(pathlib.Path(lilla_core.__file__).parent / "templates" / "llm_resolver.py")')" \
   "$CONFIG_ROOT/llm_resolver.py"
```

By default it returns `None` and lets `fallback` decide. Fill in
`CHANNEL_PROVIDERS` (registered channel name → key) and `VISION_PROVIDER` (the key
for turns with images) to enable those branches. Fill in
`FAILOVER_PROVIDERS` (a list of substitute provider names) to send, right after a failed send and
while the chosen provider is remembered, to the first name that is neither the failed one nor a
remembered one. A judge-model example is included
as a comment.
