"""Minimal, dependency-free Valve KeyValues (VDF/ACF) parser.

Steam uses a textual KeyValues dialect for app manifests, library folders and
Workshop state.  The format is simple enough that pulling in a third-party
package (and its Python version constraints) is unnecessary.

The parser accepts quoted and unquoted tokens, nested blocks, ``//`` comments
and the usual backslash escapes.  Duplicate keys keep the last value, matching
Steam's own override behaviour.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any


class VDFError(ValueError):
    """Raised when a KeyValues document cannot be parsed."""


class _Parser:
    def __init__(self, text: str) -> None:
        self.text = text
        self.pos = 0
        self.length = len(text)

    def error(self, message: str) -> VDFError:
        line = self.text.count("\n", 0, self.pos) + 1
        return VDFError(f"{message} at line {line}")

    def skip_ws(self) -> None:
        while self.pos < self.length:
            ch = self.text[self.pos]
            if ch in " \t\r\n\ufeff":
                self.pos += 1
                continue
            if ch == "/" and self.pos + 1 < self.length and self.text[self.pos + 1] == "/":
                end = self.text.find("\n", self.pos)
                self.pos = self.length if end == -1 else end + 1
                continue
            break

    def token(self) -> str:
        self.skip_ws()
        if self.pos >= self.length:
            raise self.error("Unexpected end of file")
        ch = self.text[self.pos]
        if ch == '"':
            self.pos += 1
            chunks: list[str] = []
            while self.pos < self.length:
                ch = self.text[self.pos]
                if ch == '"':
                    self.pos += 1
                    return "".join(chunks)
                if ch == "\\" and self.pos + 1 < self.length:
                    nxt = self.text[self.pos + 1]
                    escapes = {"n": "\n", "t": "\t", "r": "\r", '"': '"', "\\": "\\"}
                    chunks.append(escapes.get(nxt, nxt))
                    self.pos += 2
                    continue
                chunks.append(ch)
                self.pos += 1
            raise self.error("Unterminated quoted string")
        if ch in "{}":
            raise self.error(f"Unexpected {ch!r}")
        start = self.pos
        while self.pos < self.length and self.text[self.pos] not in ' \t\r\n"{}':
            if self.text[self.pos] == "/" and self.pos + 1 < self.length and self.text[self.pos + 1] == "/":
                break
            self.pos += 1
        value = self.text[start : self.pos]
        if not value:
            raise self.error("Empty token")
        return value

    def document(self) -> dict[str, Any]:
        result = self.block(top_level=True)
        self.skip_ws()
        if self.pos != self.length:
            raise self.error("Trailing data after root block")
        return result

    def block(self, top_level: bool = False) -> dict[str, Any]:
        result: dict[str, Any] = {}
        while True:
            self.skip_ws()
            if self.pos >= self.length:
                if top_level:
                    return result
                raise self.error("Unexpected end of file inside block")
            if self.text[self.pos] == "}":
                if top_level:
                    raise self.error("Unexpected closing brace")
                self.pos += 1
                return result
            key = self.token()
            self.skip_ws()
            if self.pos < self.length and self.text[self.pos] == "{":
                self.pos += 1
                value = self.block()
            else:
                value = self.token()
            result[key] = value
            # A root document may contain multiple top-level blocks in some
            # Valve files.  Merge them rather than failing.
            if top_level:
                self.skip_ws()
                if self.pos < self.length and self.text[self.pos] == "}":
                    raise self.error("Unexpected closing brace at root")


def loads(text: str) -> dict[str, Any]:
    return _Parser(text).document()


def load(path: str | Path) -> dict[str, Any]:
    data = Path(path).read_bytes()
    for encoding in ("utf-8", "utf-8-sig", "cp1252"):
        try:
            return loads(data.decode(encoding))
        except UnicodeDecodeError:
            continue
    return loads(data.decode("utf-8", errors="replace"))


def walk_keys(node: Any):
    """Yield every key in a parsed KeyValues tree (depth first)."""
    if isinstance(node, dict):
        for key, value in node.items():
            yield key
            yield from walk_keys(value)


def find_first(node: Any, key: str) -> Any:
    """Depth-first lookup for the first occurrence of *key*."""
    if isinstance(node, dict):
        if key in node:
            return node[key]
        for value in node.values():
            found = find_first(value, key)
            if found is not None:
                return found
    elif isinstance(node, list):
        for value in node:
            found = find_first(value, key)
            if found is not None:
                return found
    return None
