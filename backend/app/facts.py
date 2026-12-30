"""The fact check: plain code that decides whether a drafted answer may be shown.

A draft passes only if
  1. every piece of evidence is an exact quote from the section it cites, and
  2. every number, date, link and email in the answer appears in those quotes.

It compares against the quotes, not the whole section, so a fee that belongs to a
different programme in the same section does not pass unnoticed.
"""
import re

from .kb import Section

MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
WORD_NUMBERS = {w: str(i) for i, w in enumerate(
    "one two three four five six seven eight nine ten eleven twelve".split(), start=1)}
UNITS = r"(?:years?|months?|weeks?|days?|hours?|minutes?|participants?|leaders?|people|projects?|sessions?)"
NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?(?::\d{2})*")
MONTH = re.compile(r"(?:\d(?:st|nd|rd|th)?\s+(?:of\s+)?|\b)(" + "|".join(MONTHS) + r")[a-z]*\.?(?=\s+\d|\b)", re.I)
LINK = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+|(?:https?://)?(?:www\.)?[\w-]+\.(?:com|in|org|ai|io|net)\b[/\w.-]*", re.I)


def normalise(text: str) -> str:
    """Drop markdown and typographic differences so that quotes compare fairly."""
    text = text.translate(str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-", "\u00a0": " "}))
    text = re.sub(r"[*|#•`]|:?-{3,}:?", " ", text)
    return re.sub(r"\s+", " ", text).strip().lower()


def numbers(text: str) -> set[str]:
    text = re.sub(r"^\s*\d+[.)]\s+", "", text, flags=re.M)  # list numbering
    for word, digit in WORD_NUMBERS.items():
        text = re.sub(rf"\b{word}(?=[\s-]+{UNITS}\b)", digit, text, flags=re.I)
    found = set()
    for raw in NUMBER.findall(text):
        value = raw.replace(",", "")
        value = re.sub(r"^(\d{1,2}):00$", r"\1", value)
        found.add(value.lstrip("0") or "0")
    return found


def months(text: str) -> set[str]:
    """Month names used in a date. A bare "may" or "march" is usually a verb, so it needs a digit nearby."""
    found = set()
    for match in MONTH.finditer(text):
        around = text[max(0, match.start() - 1): match.end() + 4]
        if re.search(r"\d", around):
            found.add(match[1].lower())
    return found


def links(text: str) -> set[str]:
    clean = set()
    for raw in LINK.findall(text):
        clean.add(re.sub(r"^(https?://)?(www\.)?", "", raw.lower()).rstrip("./"))
    return clean


def without_denied_figures(answer: str, question: str) -> str:
    """Remove figures the user got wrong and the answer denies, as in "6 weeks, not 12 weeks"."""
    asked = numbers(question)

    def drop(match: re.Match) -> str:
        return "" if numbers(match[1]) <= asked else match[0]

    return re.sub(r"\b(?:not|rather than|instead of)\s+(?:₹|rs\.?|inr)?\s*(\d[\d,]*)(?!\d|[.:]\d)", drop, answer.replace("*", ""), flags=re.I)


def check_answer(answer: str, evidence: list[tuple[str, str]], sections: dict[str, Section], question: str = "") -> list[str]:
    """Return the problems found. An empty list means the answer may be shown."""
    problems = []
    if not evidence:
        return ["No evidence was given."]
    quotes = []
    for section_id, quote in evidence:
        section = sections.get(section_id.strip("[] "))
        if section is None:
            problems.append(f"Section {section_id} does not exist.")
        elif len(normalise(quote)) < 3 or normalise(quote) not in normalise(f"{section.title}\n{section.text}"):
            problems.append(f'This is not an exact quote from {section_id}: "{quote[:120]}"')
        else:
            quotes.append(quote)
    support = "\n".join(quotes)
    answer = without_denied_figures(answer, question)
    for label, extract in (("number", numbers), ("month", months), ("link or email", links)):
        for value in sorted(extract(answer) - extract(support)):
            problems.append(f'The {label} "{value}" is not in any quote you gave. If the question does not need it, leave it out. Otherwise add the exact line that contains it to your evidence.')
    return problems
