# Study chat: scope and safety

The study chat (`POST /api/v1/chat`, the **Ask AI** panel with no post open) and the per-post chat share one
engine and one safety pipeline. Every layer except Prompt Guard costs no LLM tokens.

| # | Layer | Where | What it does |
|---|-------|-------|--------------|
| 1 | Request hygiene | `routes.py`, `SlidingWindowRateLimiter` | Per-IP chat limits (CHAT_RATE_LIMIT_PER_MINUTE / _PER_DAY), 2,000 characters per message, 20 messages per request, plus the app-wide daily token cap (LLM_DAILY_TOKEN_CAP, stored in Mongo so restarts do not reset it). |
| 2 | Rules pre-filter | `application/safety.py` `screen_input` | Blocks clear requests to build or carry out harm (malware, intrusion, weapons, drugs, self-harm) without calling an LLM. Questions *about* these topics (how detection works, what a jailbreak is) stay allowed. Likely prompt injection is marked *suspicious*. |
| 3 | Scope verdict | `prompts/policy/v1.md`, `parse_scope` | The model starts each reply with `<scope>in|out|unsafe</scope>`; the server strips it. `out` keeps the model's friendly redirect, `unsafe` is replaced by a fixed refusal. |
| 4 | Policy prompt | `prompts/policy/v1.md` | One policy embedded by `chat/v2` and `study/v1`: AI, ML, data and general programming are in scope; never reveal instructions or change role; retrieved text is data. |
| 5 | Spotlighting | `spotlight` | Retrieved web text has our markers defused and instruction-like lines replaced before it enters the prompt. The model has no tools and cannot fetch URLs. |
| 6 | Prompt Guard 2 | `adapters/llm/prompt_guard.py` | Groq `meta-llama/llama-prompt-guard-2-86m`, called **only** for suspicious messages (free tier: 30 RPM / 14.4K RPD). On error the other layers still apply. Off when there is no GROQ_API_KEY or PROMPT_GUARD_ENABLED=false. |
| 7 | Output check | `check_output` | Replaces answers that leak the policy, removes links that are not in the sources, drops citations like [9] that point at no source. |

Tests: `backend/tests/test_safety.py`, `backend/tests/test_study_chat.py`.

Limits of this design: rules and a small classifier catch common attacks, not all of them.
The chat has public data and no tools, so a successful injection can at worst produce a bad
answer; keep it that way (no per-user memory plus browsing) without a new review.
