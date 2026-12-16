"""Testes unitários para WorkspaceToolkit."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from code_review_agent.tools import WorkspaceToolkit


class WorkspaceToolkitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp_dir.name)
        (self.root / "src").mkdir()
        (self.root / "src" / "app.py").write_text(
            "def add(a: int, b: int) -> int:\n    return a + b\n\ndef mul(a: int, b: int) -> int:\n    return a * b\n",
            encoding="utf-8",
        )
        (self.root / "__pycache__").mkdir()
        (self.root / "__pycache__" / "app.cpython-315.pyc").write_text("bin", encoding="utf-8")
        self.toolkit = WorkspaceToolkit(self.root)

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_list_files_ignores_cache_dirs(self) -> None:
        result = self.toolkit.list_files()
        self.assertEqual(result["files"], ["src/app.py"])
        self.assertFalse(result["truncated"])

    def test_read_file_slice_and_blocks_traversal(self) -> None:
        ok = self.toolkit.read_file("src/app.py", start_line=1, end_line=2)
        self.assertEqual(ok["total_lines"], 5)
        self.assertIn("1: def add(a: int, b: int) -> int:", ok["content"])
        self.assertNotIn("def mul", ok["content"])

        blocked = self.toolkit.read_file("../outside.txt")
        self.assertIn("Acesso negado", blocked["error"])

    def test_search_code_finds_matches_and_validates_regex(self) -> None:
        found = self.toolkit.search_code(r"def (add|mul)")
        self.assertEqual(found["count"], 2)
        self.assertEqual(found["matches"][0]["line"], 1)
        self.assertEqual(found["matches"][1]["line"], 4)

        invalid = self.toolkit.search_code("[unclosed")
        self.assertIn("error", invalid)

    def test_run_checks_respects_allow_exec_flag(self) -> None:
        disabled = self.toolkit.run_checks("python3 --version")
        self.assertIn("desabilitada", disabled["error"])

        enabled_toolkit = WorkspaceToolkit(self.root, allow_exec=True)
        enabled = enabled_toolkit.run_checks("python3 -c 'print(42)'")
        self.assertTrue(enabled["ok"])
        self.assertEqual(enabled["stdout"].strip(), "42")

    def test_git_status_and_diff(self) -> None:
        subprocess.run(["git", "init"], cwd=self.root, check=True, capture_output=True)
        subprocess.run(
            ["git", "config", "user.email", "test@example.com"],
            cwd=self.root,
            check=True,
            capture_output=True,
        )
        subprocess.run(
            ["git", "config", "user.name", "Test"],
            cwd=self.root,
            check=True,
            capture_output=True,
        )
        subprocess.run(["git", "add", "src/app.py"], cwd=self.root, check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=self.root, check=True, capture_output=True)

        (self.root / "src" / "app.py").write_text(
            "def add(a: int, b: int) -> int:\n    return a + b + 1\n",
            encoding="utf-8",
        )

        status = self.toolkit.git_status()
        self.assertIn("src/app.py", status["status"])

        diff = self.toolkit.git_diff()
        self.assertIn("+    return a + b + 1", diff["diff"])

        rejected = self.toolkit.git_diff(target="--output=/tmp/x")
        self.assertIn("inválido", rejected["error"])


if __name__ == "__main__":
    unittest.main()
