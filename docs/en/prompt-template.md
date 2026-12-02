# Prompt templates (Jinja2)

> This page is a translation of the [Japanese original](../ja/prompt-template.md). If the two
> differ, the Japanese version is authoritative.

The body of a prompt written by the operator is expanded as a Jinja2 template each time it is
used, and then passed to the LLM. There is a single expansion routine
(`lilla_core.services.prompt_template.render_template()`), so every prompt is expanded by the
same rules.

## What is expanded and what is not

Only prompts written by the operator are expanded.

| Prompt | Variables passed in addition to the common variables and functions (below) |
|--------|------------------|
| `prompt.system` / `prompt.conversation` / `prompt.discord` | None |
| An LLM provider's `prompt` ([Per-provider additions](llm-provider-prompt.md)) | None |
| `prompt` of `llm_expert` ([Tool contracts](tools.md)) | None |
| `prompt` of `task_scheduled_llm` ([Scheduled runs](scheduled-llm.md)) | None |
| The text returned by an extension's `client_prompt_providers()` | None |
| A skill's body (`!skill` and `llm_load_skill`; [Skills](skills.md)) | None |
| An extension's prompt ([Defaults and overrides](extension-prompt.md)) | `settings` |

The following are data and are not expanded (a `{{` inside them is passed through as it is).

- Conversation history, user memos, channel notes, tool results, and replies from external agents
- The additional instruction of `!skill` (user input), and skill names and descriptions (the skill list)
- Fixed wording written in code

## Common variables and functions

The following variables and functions can be used in every prompt.

| Name | Contents |
|------|----------|
| `current_hour` | The current date and time in `ui.timezone` ([Timezone](timezone.md)) as `YYYY-MM-DD HH:xx` (e.g. `2026-11-14 20:xx`). No weekday is added |
| `notes(path)` | The body of a file in the notes store `notes` ([Notes store](notes.md)) (see "Reading notes" below) |

Minutes are hidden and only the hour is shown so that the system prompt changes only once an hour,
letting the LLM side's prompt cache work (the same idea as the current time in the conversation
history). In `task_scheduled_llm`, the reference time is that task's run time.

```markdown
It is now {{ current_hour }}. Let me know if there is anything to finish today.
```

## Reading notes (`notes()`)

`notes("path")` inserts the body of a file in the notes store `notes` at that point. The path is a
notes path (a `/`-separated relative path such as `memory/core.md`). The latest content is read on
every expansion.

```markdown
{% if notes("memory/core.md") %}
## 覚えていること
{{ notes("memory/core.md") }}
{% endif %}
```

- If the file does not exist, the result is an empty string (so you can refer to notes that have
  not been created yet). Directories in notes do not exist as files, so pointing at a directory also
  gives an empty string (a WARNING is logged so you can notice the mistake)
- Only files can be read; writing is not possible. A path that does not match the notes path rules
  (`..`, a leading `/`, etc.; nothing outside notes can be pointed at) or a read failure causes the
  expansion to fail (see "When it fails" below)
- If the body exceeds 100,000 characters, it is truncated there and a WARNING is logged
- `{{` and the like inside the body are not expanded again
- Writing the same path twice in the same template reads it twice (using it for a condition and
  the body, as in the example above, is not a problem)

**Caution:** The body that is read goes into the system prompt and the like as it is. It also
includes text written by the LLM's tool (`llm_notes_write`), nightly tasks, and pushes to
`/notes.git`, so decide which notes to include on the premise that the text inside may be treated as
instructions. If you want the body read as "information, not instructions", wrap it in a tag on the
template side and say so. Also note that the body is sent to the LLM on every conversation.

## Removing tags (`strip_tag`)

The filter `strip_tag("tagname")` removes tags of the form `<tagname>` / `<tagname attributes>` /
`</tagname>` from the value (replacing them with an empty string). Use it when you wrap loaded text
in a tag, so that a tag inside the text cannot close the wrapper and escape it.

```markdown
<memo>
{{ notes("user/memo.md") | strip_tag("memo") }}
</memo>
```

- The tag name is case-insensitive, and whitespace after `<` and before / after `/` is ignored
  (`</Memo >` is removed too). A partial form with no `>` on the same line (just `</memo`) has the
  part up to the tag name removed (the text after it is not deleted)
- Nested forms where removal creates a new tag (such as `</me</memo>mo>`) are removed repeatedly until no tag remains
- A tag name followed by letters, digits, `_` or `-` (such as `<memo_extra>`) is treated as a
  different tag and kept. The word `memo` without `<` is not rewritten either
- When tags are removed, the count is logged at WARNING (so you can notice that tags had slipped into the text)
- The tag name must start with a letter and contain only letters, digits, `_` and `-`. Anything
  else causes the expansion to fail

## Writing rules

- You can use normal Jinja2 syntax (`{{ name }}`, `{% if %}`, `{% for %}`, filters, and so on).
  Expansion runs in a sandbox, and a template cannot reach Python attributes or modules. Since
  the output is not HTML, autoescaping is off
- An undefined name (a typo, or the retired `{{now}}`, etc.) is not turned into an empty string;
  it fails
- A trailing newline of the body is kept (a body with no template syntax is unchanged by
  expansion)
- To write `{{` / `{%` / `{#` literally, wrap it in `{% raw %}…{% endraw %}`

## When it fails

When expansion fails (a syntax error, an undefined name, etc.), a WARNING log that includes which
prompt it was is written, and the **body before expansion is used as it is**. The conversation or
task does not stop.

Only for skills, saving on the dashboard's Skills page trial-expands with the current time and
refuses to save with a 400 if it cannot be expanded (a trial expansion can only check the
branches it takes). For the save-time check of an extension prompt override, see
[Extension default prompts and overrides](extension-prompt.md). In these two input fields of the
dashboard, you can check the result of the same trial expansion while typing
([Jinja2 template input field](dashboard.md#jinja2-template-input-field)). Prompts read from
files have no save-time check, so check the WARNING in the log after rewriting them.

## Migrating from `{{now}}`

The former `task_scheduled_llm` replaced `{{now}}` in the prompt with the run time as
`YYYY-MM-DD HH:MM`. That replacement is gone, and `{{now}}` now fails expansion as an undefined
name (a WARNING is logged and the prompt is passed to the LLM with `{{now}}` left in).

Rewrite `{{now}}` to `{{ current_hour }}`. Minutes are no longer included. Also check whether
existing prompts contain `{{` / `{%` / `{#` as literal text, and if so wrap them in `{% raw %}` or
change the wording.

```sh
grep -rnE '\{\{|\{%|\{#' "$CONFIG_ROOT/prompt" "$CONFIG_ROOT/tools"
```
