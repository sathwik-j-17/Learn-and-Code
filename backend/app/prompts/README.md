# Prompts

Every prompt the app sends to an LLM lives here as a Markdown file, not as a string in
Python.

```
prompts/
  registry.py        # loader: get_prompt("chat").render(title=..., article=...)
  chat/v1.md         # earlier post-chat prompt (kept as history)
  chat/v2.md         # "Ask this post" research / Q&A assistant (+ follow-up questions)
  study/v1.md        # library / study chat across the radar
  policy/v1.md       # shared scope and safety policy
  summary/v4.md      # layered, type-aware card: TL;DR, key points, use-it-if, facts (JSON output)
  summary/v3.md      # the earlier seven-section card (kept as history)
  deep_dive/v1.md    # "go deeper" text, written only when the reader asks (plain text)
```

## File format

```markdown
---
name: chat                 # must match the folder
version: 1                 # must match the file name (v1.md)
description: One line about what it is for.
variables: title, article  # every {{ placeholder }} used below, nothing else
---
<!-- system -->
Instructions with {{ title }} placeholders.
<!-- user -->                (optional second section)
User message text.
```

- Plain `key: value` front matter, no YAML library. `<!-- system -->` / `<!-- user -->`
  start the message sections. Any other HTML comment is an editor note and is stripped.
- Rendering is strict (missing or undeclared variable raises `PromptError`) and single
  pass (text inserted for a variable is never re-expanded, so article text is safe).
- Files ship inside the Docker image because they sit under `backend/app`.

## Changing a prompt

1. Copy the latest file to `vN+1.md`, edit it, bump `version:`. The loader picks the
   highest version automatically; the old file stays as history and for diffing.
2. **summary**: `PROMPT_VERSION` follows the file version and is part of the summary cache
   key, so a new version regenerates each summary lazily the next time someone opens it.
   Only bump it when the wording or schema really changes. The type template (which fact
   labels to ask for per paper, model, repo, news or discussion item) lives in
   `app/domain/card.py` and is passed in as prompt variables.
3. **deep_dive** is generated on request and stored on the cached summary, so it is written
   at most once per summary. **chat** is not cached, so a new version takes effect on deploy.
4. `tests/test_prompts.py` loads every version of every prompt and checks the variables.

## Why the chat prompt looks the way it does

The first version told the model to answer "using ONLY the source text" and to "say that the
post does not cover it" otherwise. Feed items are often just a headline plus a short
teaser, so almost every question was out of scope and the model refused. The current prompt
makes the article the primary source but lets the model use general knowledge, in a
paragraph labelled "Beyond the article:", and forbids refusing. A cheap guard in
`application/chat.py` regenerates once if a short refusal still slips through.
