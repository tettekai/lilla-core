# Install and run

> This page is a translation of the [Japanese original](../ja/getting-started.md). If the
> two differ, the Japanese version is authoritative.

## Requirements

- Python 3.12 or later (3.14 for development and the default runtime)
- MongoDB (used to persist conversation history, user memos, etc.)
- A Discord bot token (see [Discord bot setup](discord-bot-setup.md) for the Discord side)

## Running

```bash
pip install lilla-core

export CONFIG_ROOT=/path/to/config
export DISCORD_TOKEN=...
export MONGODB_URI=mongodb://xxx

python -m lilla_core.bot
```

When developing from a clone of the repository, install with `pip install -e ".[dev]"`
and set `CONFIG_ROOT=./config.example` to try a start with the sample config (see
[`CONTRIBUTING.md`](../../CONTRIBUTING.md) for the development workflow).

## Config files (`CONFIG_ROOT`)

The directory pointed to by `CONFIG_ROOT` should contain `lilla.yaml` (non-secret
structural config) and, if needed, `logging.yaml`. See
[`config.example/`](../../config.example/) for a sample.

`CONFIG_ROOT` may be set either as an OS environment variable or in `.env` (the OS
environment variable wins). If neither sets it, `/app/config` is used.

`lilla.yaml` must define at least one entry under `llm.providers`, and `llm.default`
must match one of those provider names — otherwise startup fails with a
`ValidationError`.
The list of tools the LLM sees in normal conversation, `tools.sets.main`, is also required (write
`main: []` to run without tools; see [Tools](tools.md#tool-sets-toolssets)). For `type: resolver`
entries, which pick a provider per turn, see
[Choosing the LLM provider per turn](llm-resolver.md).

> **Privacy note:** `config.example/logging.yaml` sets the root logger to `DEBUG`.
> At that level, `core/http_util.py` logs request/response bodies to stdout, which
> can include LLM request bodies (i.e. the system prompt and conversation history).
> Keep this in mind when running with the example logging config, especially if
> stdout is collected somewhere.

## Secrets (environment variables and `.env`)

Secrets (tokens, connection strings, etc.) are read from environment variables or
`.env`. OS environment variables take precedence over `.env`.

| Variable | Required | Meaning |
|----------|----------|---------|
| `DISCORD_TOKEN` | Yes | The Discord bot token |
| `MONGODB_URI` | No | MongoDB connection string (default `mongodb://localhost:27017`) |
| `CONFIG_ROOT` | No | The directory holding `lilla.yaml` (default `/app/config`) |
| `HTTP_PROXY_USER` / `HTTP_PROXY_PASS` | No | Credentials for the HTTP proxy |

For local development, values in `.env` are also written into the process
environment at startup (any variable you already export takes precedence). This
covers LLM provider API keys as well (e.g. `GROK_API_KEY`, or whatever name you set
via `api_key_env` in `lilla.yaml`), which are read directly from the environment by
`api/llm_client.py` rather than through `AppConfig`.

## Loading extensions

Only extensions with a `${CONFIG_ROOT}/extensions/<extension name>/extension.yaml` are loaded
(with none, the bot starts with just the core and the built-in extensions). The notes store
([`notes`](notes.md)) and memory ([`memory`](memory.md)) are built-in extensions and are always
loaded even without a directory (place one only to change their settings). For the other
extensions of the official extension pack, you can start by copying the bundled template.

```bash
LILLA_CORE=$(python -c "import lilla_core, pathlib; print(pathlib.Path(lilla_core.__file__).parent)")
mkdir -p "$CONFIG_ROOT/extensions"
cp -r "$LILLA_CORE/extensions/files/config_template" "$CONFIG_ROOT/extensions/files"
```

For your own extension, write the import path in `module`.

```yaml
# ${CONFIG_ROOT}/extensions/my-extension/extension.yaml
module: my_extension_package
```

```bash
python -m lilla_core.bot
```

The core decides the load order from each extension's `requires` (the extensions it depends on);
those whose order is not determined by dependencies are loaded in ascending order of name. See
[Extension basics](extensions.md#loading-extensions) for how to write `extension.yaml`.

### Migrating from `extension_modules` / `extensions:`

`extension_modules` (the list of extensions) and the top-level `extensions:` (extension settings)
in `lilla.yaml` have been removed. If either is left in, startup stops with an error pointing to
where it moved. The former environment variable `LILLA_EXTENSIONS` likewise stops startup if it
is still set.

```yaml
# Before (lilla.yaml)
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
# After: ${CONFIG_ROOT}/extensions/google-oauth/extension.yaml
config:
  client_id: xxx
```

```yaml
# After: ${CONFIG_ROOT}/extensions/my-extension/extension.yaml
module: my_extension_package
```

```yaml
# After: ${CONFIG_ROOT}/extensions/notes/extension.yaml
config:
  repo_path: /app/data/notes.git
```

- The directory name is the extension's `name` (`google-oauth`, not `google_oauth`)
- `notes` and `memory` are built-in extensions and are still always loaded. Place a directory only
  to change their settings
- If you had overrides for bundled tools in `${CONFIG_ROOT}/extensions/<extension name>/tools/`,
  also place an `extension.yaml` in the same directory (startup fails without it)

## Testing

When developing from a clone of the repository, run the tests with:

```bash
pytest tests/
```
