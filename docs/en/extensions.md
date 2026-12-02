# Extension basics

> This page is a translation of the [Japanese original](../ja/extensions.md). If the two
> differ, the Japanese version is authoritative.

An extension subclasses `lilla_core.core.extension.Extension`, overrides only the
methods it needs, and is exported from its module as a single `extension` attribute.
Every method has a safe default that contributes nothing, so the core keeps working on
its own.

```python
from lilla_core.core.extension import Extension


class MyExtension(Extension):
    name = "my-extension"

    def tool_context_providers(self):
        return {"my_client": get_my_client}

    async def setup(self, ctx):
        await start_my_http_server(ctx.llm_tools, ctx.tools, ctx.bot)


extension = MyExtension()
```

Load the module by listing it in `LILLA_EXTENSIONS`
([Install and run](getting-started.md#loading-extensions)).

Only the standard notes store ([`notes`](notes.md); `name = "notes"`) and memory
([`memory`](memory.md); `name = "memory"`) are always loaded by the core, regardless of `LILLA_EXTENSIONS` (it is loaded before the listed extensions, so you can
write `requires = ("notes",)` without worrying about the order). Listing it in
`LILLA_EXTENSIONS` does not load it twice; the core logs a warning and skips it.

## Methods

| Method | Purpose |
|--------|---------|
| `startup_repos` | Extra repository factories to initialize on `on_ready` |
| `on_message` | Invoked at the start of `on_message`; return `True` to stop further handling |
| `setup` | Startup work awaited before `bot.start()` (e.g. an HTTP server). Receives one `SetupContext` (`tools`, `llm_tools`, `bot`, `config`); new fields may be added without breaking existing extensions |
| `result_deliveries` | Where `!toolresult` delivers results, per `client_type`. A delivery function receives the reply text and the `SavedConversation` (`_id`, `time`) of the already-saved history entry ([below](#result-delivery-result_deliveries)) |
| `client_prompt_providers` | System prompt additions per `client_type`, as `{client_type: [provider, ...]}`. Additive: several extensions may target the same `client_type`; the core concatenates them in load order, separated by blank lines. A provider may be a sync or an async function (async ones are awaited) |
| `default_prompt` | Returns this extension's default prompt per language (`{"ja": ..., "en": ...}`; no particular language is required; defaults to `None`). It enters the system prompt regardless of `client_type` (except `task`) and can be overridden per extension in MongoDB's `extension_overrides` ([Extension default prompts and overrides](extension-prompt.md)) |
| `conversation_start_hooks` | Async hooks run before conversation handling starts, as `{client_type: [hook, ...]}`. Additive like the prompts. Each hook receives one `ConversationContext` (`client_type`, `client_state`, `discord_channel_id`, `llm_name`) |
| `tool_context_providers` | Values injected into the tool execution context |
| `tool_roots` | Extra directories searched for tool `.py` files |
| `tool_config_roots` | Directories of default tool YAML files (`llm_*.yaml` / `task_*.yaml`) shipped by the extension. Users can layer changes with a YAML of the same stem in `${CONFIG_ROOT}/extensions/<extension name>/tools/` (per top-level key; `enabled: false` turns it off), and a YAML with the same stem in `${CONFIG_ROOT}/tools` fails at startup ([Tool contracts](tools.md#overriding-bundled-tools-advanced)). The schedule and the periodic-run on/off of bundled tasks can be overridden per extension in MongoDB's `extension_overrides` under `tasks` ([Overriding an extension's tasks](extension-task-override.md)) |
| `locale_dirs` | Directories of UI message catalogs (`{locale}.yaml`) shipped by the extension. The catalog's only top-level key must be the extension's `name` ([below](#locale-catalogs)) |
| `command_packages` | Extra packages scanned for `@register_command` handlers ([Writing commands and running them outside Discord](commands.md)) |
| `dashboard_page` | One tab on the observability dashboard (`DashboardPage(label, group)`), where `group` is `main` (primary nav) or `admin` (overflow menu). Paths are not declared; they are derived from `name` ([Dashboard contributions](extension-dashboard.md)) |
| `dashboard_static_dir` | Directory served at `/static/ext/{name}/`. Put `page.js` at its root when the extension contributes a tab |
| `dashboard_routes` | HTTP routes (`DashboardRoute`) mounted inside session auth. Paths must live under `/api/{name}` |
| `dashboard_public_routes` | Public routes mounted outside session auth (OAuth callbacks and the like). Paths must live under `/oauth/{name}`; validating `state` is the extension's job |
| `http_routes` | Routes added to the shared HTTP server (a separate port from the dashboard), as `HttpRoute(method, path, handler, auth)`. No path prefix restriction; `auth` is `bearer` (default) / `public` / `deferred` ([The shared HTTP server](http-server.md)) |
| `notes_directories` | Declares the top-level directories this extension writes to in the notes store `notes`, with their purpose (`ja` / `en`), as "name → purpose". Writes are allowed only under declared directories ([Notes store](notes.md)) |
| `notes_watched_paths` | Returns the paths of files in the notes store `notes` whose changes should be reported as diffs (async; called on every commit) ([Notes store](notes.md#notification-of-changes-to-declared-files)) |
| `file_storages` | Declares text file storages (`FileStorage` implementations) as "name → implementation". Users look them up with `get_file_storage(name)` / `list_file_storages()` ([Common storage interface](file-storage.md)) |
| `config_model` | The one YAML section model this extension adds, or `None`. It lives at `extensions.<name with hyphens as underscores>` (`cfg.extensions.google_oauth` for `google-oauth`) ([Config composition](extension-config.md)) |
| `settings_model` | The one model for settings edited on the dashboard (the settings proper), or `None`. Stored in MongoDB's `extension_settings` and read per piece of work with `load_settings()`. Every field needs a default, and it cannot share a field with `config_model()` ([Extension settings managed on screen](extension-settings.md)) |
| `env_fields` | Secret fields this extension adds to `cfg.env` |
| `required_env_fields` | `cfg.env` fields this extension reads but does not provide |
| `required_tool_context_keys` | Tool context keys this extension's tools read but does not provide |
| `requires` (class attribute) | Names of extensions this one depends on; they must be loaded and listed earlier in `LILLA_EXTENSIONS` ([below](#dependencies-between-extensions)) |
| `api_version` (class attribute) | The `Extension` contract version this extension was written against. Defaults to the core's current `EXTENSION_API_VERSION`; an unsupported value fails at load ([below](#extension-contract-compatibility)) |

## Collision rules

Contribution keys must not collide **between extensions**: duplicate `Extension.name`,
config section names, env field names, tool context keys, result-delivery `client_type`
keys, command names, tool file names across different roots, or shared HTTP server
method-and-path pairs (including overlaps with core routes), storage names (`file_storages`) or notes top-level directory names (`notes_directories`) all fail fast at startup
rather than silently picking a winner. Client prompts and conversation start hooks are
the exception by design: they are lists per `client_type` and are concatenated in load
order, so several extensions can contribute to the same client.

`client_type="discord"` is special in two ways: the core provides a built-in system
prompt that is used only when no extension contributes one, and the core owns
`!toolresult` delivery, so extensions cannot register a result delivery for it.

## Result delivery (`result_deliveries`)

`!toolresult` turns an external agent's result into Lilla's reply, delivers it to the
requesting client and records it in the conversation history. When the request's
`client_type` is not `discord`, the reply goes to the delivery function an extension
registered through `result_deliveries()`.

```python
from lilla_core.repository.conversation_repository import SavedConversation


async def deliver_via_ws(text: str, saved: SavedConversation) -> None:
    await broadcast({"id": saved.id, "time": saved.time.isoformat(), "content": text})


class MyClientExtension(Extension):
    name = "my-client"

    def result_deliveries(self):
        return {"my-client": deliver_via_ws}
```

- The type is `DeliveryFn = Callable[[str, SavedConversation], Awaitable[None]]`. `text`
  is the reply to deliver, and `saved` holds the `_id` (`saved.id`) and `time`
  (`saved.time`, a timezone-aware UTC `datetime`) of the history entry for that reply
- The core **saves first, then** calls the delivery function. By the time it runs the
  reply is already in the history, and `saved.id` / `saved.time` equal the `_id` / `time`
  that `ConversationRepository.list_for_client()` returns for the same entry, so a client
  that receives both incremental fetches (`after_id`) and deliveries can de-duplicate by `_id`
- A delivery function that cannot be called as `(text, saved)` (for example one that
  takes only one argument) fails at load, naming the extension and the `client_type`.
  Functions taking `*args` or with a default for the second argument are loaded as is
- If the delivery function raises, the saved entry is kept (the client can pick it up
  through an incremental fetch)
- The entry is tagged `toolresult` / `dirty` and carries no Discord message info
- Delivery to `discord` is owned by the core and still sends first and saves afterwards,
  because the sent message IDs are stored for `!cleardirty`. A `client_type` with no
  registered delivery function also falls back to Discord

## Locale catalogs

Extensions may also ship their own Discord text through `locale_dirs()`. Each directory
holds `{locale}.yaml` files named the same way as the core's (`ja.yaml`, `en.yaml`, ...),
and the catalog's **only top-level key must be the extension's `name`**.

```yaml
# en.yaml (for an extension with name = "lilla-habits")
lilla-habits:
  notify:
    title: Today's habits
```

Calls then look like `t("lilla-habits.notify.title")`. The core never prefixes keys for
you: the key in the YAML and the key you pass to `t()` are the same string.

- The core layers extension catalogs onto its own in load order, so lookups keep the
  usual "`ui.locale` → `ja` → the key itself" fallback, and an extension that ships only
  `ja.yaml` still works under `ui.locale: en`
- If one extension returns several directories, its own node is merged shallowly in load
  order (a later directory wins on the same key)
- A catalog whose top-level key is not the extension name, or an extension whose name
  collides with a core top-level key (`selftest`, ...), fails fast with `ValueError`
  while the extensions are registered, so `t()` itself still never raises
- A directory that does not exist logs a warning (once per locale) and is skipped, and a
  broken YAML is logged as an error and treated as empty for that locale

## `client_state`

A client extension that drives `run_conversation()` itself may pass any object as
`client_state` (for example its set of connected sockets). The core does not interpret
it: it is exposed to hooks as `ConversationContext.client_state` and to LLM tools as
the `client_state` context key.

## Running tools beforehand (`pre_tool_calls`)

A client extension that calls `run_conversation()` itself can pass tools and arguments in
`pre_tool_calls` when it wants certain tools run before the LLM answers. This is for cases
where the caller, not the LLM, decides which tool to run (for example, turning on the lights
when a timer switches phase).

```python
reply = await run_conversation(
    llm_tools,
    client_type="my-client",
    pre_tool_calls=[
        {"tool": "llm_workroom_climate", "args": {}},  # args is optional
    ],
)
```

- They run one at a time in the written order, are stacked after the latest user message in
  the same shape as when the LLM calls a tool itself (an assistant tool call and the tool
  result), and then the normal tool loop starts. Call IDs are assigned from
  `pre_tool_call_0` onward
- Only tools handed to the LLM for that conversation (after narrowing by
  `allowed_tool_names` and `supported_client_type`) can run. There is no separate allow list
- A tool that does not exist or is unavailable in that conversation, `args` that is not a
  dict or lacks a required argument, a malformed element, or an exception while running does
  not raise; the error is given to the LLM as that tool's result, and the remaining
  pre-calls continue
- If you pass `tool_call_notifier`, it is notified before each run just like a normal tool
  call (depth 0)
- They do not count toward the tool loop's iteration limit
- The names of the tools that ran are included in `called_tool_names`, which is passed to a
  resolver provider's script, from the first LLM call (tools that did not run because of an
  error are not included)
- The calls and results are added only to the `messages` sent to the LLM and are not saved
  to the conversation history (MongoDB)
- In a conversation without tools (`allowed_tool_names=[]`, during `!disable_tools`, and so
  on) they are not run; a WARNING is logged and they are ignored

## Dependencies between extensions

An extension declares the extensions it depends on in the `requires` class attribute.
The core checks at load time that every name is loaded **and listed before** the
dependent extension in `LILLA_EXTENSIONS`; it never reorders them, because message
hooks, `setup()` and tool roots all run in load order.

```python
class GoogleCalendarExtension(Extension):
    name = "lilla-google-calendar"
    requires = ("lilla-google-oauth",)  # also covers reading extensions.lilla_google_oauth

    def required_env_fields(self):
        return ["google_client_secret"]

    def required_tool_context_keys(self):
        return ["google_client"]
```

`requires` answers "is the other pack loaded, in the right order?"; the `required_*`
methods answer "does somebody provide the specific thing I read?". There is no generic
`validate()` hook: run-time checks belong in `setup()`.

## Trust boundary

Modules listed in `LILLA_EXTENSIONS` run as **trusted code** in the same process. This
is not a sandbox. The same applies to every directory tools are loaded from
([Tool contracts](tools.md#trusting-tool-directories)).

## Extension contract compatibility

`lilla_core.core.extension.EXTENSION_API_VERSION` is the version of the `Extension`
contract this core provides, and `SUPPORTED_EXTENSION_API_VERSIONS` is the set it
accepts at load time. An extension may pin the version it was written against:

```python
from lilla_core.core.extension import EXTENSION_API_VERSION, Extension


class MyExtension(Extension):
    name = "my-extension"
    api_version = 2  # or leave the default, which is EXTENSION_API_VERSION
```

If the declared version is not supported, `load_extensions()` fails and names the
extension and both versions, instead of loading an extension written against an older
contract and breaking later at run time. The current version is 2, which replaced
`config_models()` and `required_config_sections()` with `config_model()`; an extension
that still defines either removed method fails at load with a message naming the
replacement, even if it does not declare `api_version`.

The policy for changing the contract:

- **Non-breaking, no version bump**: adding a method to `Extension` (always with a
  default that contributes nothing), adding a field to a `*Context` dataclass
  (`SetupContext`, `ConversationContext`), adding a new lookup function or a new
  core-owned context key.
- **Breaking, bumps `EXTENSION_API_VERSION`**: changing a method's signature or the shape
  of its return value, removing or renaming a method, a `*Context` field, a context key
  or a lookup function, or changing when a hook is called. Such changes are recorded
  under **BREAKING** in `CHANGELOG.md`.
- Extension packages should depend on a version range of `lilla-core`
  (for example `lilla-core>=0.3,<0.4`) so a breaking core release is not picked up
  silently.

## Related pages

- [Config composition](extension-config.md)
- [Extension default prompts and overrides](extension-prompt.md)
- [Overriding an extension's tasks](extension-task-override.md)
- [Extension settings managed on screen](extension-settings.md)
- [Dashboard contributions](extension-dashboard.md)
- [Testing an extension](extension-testing.md)
