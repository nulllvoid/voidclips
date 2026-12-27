"""Exercise Git transitions only in disposable local repositories."""
import hashlib
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from tools import pipeline


class Promotion(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(pipeline, "ROOT", self.root))
        self.checks = self.enterContext(patch.object(pipeline, "run_checks"))
        self.git("init", "--quiet", "--initial-branch=master")
        for name in ("Start VOIDCLIPS.cmd", "README.md", "requirements.txt",
                     "studio/server.py", "studio/static/index.html", "docs/Roles.md",
                     "tests/test_workflow.py"):
            path = self.root/name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"base\n")
        (self.root/".gitignore").write_bytes(b"/dist/\n/.studio/\n")
        self.base = self.commit()
        pipeline.start("feature/first")
        (self.root/"studio/server.py").write_bytes(b"updated\n")
        self.head = self.commit()

    def git(self, *args):
        return pipeline.git("-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
                            "-c", "commit.gpgSign=false", "-c", "core.autocrlf=input", *args)

    def commit(self):
        self.git("add", ".")
        self.git("commit","--quiet","-m","fixture")
        return self.git("rev-parse","HEAD")

    def test_promotion_uses_one_commit_and_excludes_private_data(self):
        (self.root/".studio").mkdir()
        (self.root/".studio/private").write_text("not for packaging")
        def verify(tree):
            self.assertFalse((tree/".studio").exists())
            self.assertEqual((tree/"studio/server.py").read_text(),"updated\n")
            (tree/"studio/server.py").write_text("test output")
        self.checks.side_effect=verify
        pipeline.pipeline("promote")
        self.assertEqual(self.git("branch","--show-current"),"master")
        self.assertEqual(self.git("rev-parse","master"),self.head)
        artifact=self.root/"dist"/f"voidclips-{self.head}.zip"
        with zipfile.ZipFile(artifact) as z:
            self.assertEqual(z.read("studio/server.py").decode().strip(),"updated")
            self.assertFalse(any(n.startswith(("tests/",".studio/")) for n in z.namelist()))
        digest=hashlib.sha256(artifact.read_bytes()).hexdigest()
        self.assertEqual(artifact.with_suffix(".zip.sha256").read_text().split()[0],digest)
        with self.assertRaisesRegex(ValueError,"change branch"):
            pipeline.pipeline("promote")

    def test_failed_check_never_promotes_or_delivers(self):
        self.checks.side_effect=subprocess.CalledProcessError(1,"test")
        with self.assertRaises(subprocess.CalledProcessError):
            pipeline.pipeline("promote")
        self.assertEqual(self.git("rev-parse","master"),self.base)
        self.assertFalse((self.root/"dist").exists())

    def test_dirty_remote_and_stale_base_refused(self):
        changed=self.root/"unrelated"
        changed.write_text("preserve this")
        with self.assertRaisesRegex(ValueError,"dirty"):
            pipeline.pipeline("promote")
        self.assertEqual(changed.read_text(),"preserve this")
        changed.unlink()
        self.git("remote","add","origin",str(self.root))
        with self.assertRaisesRegex(ValueError,"pull request"):
            pipeline.pipeline("promote")
        self.git("remote","remove","origin")
        self.git("switch","--quiet","master")
        (self.root/"README.md").write_bytes(b"separate update\n")
        other=self.commit()
        self.git("switch","--quiet","feature/first")
        with self.assertRaisesRegex(ValueError,"current master"):
            pipeline.pipeline("promote")
        self.checks.assert_not_called()
        self.assertEqual(self.git("rev-parse","master"),other)

    def test_moving_candidate_is_not_promoted(self):
        def move(tree):
            (self.root/"README.md").write_bytes(b"unverified\n")
            self.commit()
        self.checks.side_effect=move
        with self.assertRaisesRegex(ValueError,"HEAD changed"):
            pipeline.pipeline("promote")
        self.assertEqual(self.git("rev-parse","master"),self.base)

    def test_new_work_starts_from_master_and_bad_release_file_is_blocked(self):
        with self.assertRaises(ValueError):
            pipeline.start("master")
        pipeline.start("fix/second")
        self.assertEqual(self.git("rev-parse","HEAD"),self.base)
        (self.root/"studio/secret.txt").write_text("dummy")
        self.commit()
        with self.assertRaisesRegex(ValueError,"Unexpected release file"):
            pipeline.pipeline("promote")
        self.assertEqual(self.git("rev-parse","master"),self.base)
