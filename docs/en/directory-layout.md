# Directory layout (overview)

> This page is a translation of the [Japanese original](../ja/directory-layout.md). If
> the two differ, the Japanese version is authoritative.

```
src/lilla_core/
├── bot.py                # Discord bot entry point
├── bot_client.py         # Shared module holding the commands.Bot instance
├── core/                 # Config management, the Extension base class, shared utilities
├── commands/             # `!command` implementations (one file per command)
├── handlers/             # Dispatch for Discord events/commands, scheduled tasks, dashboard and shared HTTP servers
├── services/             # tool_call loop, conversation history, system prompt build
├── dashboard/            # SPA for the observability dashboard (static files)
├── ui/ locales/          # Catalogs of user-facing Discord text (ja / en)
├── utils/                # Shared utilities for dates, paths, hashing, etc.
├── loaders/              # Dynamic loading of tools (llm_*.yaml / task_*.yaml)
├── api/                  # LLM client (Ollama / OpenAI-compatible)
├── repository/           # Data persistence to MongoDB
├── builtin_tools/        # Built-in tools shipped with the core (opt-in)
├── extensions/           # Official extension pack (enabled only when ${CONFIG_ROOT}/extensions/<extension name>/extension.yaml exists; the built-in notes / memory are always enabled)
├── tool_support/         # Opt-in helpers for tool implementations
└── testing/              # Test helpers for extension repositories (opt-in)
tests/                    # Unit tests (pytest)
config.example/           # Sample lilla.yaml / logging.yaml
docs/                     # Documentation (ja is authoritative, en is a translation)
```

The config directory you provide (`CONFIG_ROOT`) looks like this.

```
${CONFIG_ROOT}/
├── lilla.yaml            # Core-owned settings
├── logging.yaml          # Logging settings (optional)
├── tools/                # Your tool YAML (llm_*.yaml / task_*.yaml)
└── extensions/           # Extensions to load (directory name = the extension's name)
    └── <extension name>/
        ├── extension.yaml  # Required (module / enabled / config; optional for the built-in notes / memory, config only)
        └── tools/          # Overrides for the tool YAML the extension bundles (optional)
```

See [Extension basics](extensions.md#loading-extensions) for details.

The role of each file and the detailed design are documented in
[`CLAUDE.md`](../../CLAUDE.md).
