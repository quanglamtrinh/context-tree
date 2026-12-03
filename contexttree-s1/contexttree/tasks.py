"""Tasks in an agent's answer (provider-neutral, Qt-free, deterministic; no model is involved).

Two readings of the same answer text:
  - ``section``: the task section ContextTree recognizes by itself, under a heading line that reads "Proposed tasks".
    All or nothing: a section that breaks any rule yields no item at all, and one sentence says why. An item needs a
    title; its description is optional. Identical sections count as one and identical items as one; sections that
    differ are never merged and give no item.
  - ``lists``: what "Read tasks from this answer" offers when a person asks for it: each distinct task section if the
    answer has one, otherwise its top-level lists. The person previews, chooses and confirms; nothing is created here.

Identical means the same titles and descriptions, in the same order, when case and runs of whitespace are ignored.

The text is the agent's and untrusted. Titles and descriptions are taken from it as written: only emphasis markers,
the markers of nested list lines, and one trailing period or colon of a title are removed. Nothing is rewritten,
completed, summarized or added. Headings and lists inside code blocks or quoted text are never read.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import guidance

MAX_TASKS = 7
TITLE_LIMIT = 100
DESCRIPTION_LIMIT = 1500
TEMPLATE_RUN = 6

_FENCE = re.compile(r" {0,3}(`{3,}|~{3,})")
_QUOTE = re.compile(r" {0,3}>")
_HEADING = re.compile(r" {0,3}(?:#{1,6}[ \t]+)?(?P<b>\*\*|__)?[ \t]*proposed tasks[ \t]*:?[ \t]*(?P=b)?[ \t]*:?"
                      r"[ \t]*#*[ \t]*\Z", re.IGNORECASE)
_HEADING_WORDS = re.compile(r"proposed tasks", re.IGNORECASE)
_BREAK = re.compile(r" {0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*\Z")
_NUMBERED = re.compile(r"( {0,3})\d{1,3}[.)](?:[ \t]+(.*))?\Z")
_BULLET = re.compile(r"( {0,3})[-*+](?:[ \t]+(.*))?\Z")
_NESTED_BULLET = re.compile(r"[-*+][ \t]+")
_BOLD_START = re.compile(r"(\*\*|__)(?P<title>.+?)\1(?P<rest>.*)\Z")
_LEADING_SEPARATOR = re.compile(r"\A[ \t]*(?:[:\u2014\u2013-]+|\.)[ \t]*")
_SEPARATORS = (": ", " \u2014 ", " \u2013 ", " -- ", " - ")
_CODE_SPAN = re.compile(r"`[^`\n]*`")
_ANGLE = re.compile(r"<[^<>\n]{1,80}>")
_WORD = re.compile(r"\w+")
_LABELS = {"title", "task", "task title", "concise title", "name", "description", "brief description",
           "task description", "details"}

NO_SECTION = "The answer has no task section."
HEADING_IN_CODE = "The task heading appears only inside a code block."
HEADING_QUOTED = "The task heading appears only in quoted text."
DIFFERENT_SECTIONS = "The answer has task sections that differ, so none was used; Read tasks offers each of them."
NO_LIST = "The task heading is not followed by a list."
SHORTENED = "Only a shortened copy of the answer was kept, so its task section cannot be read with certainty."


@dataclass(frozen=True)
class Item:
    title: str
    description: str


@dataclass(frozen=True)
class Section:
    """``status`` is valid, none, invalid or shortened. Only a valid section has items."""
    status: str
    items: tuple[Item, ...] = ()
    detail: str = ""


@dataclass(frozen=True)
class Choice:
    """One list an answer offers for reading tasks, in order. ``section`` marks the task section."""
    label: str
    items: tuple[Item, ...]
    note: str = ""
    section: bool = False


@dataclass
class _Line:
    index: int
    text: str
    code: bool
    quoted: bool


@dataclass
class _Raw:
    first: str
    rest: list[str] = field(default_factory=list)
    start: int = 0
    end: int = 0


def _lines(text: str) -> list[_Line]:
    rows, fence = [], None
    for index, raw in enumerate(text.replace("\r\n", "\n").split("\n")):
        match = _FENCE.match(raw)
        if fence is None and match:
            fence = (match.group(1)[0], len(match.group(1)))
            rows.append(_Line(index, raw, True, False))
            continue
        if fence is not None:
            closing = raw.strip()
            if match and closing and set(closing) == {fence[0]} and len(closing) >= fence[1]:
                fence = None
            rows.append(_Line(index, raw, True, False))
            continue
        rows.append(_Line(index, raw, False, bool(_QUOTE.match(raw))))
    return rows


def _indent(text: str) -> int:
    return len(text) - len(text.lstrip(" "))


def _marker(line: _Line) -> tuple[str, str, int] | None:
    """(kind, text, indent) of a top-level list item line outside code and quotes."""
    if line.code or line.quoted or _BREAK.match(line.text):
        return None
    for kind, pattern in (("numbered", _NUMBERED), ("bullet", _BULLET)):
        match = pattern.match(line.text)
        if match:
            return kind, (match.group(2) or "").strip(), len(match.group(1))
    return None


def _list_at(lines: list[_Line], start: int) -> list[_Raw]:
    """The items of the list that begins at ``start``. Indented lines continue the current item (its description,
    nested lists included); an unindented line that is not an item of the same list ends it."""
    kind, text, base = _marker(lines[start])
    items = [_Raw(text, [], start, start)]
    for line in lines[start + 1:]:
        if not line.text.strip():
            continue
        marker = _marker(line)
        if marker and marker[0] == kind and marker[2] <= base + 1:
            items.append(_Raw(marker[1], [], line.index, line.index))
        elif line.text[:1] in (" ", "\t") and not line.quoted:
            items[-1].rest.append(line.text)
            items[-1].end = line.index
        else:
            break
    return items


def _strip_emphasis(text: str) -> str:
    text = text.replace("**", "").replace("__", "").strip()
    if len(text) > 1 and text[0] == text[-1] and text[0] in "*_":
        text = text[1:-1].strip()
    return text


def _continuation(lines: list[str]) -> list[str]:
    rows = []
    for line in lines:
        text = line.strip()
        bullet = _NESTED_BULLET.match(text)
        rows.append(text[bullet.end():] if bullet else text)
    return [row for row in rows if row]


def _split(raw: _Raw) -> tuple[str, str]:
    """Title and description, by the item's own form: a bold span at its start, the part before the first separator
    (a colon or a dash), or its first line when the description follows on later lines."""
    first, rest = raw.first.strip(), _continuation(raw.rest)
    bold = _BOLD_START.match(first)
    if bold:
        title, remainder = bold.group("title"), _LEADING_SEPARATOR.sub("", bold.group("rest"), count=1).strip()
    else:
        cuts = [(first.find(sep), sep) for sep in _SEPARATORS if first.find(sep) > 0]
        if cuts:
            position, sep = min(cuts)
            title, remainder = first[:position], first[position + len(sep):].strip()
        else:
            title, remainder = first, ""
    title = _strip_emphasis(title)
    if title[-1:] in (".", ":"):
        title = title[:-1].rstrip()
    description = "\n".join(_strip_emphasis(part) for part in ([remainder] if remainder else []) + rest)
    return title, description.strip()


def _whole(raw: _Raw) -> str:
    return "\n".join(_strip_emphasis(part) for part in [raw.first.strip(), *_continuation(raw.rest)] if part).strip()


def _guidance_runs() -> set[tuple[str, ...]]:
    found = [word.casefold() for text in guidance.TEXTS.values() for word in _WORD.findall(text)]
    return {tuple(found[i:i + TEMPLATE_RUN]) for i in range(len(found) - TEMPLATE_RUN + 1)}


_GUIDANCE_RUNS = _guidance_runs()


def is_template(item: Item) -> bool:
    """An unfilled template, not a task: text in angle brackets (outside code), a bare field label, or the guidance's
    own wording in place of content."""
    for value in (item.title, item.description):
        if _ANGLE.search(_CODE_SPAN.sub("", value)):
            return True
    if item.title.casefold().strip(" .:") in _LABELS or item.description.casefold().strip(" .:") in _LABELS:
        return True
    words = [word.casefold() for word in _WORD.findall(f"{item.title} {item.description}")]
    return any(tuple(words[i:i + TEMPLATE_RUN]) in _GUIDANCE_RUNS for i in range(len(words) - TEMPLATE_RUN + 1))


def _control(text: str) -> bool:
    return any((ord(c) < 32 and c not in "\n\t") or 127 <= ord(c) <= 159 for c in text)


def same(item: Item) -> tuple[str, str]:
    """What identical items share: title and description, ignoring case and runs of whitespace."""
    return " ".join(item.title.split()).casefold(), " ".join(item.description.split()).casefold()


def distinct(items) -> tuple[Item, ...]:
    """The items in order, each identical item once."""
    seen, kept = set(), []
    for item in items:
        if same(item) not in seen:
            seen.add(same(item))
            kept.append(item)
    return tuple(kept)


def _problem(item: Item) -> str | None:
    """Why an item of a task section cannot be a task, or None. A title is required; a description is not."""
    if not item.title:
        return "A task in the section has no title."
    if len(item.title) > TITLE_LIMIT:
        return f"A task's title is longer than {TITLE_LIMIT} characters."
    if len(item.description) > DESCRIPTION_LIMIT:
        return f"A task's description is longer than {DESCRIPTION_LIMIT} characters."
    if _control(item.title + item.description):
        return "A task in the section contains control characters."
    if is_template(item):
        return "A task in the section is an unfilled template, not a task."
    return None


def _headings(lines: list[_Line]) -> list[_Line]:
    return [line for line in lines if not line.code and not line.quoted and _HEADING.match(line.text)]


def _list_after(lines: list[_Line], heading: _Line) -> list[_Raw] | None:
    following = next((line for line in lines[heading.index + 1:] if line.text.strip()), None)
    if following is None or _marker(following) is None:
        return None
    return _list_at(lines, following.index)


def section(text: str, *, shortened: bool = False) -> Section:
    """The task section of an answer, all or nothing."""
    if shortened:
        return Section("shortened", detail=SHORTENED)
    lines = _lines(text)
    headings = _headings(lines)
    if not headings:
        words = [line for line in lines if _HEADING.match(line.text.lstrip(" >")) or (
            line.code and _HEADING_WORDS.search(line.text))]
        if any(line.code for line in words):
            return Section("none", detail=HEADING_IN_CODE)
        if any(line.quoted for line in words):
            return Section("none", detail=HEADING_QUOTED)
        return Section("none", detail=NO_SECTION)
    sections = []
    for heading in headings:
        raws = _list_after(lines, heading)
        if raws is None:
            return Section("invalid", detail=NO_LIST)
        items = []
        for raw in raws:
            item = Item(*_split(raw))
            problem = _problem(item)
            if problem:
                return Section("invalid", detail=problem)
            items.append(item)
        items = distinct(items)
        if len(items) > MAX_TASKS:
            return Section("invalid", detail=f"The task section lists {len(items)} tasks; at most {MAX_TASKS} are read.")
        sections.append(items)
    if len({tuple(same(item) for item in items) for items in sections}) > 1:
        return Section("invalid", detail=DIFFERENT_SECTIONS)
    return Section("valid", sections[0])


def _read(raw: _Raw) -> Item:
    """An item as Read tasks offers it. A single line without a separator is a title with an empty description. A
    title longer than the limit keeps its leading words up to the limit, and the description is then the whole item,
    so that no text is lost."""
    title, description = _split(raw)
    if len(title) <= TITLE_LIMIT:
        return Item(title, description)
    cut = title[:TITLE_LIMIT + 1].rsplit(" ", 1)[0] if " " in title[:TITLE_LIMIT + 1] else title[:TITLE_LIMIT]
    return Item(cut[:TITLE_LIMIT].rstrip(" ,;:"), _whole(raw))


def lists(text: str, *, shortened: bool = False) -> list[Choice]:
    """The lists a person can read tasks from: each distinct task section if the answer has one, otherwise every
    distinct top-level list, numbered or bulleted, outside code blocks and quoted text. Identical items are offered
    once. When only a shortened copy was kept, an item that reaches the end of that copy may be cut and is not
    offered."""
    lines = _lines(text)
    found: list[tuple[list[_Raw], bool]] = []
    for heading in _headings(lines):
        raws = _list_after(lines, heading)
        if raws:
            found.append((raws, True))
    if not found:
        index = 0
        while index < len(lines):
            if _marker(lines[index]) is not None:
                raws = _list_at(lines, index)
                found.append((raws, False))
                index = raws[-1].end + 1
            else:
                index += 1
    last = max((line.index for line in lines if line.text.strip()), default=-1)
    kept: list[tuple[tuple[Item, ...], str, bool]] = []
    for raws, is_section in found:
        items, note = [], ""
        for raw in raws:
            if shortened and raw.end >= last:
                note = "Only a shortened copy of this answer was kept: its last item may be cut off and is not offered."
                continue
            item = _read(raw)
            if item.title or item.description:
                items.append(item)
        items = distinct(items)
        if items and all(tuple(map(same, items)) != tuple(map(same, other)) for other, _, _ in kept):
            kept.append((items, note, is_section))
    sections = sum(1 for _, _, is_section in kept if is_section)
    choices = []
    for items, note, is_section in kept:
        noun = "item" if len(items) == 1 else "items"
        if is_section:
            label = "The task section" if sections == 1 else f"Task section {len(choices) + 1}"
        else:
            label = f"List {len(choices) + 1}"
        choices.append(Choice(f"{label} ({len(items)} {noun}): {items[0].title[:60]}", items, note, is_section))
    return choices
