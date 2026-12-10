"""
Unit and CLI regression tests for Output Validator.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.talent_search import (  # noqa: E402
    CandidateProfile,
    get_curated_sample_profiles,
    render_markdown_table,
)
from scripts.validate_output import validate_markdown_output  # noqa: E402

VALIDATOR_SCRIPT = REPO_ROOT / "scripts" / "validate_output.py"

VALID_HEADER = (
    "| # | Full Name | Current Position | Current Company | "
    "Relevant Background & Prior Experience | Key Expertise & Notable Achievements | Public Source URL |"
)
VALID_SEP = "|---|---|---|---|---|---|---|"


def _isolated_env(**overrides: str) -> dict:
    env = os.environ.copy()
    for key in ("PYTHONIOENCODING", "PYTHONUTF8", "PYTHONPATH"):
        env.pop(key, None)
    env.update(overrides)
    return env


def _run_validator(
    *args: str,
    stdin_bytes: bytes | None = None,
    env_overrides: dict | None = None,
) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(VALIDATOR_SCRIPT), *args],
        cwd=str(REPO_ROOT),
        env=_isolated_env(**(env_overrides or {})),
        input=stdin_bytes,
        capture_output=True,
        timeout=15,
    )


class TestOutputValidator(unittest.TestCase):

    def setUp(self):
        self.valid_candidates = get_curated_sample_profiles("cio")
        self.valid_table = render_markdown_table(self.valid_candidates)

    def test_valid_table_passes(self):
        is_valid, errors, warnings = validate_markdown_output(
            content=self.valid_table,
            min_candidates=5,
            strict_no_filler=True,
        )
        self.assertTrue(is_valid)
        self.assertEqual(errors, [])
        self.assertEqual(warnings, [])

    def test_example_markdown_files_pass_strict_validation(self):
        for filename in ("sample_healthcare_cio_output.md", "sample_chief_actuary_output.md"):
            content = (REPO_ROOT / "examples" / filename).read_text(encoding="utf-8")
            is_valid, errors, warnings = validate_markdown_output(
                content=content,
                min_candidates=5,
                strict_no_filler=True,
            )
            self.assertTrue(is_valid, msg=f"{filename} errors: {errors}")
            self.assertEqual(warnings, [], msg=f"{filename} warnings: {warnings}")

    def test_strict_mode_catches_filler(self):
        table_with_filler = (
            f"Here is the executive talent table you requested:\n\n{self.valid_table}\n\n"
            "Hope this helps with your QBR!"
        )
        is_valid, errors, _ = validate_markdown_output(
            content=table_with_filler,
            min_candidates=5,
            strict_no_filler=True,
        )
        self.assertFalse(is_valid)
        self.assertTrue(any("Strict Mode Violation" in e for e in errors))

    def test_missing_candidate_count(self):
        is_valid, errors, _ = validate_markdown_output(
            content=self.valid_table,
            min_candidates=10,
            strict_no_filler=False,
        )
        self.assertFalse(is_valid)
        self.assertTrue(any("Insufficient candidate profiles" in e for e in errors))

    def test_invalid_min_candidates_raises(self):
        with self.assertRaises(ValueError):
            validate_markdown_output(self.valid_table, min_candidates=0)
        with self.assertRaises(ValueError):
            validate_markdown_output(self.valid_table, min_candidates=-2)

    def test_invalid_url_and_javascript_spoof_fail(self):
        bad_sources = [
            "[No URL](invalid-url)",
            "[https://trusted.example.com](javascript:alert(1))",
            "[Hostless](https://)",
            "[Space URL](https://example.com/a b)",
            "[](https://example.com/empty-label)",
            "[Double](https://a.example.com) [Inject](javascript:alert(1))",
        ]
        for bad_src in bad_sources:
            table = f"{VALID_HEADER}\n{VALID_SEP}\n| 1 | Jane Doe | VP | Acme Health | 15 yrs exp | AI systems | {bad_src} |"
            is_valid, errors, _ = validate_markdown_output(table, min_candidates=1)
            self.assertFalse(is_valid, msg=f"Should reject source: {bad_src}")
            self.assertTrue(any("Public Source URL" in e for e in errors))

    def test_balanced_parenthesis_url_and_uppercase_scheme_pass(self):
        table = (
            f"{VALID_HEADER}\n{VALID_SEP}\n"
            "| 1 | John Doe | CIO | Acme Health | 20 yrs exp | Cloud AI | "
            "[John Doe Bio](HTTPS://en.wikipedia.org/wiki/John_Doe_(executive)) |"
        )
        is_valid, errors, warnings = validate_markdown_output(table, min_candidates=1, strict_no_filler=True)
        self.assertTrue(is_valid, msg=f"Errors: {errors}")
        self.assertEqual(warnings, [])

    def test_escaped_pipe_in_cells_passes_validation(self):
        profile = CandidateProfile(
            index=1,
            name="Jane Doe",
            position="CIO | CDO",
            company="Apex Health",
            background="IT | Strategy",
            expertise="Cloud | AI",
            source_url="https://example.com/bio",
            source_title="Apex | Bio",
        )
        is_valid, errors, warnings = validate_markdown_output(
            render_markdown_table([profile]),
            min_candidates=1,
            strict_no_filler=True,
        )
        self.assertTrue(is_valid, msg=f"Errors: {errors}")
        self.assertEqual(warnings, [])

    def test_malformed_headers_separators_and_row_fields_fail(self):
        # 8-column header
        eight_col_header = f"{VALID_HEADER} Extra |"
        table_8_col = (
            f"{eight_col_header}\n{VALID_SEP}\n"
            "| 1 | Jane Doe | CIO | Acme | Exp | AI | [Bio](https://example.com/bio) |"
        )
        is_valid, errors, _ = validate_markdown_output(table_8_col, min_candidates=1)
        self.assertFalse(is_valid)
        self.assertTrue(any("exactly 7 columns" in e for e in errors))

        # Empty and 1-column separators
        for bad_sep in ("| | | | | | | |", "|---|"):
            table = (
                f"{VALID_HEADER}\n{bad_sep}\n"
                "| 1 | Jane Doe | CIO | Acme | Exp | AI | [Bio](https://example.com/bio) |"
            )
            is_valid, errors, _ = validate_markdown_output(table, min_candidates=1)
            self.assertFalse(is_valid, msg=f"Should reject separator {bad_sep!r}")
            self.assertTrue(any("delimiter row" in e for e in errors))

        # Non-numeric '#', empty background/expertise, lowercase n/a
        bad_row_table = (
            f"{VALID_HEADER}\n{VALID_SEP}\n"
            "| abc | Jane Doe | n/a | Acme |  |  | [Bio](https://example.com/bio) |"
        )
        is_valid, errors, _ = validate_markdown_output(bad_row_table, min_candidates=1)
        self.assertFalse(is_valid)
        self.assertTrue(any("'#'" in e for e in errors))
        self.assertTrue(any("Current Position" in e for e in errors))
        self.assertTrue(any("Relevant Background" in e for e in errors))
        self.assertTrue(any("Key Expertise" in e for e in errors))

    def test_utf8_bom_prefixed_table_passes(self):
        is_valid, errors, _ = validate_markdown_output(
            content="\ufeff" + self.valid_table,
            min_candidates=5,
            strict_no_filler=True,
        )
        self.assertTrue(is_valid, msg=f"Errors: {errors}")


class TestValidatorCLI(unittest.TestCase):

    def test_cli_passes_under_cp1252_and_cp437(self):
        sample_md = REPO_ROOT / "examples" / "sample_healthcare_cio_output.md"
        for enc in ("cp1252", "cp437"):
            res = _run_validator(
                "--input",
                str(sample_md),
                "--min-candidates",
                "5",
                "--strict",
                env_overrides={"PYTHONIOENCODING": enc},
            )
            self.assertEqual(res.returncode, 0, msg=f"encoding={enc} stderr={res.stderr!r}")
            self.assertIn(b"[OK] Validation Passed!", res.stdout)

    def test_cli_reads_utf8_stdin_with_bom_under_cp1252(self):
        utf8_table = (
            "\ufeff"
            f"{VALID_HEADER}\n{VALID_SEP}\n"
            "| 1 | José García | CIO | Apex Health | 20 yrs exp — clinical IT | AI governance | "
            "[Bio](https://example.com/jose) |\n"
        ).encode("utf-8")
        res = _run_validator(
            "--min-candidates",
            "1",
            "--strict",
            stdin_bytes=utf8_table,
            env_overrides={"PYTHONIOENCODING": "cp1252"},
        )
        self.assertEqual(res.returncode, 0, msg=res.stderr.decode("utf-8", errors="replace"))
        self.assertIn(b"Status: PASSED", res.stdout)

    def test_cli_rejects_empty_input_and_invalid_min_candidates(self):
        for bad_args in (("--input", ""), ("--min-candidates", "-5"), ("--min-candidates", "0")):
            res = _run_validator(*bad_args, stdin_bytes=b"")
            self.assertEqual(res.returncode, 2, msg=f"Expected exit 2 for {bad_args}, got {res.returncode}")

    def test_cli_handles_non_utf8_file_without_traceback(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            bad_file = Path(tmpdir) / "binary.md"
            bad_file.write_bytes(b"\xff\xfe\x80\x81invalid-utf8")
            res = _run_validator("--input", str(bad_file))
            self.assertEqual(res.returncode, 1)
            stderr = res.stderr.decode("utf-8", errors="replace")
            self.assertNotIn("Traceback", stderr)
            self.assertIn("Error reading file", stderr)


if __name__ == "__main__":
    unittest.main()
