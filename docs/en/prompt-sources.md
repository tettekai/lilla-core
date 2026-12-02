# Prompt sources (source spec)

> This page is a translation of the [Japanese original](../ja/prompt-sources.md). If the two
> differ, the Japanese version is authoritative.

`prompt.system` / `prompt.conversation` / `prompt.discord`, the `prompt` of LLM providers, the
`prompt` of `task_scheduled_llm` / `llm_expert`, and so on do not take the text written directly in
YAML; instead, where to read it from is given as a **source spec**. All of them go through
`load_text_resources` in `lilla_core.utils.resource_loader` and are read by the same rules.

## Syntax

| Syntax | What is read |
|--------|--------------|
| `file:<path>` | One file |
| `dir:<path>` | The `.md` / `.txt` files **directly** in the directory, joined in ascending file name order (not recursive; other extensions are ignored) |

- When several are listed, they are joined in the order written (the trailing newline of each element
  is removed and they are joined with a single newline)
- A value without `file:` / `dir:` fails
- `${config_root}` expands to the `CONFIG_ROOT` directory
- When the path starts with `$notes`, it is read from the [notes store (notes)](notes.md) instead of
  the disk (see below)

```yaml
prompt:
  system:
    - dir:${config_root}/prompt/system
    - file:$notes/memory/core.md
```

## When it is read, and what happens when it is missing

- The text is not cached at startup. It is re-read every time the system prompt of a conversation or
  task is assembled, so edits to files or notes take effect from the next conversation or task
  without a restart
- If a `file:` file does not exist, that element becomes empty
- If a `dir:` directory does not exist (or is not a directory), it becomes empty
- Even if the whole prompt ends up empty, startup does not fail
- The text read is expanded as a Jinja2 template ([Prompt templates](prompt-template.md))

## Reading from notes

When what follows `file:` / `dir:` starts with `$notes` or `$notes/`, it is read as a logical path of
the storage `notes` (`get_file_storage("notes")` of the
[common storage interface](file-storage.md)). Like `${config_root}`, `$notes` is a placeholder, not
a real path on disk.

```yaml
prompt:
  system:
    - file:$notes/memory/core.md       # one note
    - dir:$notes/memory/personal       # .md / .txt directly inside, in ascending file name order
```

- Whitespace right after the prefix makes no difference (`file: $notes/...`)
- It can be mixed with disk specs, and everything is joined in the order written
- The joining rules (`.md` / `.txt` directly inside, ascending file name order, not recursive) and
  becoming empty when missing are the same as for `file:` / `dir:` on disk
- The path after `$notes` is validated by the notes path rules ([Path rules](notes.md#path-rules)).
  `..`, a leading `/`, empty elements (`a//b`), `.` and so on are not silently skipped as missing but
  are an **error** (conversations and tasks that use that prompt fail)
- When reading itself is not possible, such as when the notes repository cannot be opened, or when
  the storage `notes` does not exist, the element becomes empty and a WARNING is logged (startup and
  conversations are not stopped)
- The core only knows that "`$notes` is the storage `notes`". It has nothing to do with which
  extension uses which path

The contents of a note go into the system prompt as is. Pointing at a note that mixes in text brought
in from outside can become a path for instructions to slip into every conversation (prompt
injection), so be careful about who writes the notes you point at and how.

From inside a template you can also use the function `notes()`
([Prompt templates](prompt-template.md#reading-notes-notes)). Use a source spec to make a whole prompt
element a note, and `notes()` to insert one in the middle of the text or include one conditionally
(including places where a source spec cannot be written, such as extension prompts and skills).

## Using it from code

`load_text_resources` is an async function.

```python
from lilla_core.utils.resource_loader import load_text_resources

text = await load_text_resources(["file:$notes/memory/core.md"])
```

The `AppConfig` prompts are also read with async functions (`await get_config().load_system_prompt()` /
`load_conversation_prompt()` / `load_discord_client_prompt()`). Providers of an extension's
`client_prompt_providers()` may be async functions as well as sync functions, and can await
`load_text_resources` inside.
