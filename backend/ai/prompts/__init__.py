"""Versioned prompt files and the helpers that render them safely.

A prompt file is ``ai/prompts/{name}/v{n}.md``::

    ---
    tier: fast
    temperature: 0.1
    schema: SearchIntent
    ---
    System instructions for this agent.
    === prompt ===
    The user-turn template with {{placeholders}}.

The SHA-256 of the file is recorded on every AgentExecution so a result can be traced to the exact
prompt. External text is only ever inserted through ``untrusted_block``; structured data through
``structured_block``. Placeholders are replaced in one pass, so inserted values are never re-scanned.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, cast

from ai.providers.base import Tier

PROMPTS_DIR = Path(__file__).resolve().parent
PROMPT_MARKER = "=== prompt ==="
_PLACEHOLDER = re.compile(r"\{\{\s*([a-z_][a-z0-9_]*)\s*\}\}")
_NAME = re.compile(r"^[a-z_]{1,40}$")
_ATTR = re.compile(r"[^A-Za-z0-9_.:\-]")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
# Tags our prompts use as delimiters. Copies inside inserted text are defanged.
_DELIMITER_TAGS = re.compile(r"<\s*(/?)\s*(untrusted_content|structured_input|user_request)", re.IGNORECASE)
MAX_UNTRUSTED_CHARS = 6000


class PromptError(ValueError):
    pass


@dataclass(frozen=True)
class Prompt:
    name: str
    version: str
    tier: Tier
    temperature: float
    schema_name: str | None
    system: str
    template: str
    sha256: str

    @property
    def ref(self) -> str:
        return f"{self.name}/{self.version}"

    def render(self, values: Mapping[str, str]) -> str:
        missing = set(_PLACEHOLDER.findall(self.template)) - set(values)
        if missing:
            raise PromptError(f"{self.ref}: missing values {sorted(missing)}")
        return _PLACEHOLDER.sub(lambda m: values[m.group(1)], self.template)


def _front_matter(text: str, ref: str) -> tuple[dict[str, str], str]:
    if not text.startswith("---\n"):
        raise PromptError(f"{ref}: missing front matter")
    end = text.find("\n---\n", 4)
    if end == -1:
        raise PromptError(f"{ref}: unterminated front matter")
    meta: dict[str, str] = {}
    for line in text[4:end].splitlines():
        if line.strip():
            key, sep, value = line.partition(":")
            if not sep:
                raise PromptError(f"{ref}: bad front matter line")
            meta[key.strip()] = value.strip()
    return meta, text[end + 5 :]


@lru_cache(maxsize=32)
def load_prompt(name: str, version: str = "v1") -> Prompt:
    if not _NAME.fullmatch(name) or not re.fullmatch(r"v\d{1,3}", version):
        raise PromptError("Invalid prompt reference.")
    path = PROMPTS_DIR / name / f"{version}.md"
    # Git on Windows checks files out with CRLF line endings; prompts must load the same everywhere.
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    text = raw.decode("utf-8-sig")
    meta, body = _front_matter(text, f"{name}/{version}")
    tier = meta.get("tier", "fast")
    if tier not in ("fast", "standard"):
        raise PromptError(f"{name}/{version}: unknown tier")
    system, sep, template = body.partition(PROMPT_MARKER)
    return Prompt(
        name=name,
        version=version,
        tier=cast(Tier, tier),
        temperature=float(meta.get("temperature", "0.2")),
        schema_name=meta.get("schema") or None,
        system=system.strip(),
        template=template.strip() if sep else "",
        sha256=hashlib.sha256(raw).hexdigest(),
    )


def system_instruction(prompt: Prompt) -> str:
    """The orchestrator's rules first, then the agent's own instructions."""
    base = load_prompt("orchestrator")
    return f"{base.system}\n\n{prompt.system}".strip()


def combined_hash(prompt: Prompt) -> str:
    """Identifies the exact pair of prompt files (orchestrator + agent) used for a call."""
    base = load_prompt("orchestrator")
    return hashlib.sha256(f"{base.sha256}:{prompt.sha256}".encode()).hexdigest()


def request_digest(system: str, prompt: str) -> str:
    """SHA-256 of the full request text. Stored instead of the text itself."""
    return hashlib.sha256(f"{system}\x00{prompt}".encode()).hexdigest()


def _defang(text: str) -> str:
    text = _CONTROL.sub(" ", text)
    return _DELIMITER_TAGS.sub(lambda m: f"[{m.group(1)}{m.group(2)}", text)


def untrusted_block(*, source: str, id: str, text: str, max_chars: int = MAX_UNTRUSTED_CHARS) -> str:
    """Wrap external text (job descriptions, titles, company names) so the model treats it as data.

    Delimiter tags inside the text are defanged so the content cannot close its own block.
    """
    body = _defang(text)
    if len(body) > max_chars:
        body = body[:max_chars] + " [truncated]"
    src, ident = _ATTR.sub("", source)[:40], _ATTR.sub("", id)[:80]
    return f'<untrusted_content source="{src}" id="{ident}">\n{body}\n</untrusted_content>'


def structured_block(data: Any) -> str:
    """Trusted, code-produced data as JSON. ``<`` is escaped so no text inside can form a tag."""
    payload = json.dumps(data, ensure_ascii=False, sort_keys=True, default=str).replace("<", "\\u003c")
    return f"<structured_input>\n{payload}\n</structured_input>"


def user_request_block(text: str) -> str:
    return f"<user_request>\n{_defang(text)}\n</user_request>"


_STRUCTURED = re.compile(r"<structured_input>\n(.*?)\n</structured_input>", re.DOTALL)
_USER_REQUEST = re.compile(r"<user_request>\n(.*?)\n</user_request>", re.DOTALL)


def extract_structured(prompt: str) -> Any:
    """Inverse of ``structured_block`` (used by the mock provider)."""
    match = _STRUCTURED.search(prompt)
    return json.loads(match.group(1)) if match else None


def extract_user_request(prompt: str) -> str:
    match = _USER_REQUEST.search(prompt)
    return match.group(1) if match else ""
