# Security Policy

## Supported versions

Security fixes are accepted against the default branch (`main`). There is no long-term support window yet while the project is in early `0.x`.

## Reporting a vulnerability

Please **do not** open a public GitHub issue for security problems.

Prefer one of these:

1. [GitHub private vulnerability reporting](https://github.com/tettekai/lilla-core/security/advisories/new) for this repository (enable "Private vulnerability reporting" in repo settings if the link is unavailable)
2. Contact the maintainer via GitHub: [@tettekai](https://github.com/tettekai)

Include enough detail to reproduce the issue (affected version or commit, steps, impact). We will aim to respond within a reasonable time and coordinate a fix before any public disclosure.

## Scope notes

`lilla-core` talks to Discord and LLMs and can run tools configured by the host application. Treat bot tokens, API keys, and MongoDB URIs as secrets. Never commit real credentials. Prompt-injection and tool-abuse risks depend heavily on how the host wires tools and permissions; reports in that area are welcome.

The observability dashboard listens on `dashboard.host:dashboard.port` (`0.0.0.0:8765` by default) and has no enable/disable flag: if the bot runs, the dashboard is up. It is an admin UI protected by a password. While no password is registered, `POST /api/setup` is the bootstrap for choosing one and only accepts a one-time setup token that the bot generates at startup and prints once to its log as a WARNING (it is never embedded in the page or returned by an unauthenticated API). Reaching the port alone therefore cannot claim the admin password, but anyone who can read the bot's log can. The token is discarded once the password is registered (after that `/api/setup` is blocked with 403), and a restart before setup issues a new one. Do not expose that port to a public network — put an access control in front of it, or set `dashboard.host` to `127.0.0.1` — and register the password as soon as the bot is up. Routes under `/oauth/{extension name}`, which extensions declare through `dashboard_public_routes()`, are served outside the auth middleware by design; validating `state` (or the equivalent) is the declaring extension's responsibility.

The shared HTTP server for machine-facing clients listens on `http.host:http.port` (`0.0.0.0:8080` by default) and, like the dashboard, has no enable/disable flag. It is deny-by-default: every route other than `GET /` (a liveness check that returns only `{"status": ...}`) and the routes an extension explicitly declares `public` or `deferred` through `http_routes()` requires a Bearer token from the `client_tokens` collection, which stores SHA-256 hashes only. `POST /api/tools/call` and `POST /api/runtask` can run tools, so treat tokens like passwords and reissue with the same label if one leaks. Whether an extension's route is public is the declaring extension's decision; the core does not second-guess it.

`CONFIG_ROOT` and every tool directory (`paths.tool_root`, each extension's `tool_roots()`, and `${CONFIG_ROOT}/tools`) are trusted at the same level as the extension modules listed in `extension_modules` in `lilla.yaml`: anyone who can write there can run arbitrary code in the bot process. There is no allow-list for tool paths on top of that; the loaders only check that a resolved tool file still lies under one of those directories. Protect those directories with file-system permissions. A tool referenced by import path (`type: some_package.tools.x`) is loaded from the installed package with a regular `import`, so installed packages are trusted at the same level as extension modules.
