"""Prompt registry: load versioned Markdown templates from ``app/prompts/<name>/v<N>.md``.

Why files instead of Python strings: prompts get reviewed and diffed like prose, a change
ships as a new ``vN.md`` (so old versions stay readable and cache keys can follow the
version), and non-Python readers can edit them. No dependencies: a template is

    ---
    name: chat
    version: 1
    description: One line about what the prompt is for.
    variables: title, source_name
    ---
    <!-- system -->
    Text with {{ title }} placeholders.
    <!-- user -->
    Optional user message with {{ source_name }}.

* The front matter is plain ``key: value`` lines (no YAML library needed).
* ``<!-- system -->`` and ``<!-- user -->`` start the message sections (user is optional).
* ``{{ name }}`` is replaced in a single pass, so text inserted for one variable (e.g. an
  article that happens to contain ``{{ x }}``) is never expanded again.
* Rendering is strict: a missing or undeclared variable raises ``PromptError``.
"""

import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path

PROMPTS_DIR = Path(__file__).resolve().parent

_VERSION_FILE = re.compile(r"^v(\d+)\.md$")
_SECTION = re.compile(r"^<!--\s*(system|user)\s*-->\s*$", re.MULTILINE)
_PLACEHOLDER = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")
_COMMENT = re.compile(r"<!--(?!\s*(?:system|user)\s*-->).*?-->", re.DOTALL)


class PromptError(ValueError):
    """A prompt template is missing, malformed, or rendered with the wrong variables."""


@dataclass(frozen=True)
class RenderedPrompt:
    name: str
    version: str
    system: str
    user: str


@dataclass(frozen=True)
class PromptTemplate:
    name: str
    version: str  # e.g. "v3"
    description: str
    variables: tuple[str, ...]
    system: str
    user: str = ""

    def render(self, **values: str) -> RenderedPrompt:
        declared = set(self.variables)
        missing = declared - values.keys()
        unknown = values.keys() - declared
        if missing or unknown:
            raise PromptError(
                f"prompt {self.name}/{self.version}: "
                f"missing variables {sorted(missing)}, unknown variables {sorted(unknown)}"
            )

        def fill(text: str) -> str:
            return _PLACEHOLDER.sub(lambda m: str(values[m.group(1)]), text)

        return RenderedPrompt(
            name=self.name,
            version=self.version,
            system=fill(self.system).strip(),
            user=fill(self.user).strip(),
        )


def parse_template(source: str, *, name: str, version: str) -> PromptTemplate:
    """Parse one template file's text (exposed for tests)."""
    lines = source.lstrip().split("\n")
    if not lines or lines[0].strip() != "---":
        raise PromptError(f"prompt {name}/{version}: missing front matter")
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    except StopIteration:
        raise PromptError(f"prompt {name}/{version}: front matter is not closed") from None

    meta: dict[str, str] = {}
    for line in lines[1:end]:
        if line.strip():
            key, sep, value = line.partition(":")
            if not sep:
                raise PromptError(f"prompt {name}/{version}: bad front matter line {line!r}")
            meta[key.strip()] = value.strip()
    if meta.get("name") != name or meta.get("version") != version.removeprefix("v"):
        raise PromptError(
            f"prompt {name}/{version}: front matter name/version "
            f"({meta.get('name')}/{meta.get('version')}) does not match the file location"
        )
    variables = tuple(v.strip() for v in meta.get("variables", "").split(",") if v.strip())

    body = _COMMENT.sub("", "\n".join(lines[end + 1 :]))
    parts = _SECTION.split(body)
    if parts[0].strip() or len(parts) < 3:
        raise PromptError(f"prompt {name}/{version}: needs a <!-- system --> section first")
    sections: dict[str, str] = {}
    for role, text in zip(parts[1::2], parts[2::2], strict=True):
        if role in sections:
            raise PromptError(f"prompt {name}/{version}: duplicate {role} section")
        sections[role] = text.strip()
    if not sections.get("system"):
        raise PromptError(f"prompt {name}/{version}: empty system section")

    used = set(_PLACEHOLDER.findall("\n".join(sections.values())))
    if used != set(variables):
        raise PromptError(
            f"prompt {name}/{version}: placeholders {sorted(used)} do not match "
            f"declared variables {sorted(variables)}"
        )
    return PromptTemplate(
        name=name,
        version=version,
        description=meta.get("description", ""),
        variables=variables,
        system=sections["system"],
        user=sections.get("user", ""),
    )


def available_versions(name: str, root: Path = PROMPTS_DIR) -> list[int]:
    folder = root / name
    if not folder.is_dir():
        return []
    found = (_VERSION_FILE.match(p.name) for p in folder.iterdir())
    return sorted(int(m.group(1)) for m in found if m)


@cache
def get_prompt(name: str, version: str | None = None) -> PromptTemplate:
    """Load ``name`` at ``version`` (e.g. "v2"); default is the highest version on disk."""
    versions = available_versions(name)
    if not versions:
        raise PromptError(f"unknown prompt {name!r}")
    chosen = version or f"v{versions[-1]}"
    path = PROMPTS_DIR / name / f"{chosen}.md"
    if not path.is_file():
        raise PromptError(f"prompt {name!r} has no version {chosen!r} (have {versions})")
    return parse_template(path.read_text(encoding="utf-8"), name=name, version=chosen)


def list_prompts() -> dict[str, list[int]]:
    """Every prompt name with its available versions."""
    return {
        p.name: available_versions(p.name)
        for p in sorted(PROMPTS_DIR.iterdir())
        if p.is_dir() and not p.name.startswith("__")
    }
