"""The HTTPS client must preserve the active login if replacement fails."""

import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/synrise-tfus/scripts"))
import synrise_tfus_cli as cli


class SessionTests(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.root = Path(home.name)
        self.config, self.cookies = self.root / "config.json", self.root / "session.cookies"
        env = patch.dict(os.environ, {}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        cfg = patch.multiple(
            cli, STATE_DIR=self.root, CONFIG_PATH=self.config, COOKIE_PATH=self.cookies
        )
        cfg.start()
        self.addCleanup(cfg.stop)
        self.client = cli.SynriseClient(server="https://example.invalid")
        self.client.cookies = {"tfus_account_session": "before"}
        self.client.csrf_token = "before"
        self.client.token = "old"
        self.config.write_text("{}", encoding="utf-8")
        self.cookies.write_text("{}", encoding="utf-8")

    def login_reply(self, *args, **kwargs):
        self.assertFalse(self.client.cookies)
        self.assertFalse(self.client.token)
        self.client.cookies = {"tfus_account_session": "after"}
        return (200, {}, b'{"csrf_token":"after"}')

    def test_success(self):
        with patch.object(self.client, "request_raw", side_effect=self.login_reply):
            self.client.login("example", "test")
        self.assertEqual(self.client.csrf_token, "after")
        self.assertIn("after", self.cookies.read_text(encoding="utf-8"))

    def test_write_failure_restores_both_files(self):
        with (
            patch.object(self.client, "request_raw", side_effect=self.login_reply),
            patch.object(cli, "_save_config", side_effect=OSError),
        ):
            with self.assertRaises(OSError):
                self.client.login("example", "test")
        self.assertEqual(self.client.token, "old")
        self.assertEqual(self.client.cookies, {"tfus_account_session": "before"})
        self.assertEqual(self.config.read_bytes(), b"{}")
        self.assertEqual(self.cookies.read_bytes(), b"{}")

    def test_incomplete_reply_preserves_session(self):
        with patch.object(self.client, "request_raw", return_value=(200, {}, b"{}")):
            with self.assertRaises(SystemExit):
                self.client.login("example", "test")
        self.assertEqual(self.client.csrf_token, "before")
        self.assertEqual(self.client.cookies, {"tfus_account_session": "before"})
