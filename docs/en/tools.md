# Tool contracts

> This page is a translation of the [Japanese original](../ja/tools.md). If the two
> differ, the Japanese version is authoritative.

Tools are loaded dynamically from `${TOOL_ROOT}/**/*.py` based on YAML config files in
`${CONFIG_ROOT}/tools/`. Each YAML's file name stem becomes the tool's name, and its
`type` field is used to locate the matching `.py` file (`loaders/llm_tool_loader.py` /
`loaders/task_tool_loader.py` implement the details below).

## Tool search roots

When `type` is written as a file name, the roots are searched in this order:

1. `paths.tool_root` (the host)
2. each extension's `tool_roots()` (extension load order)
3. `lilla_core/builtin_tools` ([built-in tools](#built-in-tools); always last)

If the same `.py` name exists in more than one root, startup fails, because which one
wins would otherwise be implicit. The built-in tools are the one exception: they always
lose, so a file with the same name in the host or in an extension is used instead and
startup is not stopped (that is how you shadow a built-in tool). Duplicates inside a
single root keep using the first match.

Being on a search root is not the same as being enabled: a tool without a YAML is never
loaded, no matter which root it lives in.

## Tool YAML shipped by extensions

An extension can ship default YAML files through `tool_config_roots()`. Bundled YAML is
loaded even if you do not put it in `${CONFIG_ROOT}/tools`. Two extensions bundling the
same stem fail at startup.

### Overriding bundled tools (advanced)

To change values in a bundled YAML, put a YAML with the same stem in
`${CONFIG_ROOT}/extensions/<extension name>/tools/`. Write **only the keys you want to change**
in that file; it is layered onto the bundled one per top-level key.
`extensions/<extension name>/` is the very directory that loads the extension, so it also needs an
`extension.yaml` ([Loading extensions](extensions.md#loading-extensions)). The `tools/` of an
extension with `enabled: false` in its `extension.yaml` is not looked at.

```yaml
# ${CONFIG_ROOT}/extensions/notes/tools/llm_notes_write.yaml (no need to write type)
enabled: false
```

- Each top-level key is replaced. Even when the value is a dict or a list, it is not merged
  inside but replaced as a whole (to add one item to a list, write the whole list).
- `type` can be omitted (if written, it replaces the bundled `type`).
- To switch a bundled tool off, write `enabled: false`. `enabled: false` disables any tool
  YAML, bundled or not.
- Startup fails in these cases:
  - `${CONFIG_ROOT}/tools` has a YAML with the same stem as a tool an extension bundles
    (put overrides in `extensions/<extension name>/tools/`)
  - `extensions/<extension name>/tools/` has a YAML whose stem that extension does not bundle
  - `extensions/` has a directory without an `extension.yaml`
  - the YAML syntax is broken, or the top level is not a dict
- Whether the tool accepts the keys you write (spelling or valid values) is not checked. The
  behavior is not guaranteed when you write keys or values the tool does not accept.
  Overriding is an advanced means, to be used once you understand what the bundled tool does.
- Writing `schedule` / `enabled` of a bundled task in an override file takes precedence over
  the dashboard's [extension task overrides](extension-task-override.md).

## LLM tools

`${CONFIG_ROOT}/tools/llm_*.yaml`, implemented in `${TOOL_ROOT}/**/<type>.py`.

- The `.py` file must define a module-level `SCHEMA` (an OpenAI tools-format function
  schema dict), or a `build_schema(config: dict) -> dict` function if the schema needs
  to be built dynamically from the YAML config (checked first, before `SCHEMA`).
- It must also define `async def execute(tool_input: dict, context: dict) -> dict`,
  returning the standard result dict (`success` / `tool_name` / `data` / `error`, etc. —
  see `tool_support/tool_result.py` for the helper constructors).
- What the LLM receives as the tool message is `data` (or `memory_entry` if there is no
  `data`) on success. On failure (`success: False`) it also includes `error`: when
  `memory_entry` and `error` differ it is `"{memory_entry}: {error}"`, otherwise just
  `error` (with any `data` following on the next line). Put the details the LLM needs to fix its
  input (what is wrong and how to fix it) in `error`. A failure result is also logged
  at WARNING level with the tool name and `error`. If a character limit is configured, anything
  beyond it is omitted ([Character limit for tool results](#character-limit-for-tool-results)).
- If the YAML's `type` is `self`, the loader skips searching `TOOL_ROOT` and instead
  loads the `.py` file next to the YAML with the same stem.
- If the YAML's `type` contains a dot (`type: lilla_google_calendar.tools.calendar_get`),
  it is an **import path**: the loader imports that module with `importlib` instead of
  searching the tool roots. This is how an installed package (for example an extension
  published on PyPI) ships its tools. The module is a regular import: it is registered
  in `sys.modules` under its dotted name (a stem-resolved file is executed as a
  standalone module and is not), so relative imports inside it work and no directory
  check applies. An import failure is logged as a warning and only that tool is
  skipped, like a missing file.
- The YAML may set `description` (overrides the schema's description),
  `supported_client_type` (defaults to `"all"`), a `cache` block, `result_max_chars`
  ([Character limit for tool results](#character-limit-for-tool-results)),
  `execution_timeout_seconds` ([Time limit for tool execution](#time-limit-for-tool-execution)),
  and other
  tool-specific keys — the latter must not collide with the runtime context keys
  below (checked at startup; a collision raises at load time).

### Character limit for tool results

When a tool returns a larger result than expected, the LLM call can fail by exceeding the context
length, or token usage can grow a lot. You can limit the number of characters of a result shown to
the LLM.

```yaml
# lilla.yaml: default for all tools (no limit if unset)
tools:
  default_result_max_chars: 50000
```

```yaml
# Tool YAML: limit for this tool only (takes precedence over the default)
type: llm_weather
result_max_chars: 100000
```

- Both must be an integer of 1 or more. Any other value makes startup fail
- A result over the limit keeps its beginning up to the limit, followed by an English note giving the
  original length and the number of characters omitted (the note does not count toward the limit). The
  tool name, original length and limit are logged at WARNING level
- This applies to tool messages in conversations and in `llm_expert`, and to the results of
  [tools run beforehand](extensions.md#running-tools-beforehand-pre_tool_calls). The tool's return
  value itself, the tool cache, and results received through `call_tool` are not truncated
- The error text of a failure result is never omitted, even if it is longer than the limit. Only the
  `data` that follows it is omitted
- A JSON result is cut partway, so it is no longer valid JSON. Fields near the end of the result, such
  as `next_offset`, are omitted too. For tools that have their own way to read the rest (such as
  `llm_file_read`), set a value larger than the tool's own limit
- Too small a limit drops information that is needed. Give tools that return large results a larger
  limit of their own
- The limit counts characters, which do not match the number of tokens

### Time limit for tool execution

When a tool hangs, for example while waiting for an external service, the conversation or scheduled
task keeps waiting too. You can limit how long an LLM tool's `execute()` may run.

```yaml
# lilla.yaml: default for all tools (seconds; no limit if unset)
tools:
  default_execution_timeout_seconds: 120
```

```yaml
# Tool YAML: limit for this tool only (takes precedence over the default)
type: llm_expert
execution_timeout_seconds: 600
```

- Both must be an integer of 1 or more. An empty value counts as unset; any other value makes
  startup fail
- A tool over the limit is cancelled. No exception escapes; the LLM receives a `success: False`
  result whose `error` says that the limit was exceeded and that the work may have partly run. The
  tool name and the limit are logged at WARNING level
- **Only asynchronous waits can be cancelled.** A tool that blocks the event loop with synchronous
  work (such as `time.sleep` or a synchronous HTTP client) cannot be stopped. Work handed to another
  thread (for example with `asyncio.to_thread`) may keep running after the cancellation
- A tool that writes data may have completed part of its work when it is cancelled
- Nested calls (`call_tool`, and tools run inside `llm_expert`) are each subject to the called
  tool's own limit. A parent's limit includes the time spent in its children, so give tools that
  run an LLM and tools inside, such as `llm_expert`, a longer limit than the default in their YAML
- The limit applies only to `execute()`, not to the time spent waiting for a command to be approved

## Tool sets (`tools.sets`)

Loading a tool from its YAML does not, on its own, make it visible to the LLM in a
normal conversation. Which tools the LLM sees in a normal conversation is decided by the
`main` set among the named tool sets written under `tools.sets` in `lilla.yaml`.

```yaml
tools:
  sets:
    main:            # tools the LLM sees in a normal conversation
      - llm_weather
      - $health
    health:          # set names other than main are up to you
      - llm_health_get
```

- Each entry of a set is a tool YAML stem, or a reference to another set written as `$`
  followed by the set name. `main` may include other sets, like `$health`
- Sets that an extension defines in `tool_sets` of its `extension.yaml` can also be referred to as
  `$` followed by the set name (such as `$google-calendar`;
  [Extension tool sets](extensions.md#extension-tool-sets-tool_sets)). An extension's sets are never
  added to `main` automatically. Writing a set in `tools.sets` with the same name as an extension's
  set fails at startup
- Set names may only use ASCII letters, digits, `-` and `_`, and are case sensitive. The
  only reserved name is `main`. An empty name, or one containing `$` or other characters,
  makes startup fail
- `main` is required. If the `tools:` section, `tools.sets` or `sets.main` is missing, startup
  fails (it never silently runs without tools). To run without tools, write `main: []`
- Expansion follows the order of appearance, and duplicates are removed keeping the first
  occurrence. The order passed to the LLM is not this order but the tool load order
- A reference cycle (coming back to the same set while expanding it) makes startup fail.
  Several sets referencing the same set is sharing, not a cycle
- Every set is expanded and checked at startup, even one nothing references. An unknown
  set name or a tool name that is not loaded makes startup fail
- Filtering by `supported_client_type` happens after expansion. A set that mixes tools for
  different client types does not fail at startup; at run time only the tools usable by
  that client type are passed
- Tool calls returned by the LLM are executed only if they are among the tools handed to the LLM in
  that conversation (after set expansion and `supported_client_type` filtering). If the LLM returns
  the name of a tool that is loaded but was not handed over (a mix-up, or prompt injection making it
  name one), it is not executed: an error "tool '{name}' is not available in this conversation" is
  returned to the LLM as the result and a WARNING is logged. The same applies to
  `available_tools` of `llm_expert`. Nested calls made from inside a tool with `call_tool` are not
  subject to this restriction

The `available_tools` of a scheduled LLM task
([`available_tools`](scheduled-llm.md#the-tool-allow-list-available_tools)) and of
[`llm_expert`](#llm_expert-expert-agent) can reference a set as `$` followed by its name,
such as `$main` or `$health`.

The former `tools.main_available_tools` has been removed. If it is still present, startup
fails; move its entries to `tools.sets.main`.

## Task tools

`${CONFIG_ROOT}/tools/task_*.yaml`, implemented in `${TOOL_ROOT}/**/<type>.py`.

- The `.py` file must define a class, instantiated as `cls(config, name)` where
  `config` is the YAML dict (with `_yaml_path` added) and `name` is the YAML stem.
- The instance is expected to expose `description`, `category`, and `schedule` (a cron
  expression string) attributes, plus `async def execute(context: dict) -> None`.
- `schedule` is optional — a tool without it is not registered with the scheduler, but
  can still be run manually via `!runtask`.
- When `type` is `self`, as with LLM tools, no tool root is searched; the class is read from
  a `.py` with the same name in the same directory as the YAML (for
  `${CONFIG_ROOT}/tools/task_foo.yaml`, `${CONFIG_ROOT}/tools/task_foo.py`). If the `.py`
  is missing, a warning is logged and only that tool is skipped.
- `type` accepts an import path here too (`type: some_package.tasks.daily_summary`); the
  class is looked up in the imported module the same way as in a file. The trigger kind
  comes from the YAML's file name, not from `type`, so an import-path task tool is still
  a `task` tool and can be run with `!runtask`.
- To save fetched data to MongoDB, use `save_document(collection, payload, key=None)` from
  `lilla_core.tool_support.mongodata`. It performs the same write as `!mongodata` (with
  `key`, an upsert with `$set` on the condition `{key: value}`; without it, an insert;
  `_id` is excluded), and can write only to collections listed in
  `commands.mongodata.allowed_collections`. A collection that is not allowed, or a missing
  `key` field, raises a subclass of `MongoDataError` (`CollectionNotAllowedError` /
  `KeyFieldMissingError`).

  ```python
  from lilla_core.tool_support.mongodata import save_document

  await save_document("asken_daily", {"date": "2026-11-02", ...}, key="date")
  ```

## The `context` passed to `execute`

It varies by call site. For LLM tools it always includes `client_type` and a nested-call
helper `call_tool(tool_name, tool_input)`, plus any tool-specific keys from that tool's
YAML, any keys contributed by an extension's `tool_context_providers()`, and
`client_state` when the calling client passed one to `run_conversation()`. Task tools get
the same extension-provided keys, plus `discord_client` / `now` / `llm_tools` on a
scheduled run and additionally `params` on a manual `!runtask` run. The core-owned keys
of both kinds are reserved: an extension whose `tool_context_providers()` returns one of
them fails at load instead of being silently overwritten.

## Built-in tools

`lilla_core` ships built-in tools (`lilla_core/builtin_tools`). They sit on a search root
just like an extension's tools, so `type` is written as a file name. None is enabled by
default; each one is opt-in, enabled only when you put its YAML under
`${CONFIG_ROOT}/tools/`.

| `type` | Kind | What it does |
|--------|------|--------------|
| `llm_current_datetime` | LLM | A sample that just returns the current date and time |
| `llm_conversation_get` | LLM | [Searching history by room name](history-search.md) |
| `task_channel_summary` | task | [Channel notes (nightly summary)](channel-notes.md) |
| `task_scheduled_llm` | task | [Scheduled notifications delegated to the LLM](scheduled-llm.md) |
| `llm_expert` | LLM | Delegation to an expert sub-agent (see below) |
| `llm_load_skill` | LLM | [Letting the LLM load skills itself](skills.md#letting-the-llm-load-skills-itself) |

### `llm_expert` (expert agent)

A tool that delegates work to a sub-agent with its own system prompt and toolset. The
implementation lives in the core; the prompt, the tools it may use and the LLM are written
in YAML (`${CONFIG_ROOT}/tools/llm_*.yaml`). You can add more YAML files to get several
experts from one implementation. Write the file name `llm_expert` as the `type`.

```yaml
type: llm_expert
description: Health data expert. Delegate questions about condition and exercise
prompt: dir:${config_root}/prompt/experts/health
llm_provider: grok            # optional
available_tools: [llm_health_get]   # tool set references such as `$main` work too
```

The body read from `prompt` is expanded as a Jinja2 template (`{{ current_hour }}` and so on;
[Prompt templates](prompt-template.md)).

Combining `api: responses` with `grok_tools` makes a single call that uses the Responses
API's built-in tools (`api: responses` together with `available_tools` is not supported).
If the expert needs re-authentication, it aborts and passes that request up as it is.
The tool call loop runs on the same shared component as regular conversations, so a call
whose argument JSON is broken gets the error returned to the LLM and the loop continues.
When the number of round trips reaches `llm.max_tool_call_iterations`, it does not return an
error; following `llm.on_tool_call_limit`, it returns a summary of the work so far written by
the expert's provider without tools (or, with `message` or when no summary could be obtained,
an abort message in the `ui.locale` language; see
[Summary when the tool call limit is reached](tool-call-limit.md)). Re-evaluation of resolver-type
providers and rewriting by `final_reply_provider` do not happen inside the expert.

Enabling the sample (`${CONFIG_ROOT}/tools/llm_current_datetime.yaml`):

```yaml
type: llm_current_datetime
```

The import-path form (`type: lilla_core.builtin_tools.llm_current_datetime`) still works,
so existing YAML keeps loading as before.

## Trusting tool directories

Anyone who can write to a directory tools are loaded from (`paths.tool_root`, each
extension's `tool_roots()`, `lilla_core/builtin_tools`, and `${CONFIG_ROOT}/tools`) can
run code inside the bot
process, so there is no separate allow-list for tool paths. The loaders only verify that
a resolved tool file still lies under one of those directories (a `type` containing
`..` or a symlink pointing outside is refused).
