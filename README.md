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

List module import paths under the top-level `extension_modules` key in `lilla.yaml` and
they are loaded as extensions at startup. The core decides the load order from each
extension's `requires` (the extensions it depends on), so the order you write them in does
not matter. Leave it unset and the core runs on its own as a Discord bot.

```yaml
extension_modules:
  - google_oauth
  - google_calendar
  - diary
```

The former `LILLA_EXTENSIONS` environment variable has been removed. Startup fails if it is
still set, so move a value such as `LILLA_EXTENSIONS=google_oauth,google_calendar,diary` into
`lilla.yaml` in the form above.

An extension subclasses `lilla_core.core.extension.Extension`, overrides only the methods
it needs, and exposes itself from its module as `extension = MyExtension()`.

Google OAuth (`lilla_core.extensions.google_oauth`), Google Calendar
(`lilla_core.extensions.google_calendar`), Google Drive / Sheets
(`lilla_core.extensions.google_drive`), and local file read / write (`lilla_core.extensions.files`)
ship with the core as an official extension pack. Each is
loaded only when listed in `extension_modules`.

The Git-backed notes store (`notes`) is a built-in feature and is always enabled, without
listing it in `extension_modules` (LLM tools, the dashboard "Notes" page, and the `notes` storage).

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
