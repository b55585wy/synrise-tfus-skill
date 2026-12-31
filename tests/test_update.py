"""Use deterministic release responses. No GitHub access during the tests."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

SKILL = Path(__file__).resolve().parents[1] / "skills/synrise-tfus"
sys.path.insert(0, str(SKILL / "scripts"))
import update_skill as u


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "synrise-tfus"
        shutil.copytree(SKILL, self.root)
        self.before = self.contents()
        self.files = {p: ("release " + p).encode() for p in u.FILES}
        self.meta = json.dumps(
            {
                "version": "9.0.1",
                "files": {p: hashlib.sha256(raw).hexdigest() for p, raw in self.files.items()},
            }
        ).encode()
        self.release = dict(
            tag_name="v9.0.1",
            draft=False,
            prerelease=False,
            body="skill-manifest-sha256: " + hashlib.sha256(self.meta).hexdigest(),
        )
        mock = patch.object(u, "download", side_effect=self.respond)
        self.download = mock.start()
        self.addCleanup(mock.stop)
        flag = patch.dict(os.environ, {"SYNRISE_TFUS_AUTO_UPDATE": "1"})
        flag.start()
        self.addCleanup(flag.stop)

    def respond(self, url):
        if url == u.LATEST:
            return json.dumps(self.release).encode()
        self.assertTrue(url.startswith(u.RAW + "v9.0.1/skills/synrise-tfus/"))
        name = url.split("/skills/synrise-tfus/")[1]
        return self.meta if name == u.MANIFEST else self.files[name]

    def contents(self):
        return {p: (self.root / p).read_bytes() for p in (*u.FILES, u.MANIFEST)}

    def test_preview_then_apply_then_noop(self):
        self.assertEqual(u.update(self.root, False)["state"], "available")
        self.assertEqual(self.contents(), self.before)
        self.assertEqual(u.update(self.root, True)["state"], "updated")
        self.assertEqual(self.contents(), {**self.files, u.MANIFEST: self.meta})
        self.assertEqual(u.update(self.root, True)["state"], "current")

    def test_blocked_or_older_release_never_replaces_files(self):
        for key, value in (
            ("tag_name", "v1.0.0"),
            ("tag_name", "v9/../unsafe"),
            ("body", ""),
            ("draft", True),
            ("prerelease", True),
        ):
            with patch.dict(self.release, {key: value}):
                self.assertNotEqual(u.update(self.root, True)["state"], "updated")
                self.assertEqual(self.contents(), self.before)

    def test_local_edits_and_unavailable_network(self):
        self.download.side_effect = TimeoutError()
        self.assertEqual(u.update(self.root, True)["state"], "offline")
        self.assertEqual(self.contents(), self.before)
        (self.root / "SKILL.md").write_bytes(b"personal changes")
        self.assertEqual(u.update(self.root, True)["state"], "modified")
        self.assertEqual((self.root / "SKILL.md").read_bytes(), b"personal changes")

    def test_invalid_manifest_or_payload_cannot_replace_installed_files(self):
        with patch.dict(self.files, {"SKILL.md": b"corrupt"}):
            self.assertEqual(u.update(self.root, True)["state"], "rejected")
        self.meta += b" "
        self.assertEqual(u.update(self.root, True)["state"], "rejected")
        self.assertEqual(self.contents(), self.before)

    def test_rollback_on_interrupted_replacement(self):
        real = os.replace
        calls = []

        def fail_second(src, dst):
            calls.append(dst)
            if len(calls) == 2:
                raise PermissionError("denied")
            real(src, dst)

        with patch.object(os, "replace", side_effect=fail_second):
            self.assertEqual(u.update(self.root, True)["state"], "unchanged")
        self.assertEqual(self.contents(), self.before)

    def test_disabled_busy_no_network(self):
        with patch.dict(os.environ, {"SYNRISE_TFUS_AUTO_UPDATE": "0"}):
            self.assertEqual(u.update(self.root, True)["state"], "disabled")
        (self.root / u.LOCK).mkdir()
        self.assertEqual(u.update(self.root, True)["state"], "busy")
        self.download.assert_not_called()

    def test_unknown_file_in_manifest_and_path_escape(self):
        info = json.loads(self.meta)
        info["files"]["../extra"] = info["files"]["SKILL.md"]
        self.meta = json.dumps(info).encode()
        self.release["body"] = "skill-manifest-sha256: " + hashlib.sha256(self.meta).hexdigest()
        self.assertEqual(u.update(self.root, True)["state"], "rejected")
        self.assertFalse((self.root.parent / "extra").exists())
        self.assertEqual(self.contents(), self.before)
