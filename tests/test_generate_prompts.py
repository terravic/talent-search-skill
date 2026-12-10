"""
Unit and CLI regression tests for Prompt Generator.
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

from scripts.generate_prompts import PROMPT_TEMPLATES, build_system_and_user_prompt  # noqa: E402

PROMPTS_SCRIPT = REPO_ROOT / "scripts" / "generate_prompts.py"


def _isolated_env(**overrides: str) -> dict:
    env = os.environ.copy()
    for key in ("PYTHONIOENCODING", "PYTHONUTF8", "PYTHONPATH"):
        env.pop(key, None)
    env.update(overrides)
    return env


def _run_cli(*args: str, env_overrides: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(PROMPTS_SCRIPT), *args],
        cwd=str(REPO_ROOT),
        env=_isolated_env(**(env_overrides or {})),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=15,
    )


class TestPromptGenerator(unittest.TestCase):

    def test_custom_prompt_generation(self):
        prompt = build_system_and_user_prompt(
            role="Chief Medical Officer",
            industry="Integrated Delivery Networks",
            count=5,
            focus="Ambient AI clinical documentation",
            location="United States",
            strict_table_only=True,
        )
        self.assertIn("Chief Medical Officer", prompt)
        self.assertIn("Integrated Delivery Networks", prompt)
        self.assertIn("Ambient AI clinical documentation", prompt)
        self.assertIn("Output ONLY the single Markdown table", prompt)
        self.assertIn("<talent_intelligence_request>", prompt)

    def test_presets_exist(self):
        self.assertIn("healthcare_cio", PROMPT_TEMPLATES)
        self.assertIn("chief_actuary", PROMPT_TEMPLATES)
        self.assertIn("vp_healthcare_ai", PROMPT_TEMPLATES)

    def test_build_prompt_rejects_invalid_boundaries(self):
        with self.assertRaises(ValueError):
            build_system_and_user_prompt(role="CIO", industry="Healthcare", count=0)
        with self.assertRaises(ValueError):
            build_system_and_user_prompt(role="   ", industry="Healthcare", count=5)
        with self.assertRaises(ValueError):
            build_system_and_user_prompt(role="CIO", industry="", count=5)


class TestPromptGeneratorCLI(unittest.TestCase):

    def test_list_presets_works_under_cp437_and_ascii(self):
        for enc in ("cp437", "ascii"):
            res = _run_cli("--list-presets", env_overrides={"PYTHONIOENCODING": enc})
            self.assertEqual(res.returncode, 0, msg=f"encoding={enc} stderr={res.stderr}")
            self.assertIn("- healthcare_cio", res.stdout)

    def test_preset_respects_cli_overrides(self):
        res = _run_cli("--preset", "healthcare_cio", "--count", "10", "--location", "Europe")
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        self.assertIn("exactly 10 top-tier", res.stdout)
        self.assertIn("**Target Count (N):** 10", res.stdout)
        self.assertIn("**Geographic Scope:** Europe", res.stdout)
        self.assertIn("Chief Information Officer / Chief Digital Officer", res.stdout)

    def test_invalid_count_and_empty_output_fail_closed(self):
        for bad_args in (
            ("--count", "-3"),
            ("--count", "0"),
            ("--output", ""),
            ("--role", "   "),
            ("--industry", ""),
        ):
            res = _run_cli(*bad_args)
            self.assertEqual(res.returncode, 2, msg=f"Expected exit 2 for {bad_args}, got {res.returncode}")

    def test_unwritable_output_returns_clean_error(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            bad_path = Path(tmpdir) / "missing_dir" / "prompt.txt"
            res = _run_cli("--preset", "healthcare_cio", "--output", str(bad_path))
            self.assertEqual(res.returncode, 1)
            self.assertNotIn("Traceback", res.stderr)
            self.assertIn("Error writing file", res.stderr)


if __name__ == "__main__":
    unittest.main()
