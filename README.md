<img src="https://raw.githubusercontent.com/tettekai/lilla-core/main/docs/lilla-logo.png" alt="Lilla" width="160" />

# lilla-core

> This README is a translation of the Japanese original,
> [README.ja.md](https://github.com/tettekai/lilla-core/blob/main/README.ja.md). If the two
> differ, the Japanese version is authoritative.

A core runtime for AI agents: it runs as a Discord bot and handles the tool_call loop
with an LLM (Ollama / OpenAI-compatible), command processing, and replies.

> **Note:** Conversation history, the active LLM provider, and session memory are **shared
> process-wide**, not split per channel or per user. lilla-core assumes a single owner
> talking to one bot process; it is not built for multi-user or multi-tenant use.

## Requirements

- Python 3.12 or later (3.14 is used for development and as the default runtime)
- MongoDB
- A Discord bot token

## Install and run

```bash
pip install lilla-core

export CONFIG_ROOT=/path/to/config   # the directory holding lilla.yaml
export DISCORD_TOKEN=...
export MONGODB_URI=mongodb://...

python -m lilla_core.bot
```

Put `lilla.yaml` in the `CONFIG_ROOT` directory. See the documentation for how to write
it and how to set up the bot on the Discord side.

## Extensions

Each extension is loaded at startup when its `${CONFIG_ROOT}/extensions/<extension name>/extension.yaml`
exists. An extension without a directory is not loaded. The built-in extensions (the `notes` store
and `memory`) are the exception: they are always loaded, and run with their defaults when they have
no directory. With nothing there, the core runs as a Discord bot with only the built-in extensions. The core decides the load
order from each extension's `requires` (the extensions it depends on), then by name.

```yaml
# ${CONFIG_ROOT}/extensions/google-calendar/extension.yaml
config:            # the extension's settings (optional)
  calendars: []
# module: my_package.my_extension   # required unless it is an official extension
# enabled: false                    # turn it off for now
```

`extension_modules` and the top-level `extensions:` in `lilla.yaml`, and the former
`LILLA_EXTENSIONS` environment variable, have been removed. Startup fails with a message
pointing to the new location if any of them is still present.

An extension subclasses `lilla_core.core.extension.Extension`, overrides only the methods
it needs, and exposes itself from its module as `extension = MyExtension()`.

The official extension pack ships with the core: the Git-backed notes store (`notes`),
long-term memory (`memory`, which needs `notes`), Google OAuth (`google-oauth`), Google Calendar
(`google-calendar`), Google Drive / Sheets (`google-drive`), local file read / write (`files`),
web search and page fetch (`web`), and the diary (`diary`). Official extensions may omit
`module`, and each ships an `extension.yaml` template (the package's `config_template/`).

## Optional decision helper (Jev)

`ask_jev()` in `lilla_core.tool_support.jev` is a thin helper that sends a state and typed
questions (Choice / Score / Noul) to TypeSafe's System One model (Jev) and returns answers with
probabilities. Use it where you need a fast pick from a fixed set of answers, such as a gate
before running a tool or model selection in an LLM resolver. The core does not depend on this
API, and the TypeSafe SDK is not a required dependency. Only code that imports the helper calls
it; the API key comes from an argument or the `TYPESAFE_API_KEY` environment variable. See
[Decision helper (Jev)](https://github.com/tettekai/lilla-core/blob/main/docs/en/jev.md).

## Documentation

- [Documentation index](https://github.com/tettekai/lilla-core/blob/main/docs/en/README.md)
- [Issues](https://github.com/tettekai/lilla-core/issues)

## License

MIT
