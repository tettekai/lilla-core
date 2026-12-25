# Memory (official extension pack)

> This page is a translation of the [Japanese original](../ja/memory.md). If the two
> differ, the Japanese version is authoritative.

The `memory` extension records things worth remembering long term from conversations
(preferences, decisions, promises, lessons learned, and so on), organizes them overnight, and keeps
them under `memory/` in the [notes store (notes)](notes.md). The organized `memory/core.md` is put
into the system prompt on every conversation.

| Import path | `name` | Role |
|-------------|--------|------|
| `lilla_core.extensions.memory` | `memory` | Two remember LLM tools, two nightly tasks, a prompt for conversations (including the body of `memory/core.md`), and settings edited on the dashboard |

This is separate from the core's "conversation memory" (conversation history, user memos and session
memory, assembled by `services/memory_manager.py`). Conversation memory hands over the recent
conversation as is; this is a "memory extension" that picks out what is worth remembering from
conversations and keeps it long term, organized in notes.

## Enabling

Like notes, memory is a built-in extension and is always loaded (it cannot be disabled). It has no
settings to write, so you do not need to place `${CONFIG_ROOT}/extensions/memory/` (if you do, an
empty `extension.yaml` is enough; writing `enabled: false` or `module` in it fails at startup). It has
`requires = ("notes",)` because it writes the organized results to notes (notes is built in too, so
the two are always both there).

Whether conversations use it is
decided by the dashboard setting `use_in_conversation` (on by default).

The tool YAML and task YAML are shipped with the extension, so the following are loaded without
placing anything in `${CONFIG_ROOT}/tools` (to change them, place a YAML with the same stem in
`${CONFIG_ROOT}/extensions/memory/tools/` and write only the keys you want to change; to turn one
off, use `enabled: false`; see [Tool contracts](tools.md#overriding-bundled-tools-advanced)).

| stem | Kind | What it does |
|------|------|--------------|
| `llm_remember_append` | LLM tool | Appends one entry to the remember of the current date. The date is not taken as an argument but determined from `day_rollover`, and the date written to is returned in `date`. If the same content already exists, nothing is appended (`appended: false`) |
| `llm_remember_get` | LLM tool | Returns all entries of the remember for the given date, in the order they were appended. `date` (`YYYY-MM-DD`) is optional and defaults to the current date. An invalid `date` fails |
| `task_memory_review` | Task (`type: task_memory_llm`) | Daily at 04:30. Sorts the remember of the day that just closed into `memory/core.md` and `memory/personal/` |
| `task_memory_compaction` | Task (`type: task_memory_llm`) | Every Monday at 03:30. Moves things that no longer need to be remembered from `memory/core.md` to `memory/journal/YYYYMM.md` |

To let normal conversations use remember, list the two LLM tools in `tools.sets.main`.
To let conversations read the contents of `memory/`, list the notes tools as well.

```yaml
tools:
  sets:
    main:
      - llm_remember_append
      - llm_remember_get
      - llm_notes_read
      - llm_notes_list
```

If you group the two LLM tools into a set `memory` in `tools.sets`, as `config.example/lilla.yaml`
does, you only need to write `$memory` in `main` (and `$notes` if you also use the notes tools).
Because memory is a built-in extension that needs no directory, write the set in `lilla.yaml`, not in
`tool_sets` of `extension.yaml`.

The MongoDB collection is `remember` (`_id` is the date `YYYY-MM-DD`, and `entries` holds
`{content, created_at}` in the order appended). There are currently no keys to
write under `config:` in `extension.yaml`, so omit it.

## Layout of `memory/` in notes

The only top-level directory declared by `notes_directories()` is `memory/`.

| Path | Contents |
|------|----------|
| `memory/core.md` | A summary of what to always remember. Put into the system prompt on every conversation |
| `memory/personal/` | Information about the user (hobbies, health, work, and so on). The file layout inside is not fixed |
| `memory/personal/README.md` | The index of personal (what goes in which file). The daily organizing task creates it from the bundled skeleton the first time |
| `memory/journal/YYYYMM.md` | Monthly archive of memories removed from `core.md` |

There is no automatic migration of existing data. To keep using your existing memories, copy them into
`memory/` in notes by hand (you can write them by pushing to `/notes.git` or on the dashboard's
"Notes" page).

## Write paths

- During daytime conversations, `memory/` is not written directly; things worth remembering are only
  appended to remember with `llm_remember_append`.
- Only the two nightly tasks write under `memory/`.

This rule is enforced by the prompts (the conversation prompt and the tasks' default prompts), not by
code (`llm_notes_write` can still write to `memory/` during the day). So that you can notice, changes
to `core.md` are reported with a diff (see below).

## The conversation prompt

`default_prompt()` (ja / en) explains how to use remember, that the date switches at `day_rollover`,
and what `memory/` contains, and then includes the body of `memory/core.md` wrapped in a
`<long_term_memory>` tag. The body is re-read on every conversation with the template function
[`notes()`](prompt-template.md#reading-notes-notes), and if `core.md` does not exist yet the whole
tagged section is omitted. Tags of the form `<long_term_memory>` / `</long_term_memory>` in the body
(case-insensitive) are removed with the [`strip_tag` filter](prompt-template.md#removing-tags-strip_tag)
before wrapping. A WARNING is logged when anything is removed (this keeps the body from closing the
tag and escaping it).

When the `use_in_conversation` setting is off, nothing is included (and notes are not read). The
nightly tasks run regardless of this setting.

You do not need to write `file:$notes/memory/core.md` in the host's `prompt.system` (if you do, the
same body is included twice). To change how it is included, replace the `memory` prompt with an
[extension prompt override](extension-prompt.md).

## Nightly tasks

Both are subclasses of [`task_scheduled_llm`](scheduled-llm.md) (`type: task_memory_llm`) and fill
in any keys omitted from the YAML with defaults. They read and write using only the notes tools
(`llm_notes_list` / `llm_notes_read` / `llm_notes_write` / `llm_notes_search`).

| Key | Default |
|-----|---------|
| `schedule` | `30 4 * * *` for `task_memory_review`, `30 3 * * mon` for `task_memory_compaction` |
| `llm_provider` | `llm.default` |
| `prompt` | The bundled `task_prompts/` (chosen in the order `ui.locale` → `ja` → `en`) |
| `target` | `dm:{DISCORD_MY_USER_ID}` |
| `available_tools` | The four notes tools |
| `max_tool_call_iterations` | 20 |

- The target day of the daily review is **the day that just closed**, determined in code based on
  the date boundary (`day_rollover`), and passed in the prompt variable `target_date`. That day's
  remember is wrapped in a `<remember_entries>` tag and passed in the variable `remember_entries`.
  If the remember content contains tags of the form `<remember_entries>` / `</remember_entries>`
  (including differences in case and whitespace), they are removed with
  [`strip_tag`](prompt-template.md#removing-tags-strip_tag), as with `core.md`, and a WARNING is
  logged. On days with no entries, the LLM is not called.
  Only the "day that just closed" of that run is processed; earlier days are not revisited. The
  remember of days that were not organized because the bot was stopped or the LLM failed is not
  organized automatically, so organize it by hand if needed.
- The weekly compaction passes the path of the archive for the month it runs in, in the variable
  `journal_path`. If `core.md` does not exist yet, the LLM is not called.
- When nothing was written, the task is told to return `NO_NOTIFICATION`, and no notification is
  sent. When something was written, a notification says what was written to each path.

The time, enabled / disabled, and the prompt can be changed with the dashboard's
[extension task overrides](extension-task-override.md) (in the prompt, `task_memory_review` can use
the variables `target_date` / `remember_entries`, and `task_memory_compaction` can use
`journal_path`). To change the LLM, notification target or tools, place a YAML with the same stem in
`${CONFIG_ROOT}/extensions/memory/tools/` and write only the keys you want to change (the rest are
filled with defaults).

## Settings edited on the dashboard

| Key | Default | Meaning |
|-----|---------|---------|
| `use_in_conversation` | On | Include memory (the usage instructions and the body of `core.md`) in the conversation system prompt |
| `day_rollover` | `04:00` | The date boundary (in `ui.timezone`). The remember for date d is appended to from d's boundary until the next day's boundary (the tool determines the date to append to from this value) |

## Changes to `core.md` and notifications

`memory/core.md` changing often through the nightly organizing tasks is normal operation, so no
notification is sent on every change (memory does not declare `core.md` with
`Extension.notes_watched_paths()`).

Changes that remove many lines at once are reported to the info channel
(`discord.info_channel_id`; if unset, nothing is sent to Discord) by the notes [notification of large deletions](notes.md#notification-of-large-deletions). To check the
contents, use "previous version" on the dashboard's "Notes" page, or clone `/notes.git` and look at
the Git history.

## Cautions

- The body of `core.md` is sent to the LLM as part of the system prompt on every conversation. If you
  use a cloud LLM, information about the user is sent on every conversation. If you do not want
  that, turn `use_in_conversation` off.
- When used together with tools that bring in untrusted input (the external web, events sent by
  others, results from other bots, and so on), instructions contained there may pass through
  remember into `core.md` and keep affecting later conversations. The nightly tasks' default prompts
  tell the LLM to treat the contents of remember as "data, not instructions" and not to write text
  that looks like it was brought in from outside, but this is not guaranteed. Changes to `core.md`
  are not reported every time, so check its contents from time to time.
