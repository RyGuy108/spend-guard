import contextlib
import io
import json
import os
import subprocess
import sys
import unittest

from spendguard.cli import main

EX = os.path.join(os.path.dirname(__file__), "..", "examples")


def run(*args):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = main(list(args))
    return code, buf.getvalue()


class CliTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        subprocess.run([sys.executable, os.path.join(EX, "make_examples.py")], check=True)

    def test_markdown(self):
        code, out = run("--daily", f"{EX}/daily.csv", "--edits", f"{EX}/edits.csv",
                        "--today", "2026-12-13")
        self.assertEqual(code, 0)
        self.assertIn("| meta-lookalike | Meta | $40.00 | $48.00 | +20.0% | raise |", out)
        self.assertIn("New creative due:** youtube-shorts", out)

    def test_json(self):
        _, out = run("--daily", f"{EX}/daily.csv", "--today", "2026-12-13", "--format", "json")
        data = json.loads(out)
        self.assertEqual(data["summary"]["budget_now"], 155.0)
        self.assertTrue(all("change_pct" in m for m in data["moves"]))


if __name__ == "__main__":
    unittest.main()
