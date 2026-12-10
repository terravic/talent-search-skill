"""
Unit and CLI regression tests for Talent Search Engine & packaging metadata.
"""

from __future__ import annotations

import csv
import importlib.util
import json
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
    SearchStrategy,
    get_curated_sample_profiles,
    parse_markdown_table,
    render_csv,
    render_json,
    render_markdown_table,
)
from scripts.validate_output import validate_markdown_output  # noqa: E402

TALENT_SEARCH_SCRIPT = REPO_ROOT / "scripts" / "talent_search.py"


def _isolated_env(**overrides: str) -> dict:
    """Return a subprocess environment free of ambient Python encoding overrides."""
    env = os.environ.copy()
    for key in ("PYTHONIOENCODING", "PYTHONUTF8", "PYTHONPATH"):
        env.pop(key, None)
    env.update(overrides)
    return env


def _run_cli(*args: str, env_overrides: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(TALENT_SEARCH_SCRIPT), *args],
        cwd=str(REPO_ROOT),
        env=_isolated_env(**(env_overrides or {})),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=15,
    )


class TestTalentSearchEngine(unittest.TestCase):

    def setUp(self):
        self.sample_candidate = CandidateProfile(
            index=1,
            name="Jane Doe, PhD",
            position="VP of Clinical AI",
            company="HealthCorp Global",
            background="Former Director of AI at MedTech Inc. PhD in Computer Science from MIT.",
            expertise="Large Language Models in EHR, ambient scribe development, HIPAA-compliant cloud architectures.",
            source_url="https://example.com/leadership/jane-doe",
            source_title="HealthCorp Leadership Bio",
        )

    def test_candidate_to_markdown_row(self):
        row = self.sample_candidate.to_markdown_row()
        self.assertTrue(row.startswith("| 1 | Jane Doe, PhD | VP of Clinical AI |"))
        self.assertIn("[HealthCorp Leadership Bio](https://example.com/leadership/jane-doe)", row)
        self.assertEqual(row.count("|"), 8)

    def test_candidate_validation_success(self):
        self.assertEqual(self.sample_candidate.validate(), [])

        uppercase_and_padded = CandidateProfile(
            index=2,
            name="Alex Smith",
            position="CIO",
            company="Acme Health",
            background="15 years healthcare IT.",
            expertise="Cloud modernization.",
            source_url="  HTTPS://example.com/bio_(exec)  ",
        )
        self.assertEqual(uppercase_and_padded.validate(), [])

    def test_candidate_validation_failure(self):
        invalid_candidate = CandidateProfile(
            index=1,
            name="",
            position="n/a",
            company="",
            background="Test",
            expertise="Test",
            source_url="not-a-url",
        )
        errors = invalid_candidate.validate()
        self.assertGreaterEqual(len(errors), 4)
        self.assertTrue(any("Full Name" in e for e in errors))
        self.assertTrue(any("Current Position" in e for e in errors))
        self.assertTrue(any("Current Company" in e for e in errors))
        self.assertTrue(any("Source URL" in e for e in errors))

    def test_candidate_validation_rejects_malformed_urls_and_empty_fields(self):
        for bad_url in ("https://", "https://example.com/a b", "javascript:alert(1)", "ftp://example.com/x"):
            profile = CandidateProfile(
                index=1,
                name="Jane Doe",
                position="CIO",
                company="Acme",
                background="Background",
                expertise="Expertise",
                source_url=bad_url,
            )
            self.assertTrue(any("Source URL" in e for e in profile.validate()), msg=f"Should reject {bad_url!r}")

        empty_bg = CandidateProfile(
            index=0,
            name="Jane Doe",
            position="CIO",
            company="Acme",
            background="   ",
            expertise="",
            source_url="https://example.com/bio",
        )
        errors = empty_bg.validate()
        self.assertTrue(any("Index" in e for e in errors))
        self.assertTrue(any("Background" in e for e in errors))
        self.assertTrue(any("Expertise" in e for e in errors))

    def test_escaped_pipe_markdown_round_trip_and_idempotence(self):
        profile = CandidateProfile(
            index=1,
            name="Jane Doe | MD",
            position="CIO | CDO",
            company="Apex | Health",
            background="Led IT | Digital at Metro Health.",
            expertise="Cloud migration | Clinical AI.",
            source_url="https://en.wikipedia.org/wiki/Jane_Doe_(executive)",
            source_title="Apex | Bio",
        )
        # Idempotent escaping
        self.assertEqual(profile.clean_text("CIO | CDO"), r"CIO \| CDO")
        self.assertEqual(profile.clean_text(r"CIO \| CDO"), r"CIO \| CDO")

        table_md = render_markdown_table([profile])
        is_valid, errors, warnings = validate_markdown_output(table_md, min_candidates=1, strict_no_filler=True)
        self.assertTrue(is_valid, msg=f"Errors: {errors}")
        self.assertEqual(warnings, [])

        parsed = parse_markdown_table(table_md)
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0].name, "Jane Doe | MD")
        self.assertEqual(parsed[0].position, "CIO | CDO")
        self.assertEqual(parsed[0].company, "Apex | Health")
        self.assertEqual(parsed[0].background, "Led IT | Digital at Metro Health.")
        self.assertEqual(parsed[0].expertise, "Cloud migration | Clinical AI.")
        self.assertEqual(parsed[0].source_title, "Apex | Bio")
        self.assertEqual(parsed[0].source_url, "https://en.wikipedia.org/wiki/Jane_Doe_(executive)")
        self.assertEqual(render_markdown_table(parsed), table_md)

    def test_parse_markdown_table_strips_utf8_bom(self):
        table_md = "\ufeff" + render_markdown_table([self.sample_candidate])
        parsed = parse_markdown_table(table_md)
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0].name, self.sample_candidate.name)

    def test_search_strategy_generation(self):
        strategy = SearchStrategy.generate(
            role="Chief Information Security Officer",
            industry="Healthcare",
            location="United States",
            keywords=["Zero Trust", "HITRUST"],
        )
        self.assertEqual(strategy.role, "Chief Information Security Officer")
        self.assertEqual(strategy.industry, "Healthcare")
        self.assertEqual(len(strategy.queries), 6)
        self.assertTrue(strategy.queries[1].startswith("(site:businesswire.com OR site:prnewswire.com)"))
        self.assertIn('("DEF 14A" OR "Form 10-K")', strategy.queries[4])
        self.assertIn('"HITRUST"', strategy.queries[4])
        self.assertTrue(any("site:linkedin.com/in" in q for q in strategy.queries))

    def test_search_strategy_strips_blank_and_quoted_terms(self):
        strategy = SearchStrategy.generate(
            role='Chief "AI" Officer',
            industry="Healthcare",
            location="   ",
            keywords=["", "  ", 'AI "Gen"'],
        )
        self.assertEqual(strategy.keywords, ["AI Gen"])
        for query in strategy.queries:
            self.assertNotIn('""', query)
            self.assertNotIn('"AI "Gen""', query)
            self.assertIn('"AI Gen"', query)
            self.assertIn('"Chief AI Officer"', query)

    def test_render_and_parse_markdown_table(self):
        candidates = get_curated_sample_profiles("cio")
        self.assertEqual(len(candidates), 5)
        for c in candidates:
            self.assertIn("example.com", c.source_url)

        table_md = render_markdown_table(candidates)
        self.assertIn("| # | Full Name | Current Position |", table_md)

        parsed = parse_markdown_table(table_md)
        self.assertEqual(len(parsed), 5)
        self.assertEqual(parsed[0].name, candidates[0].name)
        self.assertEqual(parsed[0].company, candidates[0].company)
        self.assertTrue(parsed[0].source_url.startswith("https://"))

    def test_json_and_csv_export(self):
        candidates = get_curated_sample_profiles("actuary")
        for c in candidates:
            self.assertIn("example.com", c.source_url)

        json_out = render_json(candidates)
        data = json.loads(json_out)
        self.assertEqual(len(data), 5)
        self.assertEqual(data[0]["current_position"], candidates[0].position)

        csv_out = render_csv(candidates)
        self.assertIn("full_name,current_position", csv_out)
        self.assertIn("Sarah Jenkins", csv_out)


class TestTalentSearchCLI(unittest.TestCase):

    def test_default_mode_fails_closed_without_sample_or_queries_only(self):
        res = _run_cli("--role", "CISO", "--industry", "Fintech", "--count", "2")
        self.assertEqual(res.returncode, 2)
        self.assertEqual(res.stdout.strip(), "")
        self.assertIn("--sample", res.stderr)
        self.assertIn("--generate-queries-only", res.stderr)

    def test_explicit_sample_mode_respects_count_and_cp1252_stdio(self):
        res = _run_cli(
            "--sample",
            "--role",
            "Chief Information Officer",
            "--count",
            "3",
            env_overrides={"PYTHONIOENCODING": "cp1252"},
        )
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        parsed = parse_markdown_table(res.stdout)
        self.assertEqual(len(parsed), 3)

    def test_generate_queries_only_writes_output_file(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            out_path = Path(tmpdir) / "queries.txt"
            res = _run_cli(
                "--role",
                "CISO",
                "--industry",
                "Fintech",
                "--generate-queries-only",
                "--output",
                str(out_path),
            )
            self.assertEqual(res.returncode, 0, msg=res.stderr)
            self.assertTrue(out_path.is_file())
            content = out_path.read_text(encoding="utf-8")
            self.assertIn("[1]", content)
            self.assertIn("[6]", content)

    def test_invalid_count_output_and_role_flags_fail_closed(self):
        for bad_args in (
            ("--sample", "--count", "-1"),
            ("--sample", "--count", "0"),
            ("--sample", "--output", ""),
            ("--sample", "--role", "   "),
            ("--sample", "--industry", ""),
        ):
            res = _run_cli(*bad_args)
            self.assertEqual(res.returncode, 2, msg=f"Expected exit 2 for {bad_args}, got {res.returncode}")

    def test_unwritable_output_returns_clean_error(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            bad_path = Path(tmpdir) / "missing_dir" / "out.md"
            res = _run_cli("--sample", "--output", str(bad_path))
            self.assertEqual(res.returncode, 1)
            self.assertNotIn("Traceback", res.stderr)
            self.assertIn("Error writing file", res.stderr)

    def test_csv_output_uses_single_crlf_without_double_cr(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            csv_path = Path(tmpdir) / "candidates.csv"
            res = _run_cli("--sample", "--format", "csv", "--output", str(csv_path))
            self.assertEqual(res.returncode, 0, msg=res.stderr)
            raw = csv_path.read_bytes()
            self.assertIn(b"\r\n", raw)
            self.assertNotIn(b"\r\r\n", raw)
            with open(csv_path, "r", encoding="utf-8", newline="") as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), 5)


class TestPackagingMetadata(unittest.TestCase):

    def test_pyproject_metadata_and_setuptools_discovery(self):
        pyproject_text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('requires = ["setuptools>=77.0.3"]', pyproject_text)
        self.assertNotIn("License :: OSI Approved :: Apache Software License", pyproject_text)
        self.assertIn('include = ["scripts*"]', pyproject_text)

        if importlib.util.find_spec("setuptools") is not None:
            from setuptools.config.pyprojecttoml import apply_configuration
            from setuptools.dist import Distribution

            dist = Distribution()
            apply_configuration(dist, REPO_ROOT / "pyproject.toml")
            dist.set_defaults()
            self.assertEqual(dist.packages, ["scripts"])
            console_scripts = dist.entry_points.get("console_scripts", [])
            self.assertTrue(any("talent-search = scripts.talent_search:main" in s for s in console_scripts))
            self.assertTrue(any("talent-validate = scripts.validate_output:main" in s for s in console_scripts))
            self.assertTrue(any("talent-prompts = scripts.generate_prompts:main" in s for s in console_scripts))


if __name__ == "__main__":
    unittest.main()
