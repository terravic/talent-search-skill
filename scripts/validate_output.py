#!/usr/bin/env python3
"""
Talent Search Output Validator
==============================
Validates that generated talent intelligence tables strictly comply with
executive formatting, column schema, link validity, and strict output constraints.
"""

from __future__ import annotations

import argparse
import re
import sys
from typing import List, Tuple

try:
    from ._common import (
        configure_utf8_stdio,
        is_missing_field,
        is_table_line,
        is_valid_http_url,
        non_empty_str,
        parse_markdown_link,
        positive_int,
        split_markdown_row,
    )
except ImportError:
    from _common import (
        configure_utf8_stdio,
        is_missing_field,
        is_table_line,
        is_valid_http_url,
        non_empty_str,
        parse_markdown_link,
        positive_int,
        split_markdown_row,
    )


REQUIRED_HEADERS = [
    "#",
    "full name",
    "current position",
    "current company",
    "relevant background",
    "key expertise",
    "public source url",
]

_SEP_CELL_RE = re.compile(r"^:?-+:?$")
_POSITIVE_INT_RE = re.compile(r"^[1-9]\d*$")


def validate_markdown_output(
    content: str,
    min_candidates: int = 1,
    strict_no_filler: bool = False,
) -> Tuple[bool, List[str], List[str]]:
    """
    Validate Markdown table content against Talent Intelligence Agent standards.

    Returns:
        (is_valid, error_messages, warning_messages)
    """
    if min_candidates < 1:
        raise ValueError(f"min_candidates must be >= 1 (got {min_candidates})")

    errors: List[str] = []
    warnings: List[str] = []

    lines = content.lstrip("\ufeff").strip().splitlines()
    if not lines:
        errors.append("Input content is empty.")
        return False, errors, warnings

    # 1. Strict filler check (No non-table conversational text)
    if strict_no_filler:
        non_table_lines = [
            line.strip()
            for line in lines
            if line.strip() and not is_table_line(line)
        ]
        if non_table_lines:
            errors.append(
                f"Strict Mode Violation: Found {len(non_table_lines)} non-table lines (e.g., conversational filler, preamble, or footer). "
                f"First non-table line: '{non_table_lines[0]}'"
            )

    # 2. Extract Table lines
    table_lines = [line.strip() for line in lines if is_table_line(line)]

    if len(table_lines) < 3:
        errors.append(
            f"Insufficient table rows found. Expected at least header, separator, and 1 data row. Found {len(table_lines)} rows."
        )
        return False, errors, warnings

    # 3. Check Header Columns
    header_cols = [c.lower() for c in split_markdown_row(table_lines[0])]

    if len(header_cols) != 7:
        errors.append(
            f"Table header must have exactly 7 columns. Found {len(header_cols)}: {header_cols}"
        )
    else:
        for idx, req in enumerate(REQUIRED_HEADERS):
            if req not in header_cols[idx]:
                warnings.append(
                    f"Header column {idx + 1} is '{header_cols[idx]}', expected match for '{req}'"
                )

    # 4. Check Separator Row
    separator_line = table_lines[1]
    sep_cols = split_markdown_row(separator_line)
    if len(sep_cols) != 7 or not all(_SEP_CELL_RE.match(s) for s in sep_cols):
        errors.append(f"Invalid Markdown table delimiter row: '{separator_line}'")

    # 5. Check Data Rows
    data_rows = table_lines[2:]
    if len(data_rows) < min_candidates:
        errors.append(
            f"Insufficient candidate profiles. Expected at least {min_candidates}, found {len(data_rows)}."
        )

    for row_idx, row in enumerate(data_rows, start=1):
        cols = split_markdown_row(row)
        if len(cols) != 7:
            errors.append(
                f"Row {row_idx} has {len(cols)} columns instead of the required 7. Line: '{row}'"
            )
            continue

        idx_val, name, pos, comp, bg, exp, src = cols

        if not _POSITIVE_INT_RE.match(idx_val):
            errors.append(f"Row {row_idx}: '#' must be a positive integer. Found: '{idx_val}'")
        if is_missing_field(name):
            errors.append(f"Row {row_idx}: 'Full Name' cannot be empty.")
        if is_missing_field(pos):
            errors.append(f"Row {row_idx}: 'Current Position' cannot be empty.")
        if is_missing_field(comp):
            errors.append(f"Row {row_idx}: 'Current Company' cannot be empty.")
        if not bg:
            errors.append(f"Row {row_idx}: 'Relevant Background' cannot be empty.")
        if not exp:
            errors.append(f"Row {row_idx}: 'Key Expertise' cannot be empty.")

        _, url, is_md_link = parse_markdown_link(src)
        if not url or not is_valid_http_url(url):
            errors.append(
                f"Row {row_idx}: 'Public Source URL' must contain a valid HTTP/HTTPS URL. Found: '{src}'"
            )
        elif not is_md_link:
            warnings.append(
                f"Row {row_idx}: Public Source URL '{src}' should ideally be formatted as a Markdown link `[Source Title](URL)`."
            )

    return len(errors) == 0, errors, warnings


def main() -> int:
    configure_utf8_stdio()

    parser = argparse.ArgumentParser(
        description="Validate Markdown output against Talent Intelligence Agent standards."
    )
    parser.add_argument(
        "--input",
        type=non_empty_str,
        default=None,
        help="Path to Markdown file to validate (reads from stdin if omitted)",
    )
    parser.add_argument(
        "--min-candidates",
        type=positive_int,
        default=1,
        help="Minimum number of candidate rows expected (default: 1)",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Enforce zero conversational filler / preambles / footers outside the Markdown table",
    )

    args = parser.parse_args()

    if args.input is not None:
        try:
            with open(args.input, "r", encoding="utf-8-sig") as f:
                content = f.read()
        except (OSError, UnicodeDecodeError) as exc:
            print(f"Error reading file '{args.input}': {exc}", file=sys.stderr)
            return 1
    else:
        try:
            content = sys.stdin.read()
        except (OSError, UnicodeDecodeError) as exc:
            print(f"Error reading stdin: {exc}", file=sys.stderr)
            return 1

    is_valid, errors, warnings = validate_markdown_output(
        content=content,
        min_candidates=args.min_candidates,
        strict_no_filler=args.strict,
    )

    print("=" * 60)
    print(" Talent Search Output Validation Report")
    print("=" * 60)

    if warnings:
        print(f"\n[!] Warnings ({len(warnings)}):")
        for w in warnings:
            print(f"  - {w}")

    if errors:
        print(f"\n[X] Validation Failed with {len(errors)} error(s):")
        for e in errors:
            print(f"  - {e}")
        print("\nStatus: FAILED")
        return 1

    print("\n[OK] Validation Passed! Table strictly complies with executive specifications.")
    print("Status: PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
