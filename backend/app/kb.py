"""Loads the Knowledge Base and splits it into sections that answers can cite."""
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

KB_PATH = Path(__file__).resolve().parent.parent / "kb" / "knowledge_base.md"

CONTACT = "WhatsApp +91 99490 14298 or support@alumnx.com"


@dataclass(frozen=True)
class Section:
    id: str
    title: str
    text: str


def split_sections(markdown: str) -> dict[str, Section]:
    """Give every heading a short id (S1, S2...) and keep its parent headings in the title."""
    sections: dict[str, Section] = {}
    parents: dict[int, str] = {}
    for part in re.split(r"^(?=#{1,3} )", markdown, flags=re.M):
        match = re.match(r"(#{1,3}) (.+)\n?", part)
        if not match:
            continue
        level, heading = len(match[1]), match[2].strip()
        parents = {k: v for k, v in parents.items() if k < level} | {level: heading}
        section_id = f"S{len(sections) + 1}"
        title = " > ".join(parents[k] for k in sorted(parents))
        sections[section_id] = Section(section_id, title, part[match.end():].strip())
    return sections


@lru_cache
def load_sections() -> dict[str, Section]:
    return split_sections(KB_PATH.read_text(encoding="utf-8"))


def sections_text(sections: list[Section]) -> str:
    return "\n\n".join(f"[{s.id}] {s.title}\n{s.text}" for s in sections)
