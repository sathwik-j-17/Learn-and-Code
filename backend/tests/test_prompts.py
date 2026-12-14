import pytest

from app.adapters.llm.prompts import (
    PROMPT_VERSION,
    build_deep_dive_prompt,
    build_summary_prompt,
)
from app.application.chat import build_chat_system_prompt
from app.domain.enums import ItemKind
from app.prompts import PromptError, get_prompt, list_prompts
from app.prompts.registry import parse_template

_TEMPLATE = """---
name: demo
version: 2
description: Demo.
variables: who, what
---
<!-- a note for editors that never reaches the model -->
<!-- system -->
You help {{ who }}.
<!-- user -->
Explain {{ what }}.
"""


def test_every_shipped_prompt_loads_in_every_version():
    prompts = list_prompts()
    assert {"chat", "summary", "deep_dive"} <= prompts.keys()
    for name, versions in prompts.items():
        assert versions, name
        for number in versions:
            template = get_prompt(name, f"v{number}")
            assert template.system
            assert template.version == f"v{number}"


def test_default_is_latest_version():
    assert get_prompt("summary").version == f"v{max(list_prompts()['summary'])}"
    assert PROMPT_VERSION == get_prompt("summary").version


def test_parse_and_render_sections():
    template = parse_template(_TEMPLATE, name="demo", version="v2")
    assert template.variables == ("who", "what")
    rendered = template.render(who="engineers", what="RAG")
    assert rendered.system == "You help engineers."
    assert rendered.user == "Explain RAG."
    assert "note for editors" not in rendered.system + rendered.user


def test_render_is_strict_and_single_pass():
    template = parse_template(_TEMPLATE, name="demo", version="v2")
    with pytest.raises(PromptError):
        template.render(who="x")  # missing 'what'
    with pytest.raises(PromptError):
        template.render(who="x", what="y", extra="z")  # undeclared
    # Text inserted for one variable is never expanded again.
    rendered = template.render(who="{{ what }}", what="RAG")
    assert rendered.system == "You help {{ what }}."


@pytest.mark.parametrize(
    "source",
    [
        "no front matter",
        "---\nname: demo\nversion: 2\n---\n<!-- system -->\nHi {{ x }}",  # undeclared var
        "---\nname: demo\nversion: 2\nvariables: x\n---\n<!-- system -->\nHi",  # unused var
        "---\nname: other\nversion: 2\n---\n<!-- system -->\nHi",  # name mismatch
        "---\nname: demo\nversion: 2\n---\nText without a section marker",
    ],
)
def test_malformed_templates_are_rejected(source: str):
    with pytest.raises(PromptError):
        parse_template(source, name="demo", version="v2")


def test_unknown_prompt_or_version():
    with pytest.raises(PromptError):
        get_prompt("nope")
    with pytest.raises(PromptError):
        get_prompt("chat", "v999")


def test_chat_prompt_is_a_research_assistant_not_a_refuser():
    system = build_chat_system_prompt("My Title", "https://e.com/p", "Blog", "Body {{ not_a_var }}")
    assert "research assistant" in system
    assert "Beyond the article:" in system
    assert "<follow_ups>" in system
    assert "ONLY" not in system  # the old "answer ONLY from the source" rule is gone
    assert "My Title" in system and "https://e.com/p" in system
    assert "Body {{ not_a_var }}" in system  # article text is inserted verbatim
    assert system.index("Beyond the article:") < system.index("<article>")


def test_summary_prompt_contains_item_and_truncates():
    prompt = build_summary_prompt("T", "https://e.com", "Src", "x" * 7000)
    assert "Title: T" in prompt.user and "Source: Src" in prompt.user
    assert prompt.user.endswith("[truncated]")
    assert "`tldr`" in prompt.system and "`key_points`" in prompt.system
    assert "research paper" not in prompt.system  # default type is news


def test_summary_prompt_uses_the_type_template_and_known_facts():
    prompt = build_summary_prompt(
        "T", "https://e.com", "Src", "text", kind=ItemKind.PAPER, known={"Upvotes": "14"}
    )
    assert "research paper" in prompt.system
    assert "Best result" in prompt.system and "Licence" not in prompt.system
    assert "Upvotes: 14" in prompt.user


def test_deep_dive_prompt_wraps_the_article_as_untrusted_data():
    prompt = build_deep_dive_prompt("T", "Src", "Body {{ x }}", ItemKind.REPO)
    assert "code repository" in prompt.system
    assert "<article>\nBody {{ x }}\n</article>" in prompt.system
