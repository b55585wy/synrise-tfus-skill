"""No credentials or private service required. The stand-in only echoes its argv."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "skills/synrise-tfus/scripts/synrise_tfus_cli.py"


class ResearchCLI(unittest.TestCase):
    def setUp(self):
        space = tempfile.TemporaryDirectory(prefix="tfus trial ")
        self.addCleanup(space.cleanup)
        self.home = Path(space.name).resolve()
        self.config = self.home / ".synrise-tfus" / "research.json"
        self.config.parent.mkdir()
        self.client = self.home / "review.py"
        self.client.write_text(
            "import json, sys\n"
            "print(json.dumps(sys.argv[1:]))\n"
            "sys.exit(2 if '--both' in sys.argv else 0)\n",
            encoding="utf-8",
        )
        self.binding = {
            "client": str(self.client),
            "sha256": hashlib.sha256(self.client.read_bytes()).hexdigest(),
        }

    def bind(self):
        self.config.write_text(json.dumps(self.binding), encoding="utf-8")

    def invoke(self, *args, code=0):
        env = dict(
            os.environ,
            HOME=str(self.home),
            USERPROFILE=str(self.home),
            SYNRISE_TFUS_SERVER="unsupported://test",
            PYTHONUTF8="1",
        )
        result = subprocess.run(
            [sys.executable, "-B", str(CLI), "research", *args],
            cwd=self.home,
            env=env,
            capture_output=True,
            encoding="utf-8",
            timeout=10,
        )
        self.assertEqual(result.returncode, code, result.stderr)
        self.assertNotIn(str(self.home), result.stdout + result.stderr)
        return result.stdout

    def test_check_uses_only_saved_client_preflight(self):
        self.bind()
        self.assertEqual(json.loads(self.invoke("check")), ["--version", "--json"])

    def test_no_implicit_client_in_working_directory_or_http_fallback(self):
        data = json.loads(self.invoke("progress", "--both", "--json", code=2))
        self.assertEqual(data["state"], "not_connected")
        self.assertNotIn("total", data)

    def test_malformed_untrusted_or_changed_binding(self):
        for value in ("", "[]", "{" + " " * 8192 + "}", "{bad"):
            self.config.write_text(value, encoding="utf-8")
            self.assertEqual(json.loads(self.invoke("check", code=2))["state"], "unverified")
        for key, value in (
            ("client", "review.py"),
            ("client", "https://example.invalid/x"),
            ("sha256", ""),
            ("sha256", "0" * 64),
        ):
            original = self.binding[key]
            self.binding[key] = value
            self.bind()
            self.assertEqual(json.loads(self.invoke("check", code=2))["state"], "unverified")
            self.binding[key] = original
        self.bind()
        self.client.write_text("raise SystemExit(99)", encoding="utf-8")
        self.assertEqual(json.loads(self.invoke("check", code=2))["state"], "unverified")

    def test_partial_result_retains_output_and_exit_code(self):
        args = ["progress", "--both", "--json"]
        self.bind()
        self.assertEqual(json.loads(self.invoke(*args, code=2)), args)

    def test_queries_and_handoff_keep_exact_arguments(self):
        self.bind()
        for args in (
            ["workspace", "A 方向 & b", "--kind", "tasks", "--json"],
            ["--local", "studies", "--json"],
            ["gpu", "--json"],
            ["compare", "--study", "example", "--json"],
            ["repeats", "--study", "example", "--json"],
            ["handoff", "--job", "test", "--out", "new view.json"],
            ["verify", "new view.json", "--current", "--json"],
            ["open", "--handoff", "new view.json"],
        ):
            self.assertEqual(json.loads(self.invoke(*args)), args)

    def test_disallowed_actions_and_invalid_scopes(self):
        self.bind()
        for args in (
            [],
            ["train", "start"],
            ["login"],
            ["signoff"],
            ["submit-model"],
            ["check", "--run"],
            ["--local", "progress", "--both"],
        ):
            self.assertEqual(self.invoke(*args, code=2), "")


if __name__ == "__main__":
    unittest.main()
