"""Update only owned entries of a TOML document, keeping every other byte as it is (provider-neutral).

The provider stores its own settings and its trust records in the same file as ContextTree's entries. This editor
replaces or adds the values of an explicit list of owned key paths and leaves everything else untouched: other keys,
tables, comments, order and formatting. It reads the document conservatively; anything it cannot place with
certainty (a duplicate owned key, an owned table defined inline or by dotted keys elsewhere, an unterminated value)
raises UnsafeDocument and nothing is written.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

BARE = re.compile(r"[A-Za-z0-9_-]+")
_ESCAPES = {"b": "\b", "t": "\t", "n": "\n", "f": "\f", "r": "\r", '"': '"', "\\": "\\"}


class UnsafeDocument(ValueError):
    pass


@dataclass
class Entry:
    kind: str  # "header", "array_header" or "value"
    start: int
    end: int
    path: tuple[str, ...]
    table: tuple[str, ...] = ()
    value_at: int = 0  # for values: offset in the first line just after "="


def _key(line: str, at: int, stop: str, number: int) -> tuple[tuple[str, ...], int]:
    """A dotted key starting at ``at``; returns its parts and the offset of ``stop`` that ends it."""
    parts = []
    while True:
        while at < len(line) and line[at] in " \t":
            at += 1
        if at < len(line) and line[at] == '"':
            at, part = _basic(line, at + 1, number)
        elif at < len(line) and line[at] == "'":
            end = line.find("'", at + 1)
            if end < 0:
                raise UnsafeDocument(f"Line {number}: an unterminated quoted key.")
            part, at = line[at + 1:end], end + 1
        else:
            match = BARE.match(line, at)
            if not match:
                raise UnsafeDocument(f"Line {number}: a key could not be read.")
            part, at = match.group(0), match.end()
        parts.append(part)
        while at < len(line) and line[at] in " \t":
            at += 1
        if at < len(line) and line[at] == ".":
            at += 1
            continue
        if line.startswith(stop, at):
            return tuple(parts), at
        raise UnsafeDocument(f"Line {number}: expected {stop!r} after a key.")


def _basic(line: str, at: int, number: int) -> tuple[int, str]:
    out = []
    while at < len(line):
        char = line[at]
        if char == '"':
            return at + 1, "".join(out)
        if char == "\\":
            code = line[at + 1:at + 2]
            if code in _ESCAPES:
                out.append(_ESCAPES[code])
                at += 2
                continue
            size = {"u": 4, "U": 8}.get(code)
            if size and re.fullmatch(r"[0-9A-Fa-f]+", line[at + 2:at + 2 + size] or "x"):
                out.append(chr(int(line[at + 2:at + 2 + size], 16)))
                at += 2 + size
                continue
            raise UnsafeDocument(f"Line {number}: an unsupported escape in a quoted key.")
        if char == "\n":
            break
        out.append(char)
        at += 1
    raise UnsafeDocument(f"Line {number}: an unterminated quoted key.")


def _value_end(lines: list[str], index: int, at: int) -> int:
    """The index of the line after the one that ends the value starting at ``lines[index][at:]``."""
    depth, mode, first = 0, None, index
    while index < len(lines):
        line = lines[index]
        position = at
        while position < len(line):
            rest = line[position:]
            char = line[position]
            if mode is None:
                if char == "#":
                    break
                if rest.startswith('"""') or rest.startswith("'''"):
                    mode, position = ("ml_basic" if char == '"' else "ml_literal"), position + 3
                    continue
                if char == '"':
                    mode = "basic"
                elif char == "'":
                    mode = "literal"
                elif char in "[{":
                    depth += 1
                elif char in "]}":
                    depth -= 1
                    if depth < 0:
                        raise UnsafeDocument(f"Line {first + 1}: unbalanced brackets.")
            elif mode == "basic":
                if char == "\\":
                    position += 1
                elif char == '"':
                    mode = None
                elif char == "\n":
                    raise UnsafeDocument(f"Line {first + 1}: an unterminated string.")
            elif mode == "literal":
                if char == "'":
                    mode = None
                elif char == "\n":
                    raise UnsafeDocument(f"Line {first + 1}: an unterminated string.")
            else:
                quote = '"' if mode == "ml_basic" else "'"
                if mode == "ml_basic" and char == "\\":
                    position += 2
                    continue
                if rest.startswith(quote * 3):
                    run = len(rest) - len(rest.lstrip(quote))
                    mode, position = None, position + min(run, 5)
                    continue
            position += 1
        if mode in ("basic", "literal"):
            raise UnsafeDocument(f"Line {first + 1}: an unterminated string.")
        if mode is None and depth == 0:
            return index + 1
        index, at = index + 1, 0
    raise UnsafeDocument(f"Line {first + 1}: a value does not end before the end of the document.")


def scan(text: str) -> tuple[list[str], list[Entry]]:
    lines = text.splitlines(keepends=True)
    entries: list[Entry] = []
    table: tuple[str, ...] = ()
    index = 0
    while index < len(lines):
        line = lines[index]
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            index += 1
            continue
        if stripped.startswith("["):
            array = stripped.startswith("[[")
            offset = line.index("[") + (2 if array else 1)
            path, at = _key(line, offset, "]]" if array else "]", index + 1)
            tail = line[at + (2 if array else 1):].strip()
            if tail and not tail.startswith("#"):
                raise UnsafeDocument(f"Line {index + 1}: unexpected text after a table header.")
            table = path
            entries.append(Entry("array_header" if array else "header", index, index + 1, path, path))
            index += 1
            continue
        path, at = _key(line, 0, "=", index + 1)
        end = _value_end(lines, index, at + 1)
        entries.append(Entry("value", index, end, table + path, table, at + 1))
        index = end
    return lines, entries


def render_key(part: str) -> str:
    return part if BARE.fullmatch(part) else render_value(part)


def render_value(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        out = []
        for char in value:
            if char in ('"', "\\"):
                out.append("\\" + char)
            elif char == "\n":
                out.append("\\n")
            elif char == "\t":
                out.append("\\t")
            elif ord(char) < 32 or ord(char) == 127:
                out.append(f"\\u{ord(char):04x}")
            else:
                out.append(char)
        return '"' + "".join(out) + '"'
    raise TypeError(f"Unsupported owned value {value!r}.")


def _array_context(entries: list[Entry], entry: Entry) -> bool:
    headers = [e for e in entries if e.kind != "value" and e.start < entry.start]
    return bool(headers) and headers[-1].kind == "array_header"


def update(text: str, owned: list[tuple[tuple[str, ...], object]]) -> str:
    """``text`` with each owned path set to its value. Unchanged values keep their exact bytes."""
    if "\r" in text.replace("\r\n", "\n"):
        raise UnsafeDocument("The document uses an unsupported line ending.")
    lines, entries = scan(text)
    replace: dict[int, tuple[int, str]] = {}
    inserts: dict[int, list[str]] = {}
    new_tables: dict[tuple[str, ...], list[str]] = {}
    values = [e for e in entries if e.kind == "value"]
    for path, value in owned:
        rendered = render_value(value)
        found = [e for e in values if e.path == path and not _array_context(entries, e)]
        if len(found) > 1:
            raise UnsafeDocument(f"The key {'.'.join(path)} appears more than once.")
        if found:
            entry = found[0]
            first = lines[entry.start]
            current = "".join(lines[entry.start:entry.end])[entry.value_at:]
            current = current.split("#", 1)[0].strip() if entry.end - entry.start == 1 else current.strip()
            if current != rendered:
                replace[entry.start] = (entry.end, first[:entry.value_at].rstrip() + " " + rendered + "\n")
            continue
        table, key = path[:-1], path[-1]
        line = f"{render_key(key)} = {rendered}\n"
        # The table must not already exist through dotted keys of a parent table or as an inline value.
        conflicting = [e for e in values if not _array_context(entries, e) and (
            (e.path[:len(table)] == table and len(e.path) > len(table) and len(e.table) < len(table))
            or (table and e.path == table[:len(e.path)]))]
        if conflicting:
            raise UnsafeDocument(f"The table {'.'.join(table)} is defined in a form ContextTree does not edit.")
        if not table:
            top = [e for e in values if e.table == () and not _array_context(entries, e)]
            first_header = next((e.start for e in entries if e.kind != "value"), len(lines))
            inserts.setdefault(top[-1].end if top else first_header, []).append(line)
            continue
        headers = [e for e in entries if e.kind != "value" and e.path == table]
        if any(h.kind == "array_header" for h in headers) or len(headers) > 1:
            raise UnsafeDocument(f"The table {'.'.join(table)} is defined in a form ContextTree does not edit.")
        if not headers:
            new_tables.setdefault(table, []).append(line)
            continue
        header = headers[0]
        section_end = next((e.start for e in entries if e.kind != "value" and e.start > header.start), len(lines))
        members = [e for e in values if header.start < e.start < section_end]
        inserts.setdefault(members[-1].end if members else header.end, []).append(line)
    out: list[str] = []
    index = 0
    while index <= len(lines):
        if inserts.get(index) and out and not out[-1].endswith("\n"):
            out[-1] += "\n"
        out.extend(inserts.get(index, []))
        if index == len(lines):
            break
        if index in replace:
            end, text_line = replace[index]
            out.append(text_line)
            index = end
            continue
        out.append(lines[index])
        index += 1
    for table, keys in new_tables.items():
        if out and not out[-1].endswith("\n"):
            out[-1] += "\n"
        out.append("[" + ".".join(render_key(part) for part in table) + "]\n")
        out.extend(keys)
    return "".join(out)
