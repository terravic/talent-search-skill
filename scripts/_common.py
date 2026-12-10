"""Shared boundary validation, Markdown parsing, URL checking, and stdio helpers."""

from __future__ import annotations

import argparse
import re
import sys
from typing import List, Optional, Tuple
from urllib.parse import urlsplit


_UNESCAPED_PIPE_RE = re.compile(r"(?<!\\)\|")


def configure_utf8_stdio() -> None:
    """Reconfigure stdio to UTF-8 where supported so Windows cp1252/cp437 consoles do not crash."""
    for name in ("stdin", "stdout", "stderr"):
        stream = getattr(sys, name, None)
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="strict" if name == "stdin" else "replace")
            except (OSError, ValueError):
                pass


def positive_int(value: str) -> int:
    """Argparse type requiring an integer >= 1."""
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid integer value: {value!r}") from exc
    if parsed < 1:
        raise argparse.ArgumentTypeError(f"must be >= 1 (got {parsed})")
    return parsed


def non_empty_str(value: str) -> str:
    """Argparse type rejecting empty or whitespace-only strings."""
    cleaned = value.strip()
    if not cleaned:
        raise argparse.ArgumentTypeError("value cannot be empty")
    return cleaned


def is_missing_field(value: str) -> bool:
    """Return True if a required field is blank or 'N/A' (case-insensitive)."""
    cleaned = value.strip()
    return not cleaned or cleaned.upper() == "N/A"


def is_table_line(line: str) -> bool:
    """Return True if a stripped line is a Markdown table row bounded by unescaped pipes."""
    s = line.strip()
    return len(s) >= 2 and s.startswith("|") and s.endswith("|") and not s.endswith(r"\|")


def split_markdown_row(line: str) -> List[str]:
    """Split a Markdown table row on unescaped pipes and unescape '\\|' inside cells."""
    inner = line.strip()[1:-1]
    return [cell.replace(r"\|", "|").strip() for cell in _UNESCAPED_PIPE_RE.split(inner)]


def is_valid_http_url(url: str) -> bool:
    """Return True iff `url` is a well-formed public http/https URL with a host and no whitespace."""
    cleaned = url.strip()
    if not cleaned or any(ch.isspace() or ord(ch) < 32 for ch in cleaned):
        return False
    try:
        parsed = urlsplit(cleaned)
        _ = parsed.port  # Validates port syntax and range if present
    except ValueError:
        return False
    if parsed.scheme.lower() not in ("http", "https"):
        return False
    host = parsed.hostname
    if not parsed.netloc or not host:
        return False
    if "." not in host or any(not label for label in host.split(".")):
        return False
    return True


def parse_markdown_link(cell: str) -> Tuple[Optional[str], Optional[str], bool]:
    """Parse a `[Title](URL)` Markdown link (with balanced parens in URL) or a bare URL.

    Returns `(title, url, is_markdown_link)`.
    For Markdown links, ONLY the `(...)` target is returned as `url` so spoofed text
    such as `[https://trusted.example.com](javascript:alert(1))` cannot bypass URL checks.
    """
    s = cell.strip()
    if not s:
        return None, None, False

    if s.startswith("[") and s.endswith(")"):
        bracket_depth = 0
        close_bracket = -1
        for i, ch in enumerate(s):
            if ch == "[":
                bracket_depth += 1
            elif ch == "]":
                bracket_depth -= 1
                if bracket_depth == 0:
                    close_bracket = i
                    break

        if close_bracket > 1 and close_bracket + 1 < len(s) and s[close_bracket + 1] == "(":
            title = s[1:close_bracket].strip()
            paren_depth = 0
            matched_end = -1
            for j in range(close_bracket + 1, len(s)):
                if s[j] == "(":
                    paren_depth += 1
                elif s[j] == ")":
                    paren_depth -= 1
                    if paren_depth == 0:
                        matched_end = j
                        break

            if matched_end == len(s) - 1 and title:
                target = s[close_bracket + 2 : -1].strip()
                if target.startswith("<") and target.endswith(">"):
                    target = target[1:-1].strip()
                return title, target, True

    candidate = s[1:-1].strip() if (s.startswith("<") and s.endswith(">")) else s
    if is_valid_http_url(candidate):
        return None, candidate, False

    return None, None, False
