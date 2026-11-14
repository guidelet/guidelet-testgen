import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from testgen.statement_integrity import statement_issues

ROOT = Path(__file__).resolve().parents[1]
TRUNCATED = """# T

## Problem Statement

Do it.

## Input

The first line contains two positive integers a and b (1 ≤ a If there is no way, print "NO".

## Examples

## Sample Input 1
```text
2 162
```
"""


class StatementIntegrityTests(unittest.TestCase):
    def test_truncated_statement_is_an_error(self):
        errors = statement_issues(TRUNCATED)["errors"]
        self.assertIn("missing_output_section", errors)
        self.assertTrue(any("truncation" in e for e in errors))

    def test_lost_exponent_is_a_warning_only(self):
        text = "## Input\n\nx (1 ≤ x ≤ 109), q (1 ≤ q ≤ 5·105)\n\n## Output\n\nprint\n"
        issues = statement_issues(text)
        self.assertEqual(issues["errors"], [])
        self.assertIn("lost_exponent x2", issues["warnings"][0])
        self.assertEqual(statement_issues("## Input\n\n1 ≤ n ≤ 1000\n\n## Output\n\nx\n"),
                         {"errors": [], "warnings": []})

    def test_repair_script_restores_sections_and_keeps_the_original(self):
        with tempfile.TemporaryDirectory() as tmp:
            problem = Path(tmp, "cfx")
            problem.mkdir()
            (problem / "statement.md").write_text(TRUNCATED, encoding="utf-8")
            fixes = Path(tmp, "fix.json")
            fixes.write_text(json.dumps({"problems": {"cfx": {
                "input": "a and b (1 ≤ a < b ≤ 10^9).", "output": "Print NO or YES."}}}),
                encoding="utf-8")
            run = subprocess.run([sys.executable, str(ROOT / "scripts/repair_statements.py"),
                                  tmp, str(fixes), "--apply"], capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            text = (problem / "statement.md").read_text(encoding="utf-8")
            self.assertIn("1 ≤ a < b ≤ 10^9", text)
            self.assertIn("## Output\n\nPrint NO or YES.", text)
            self.assertIn("## Sample Input 1", text)
            self.assertEqual(statement_issues(text)["errors"], [])
            backups = list(problem.glob("statement.md.orig-*"))
            self.assertEqual(len(backups), 1)
            self.assertEqual(backups[0].read_text(encoding="utf-8"), TRUNCATED)


if __name__ == "__main__":
    unittest.main()
