"""First-use errors must be actionable without leaking filenames."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).resolve().parents[1] / "devevidence.py"


class Feedback(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for name in ("source", "report", "file"):
            (self.root / name).write_bytes(name.encode())
        self.create = ["record", "build", "--release", "r1", "--run-id", "trial",
                       "--context", "unit", "--input", "source", "--artifact", "file",
                       "--report", "report", "--outcome", "passed", "--out", "first.json"]
        self.invoke(0, *self.create)

    def invoke(self, code, *args):
        p = subprocess.run([sys.executable, "-I", "-B", str(CLI), *args], cwd=self.root,
                           text=True, capture_output=True, timeout=10)
        self.assertEqual(p.returncode, code, p.stdout)
        self.assertFalse(p.stderr)
        self.assertNotIn("private-marker", p.stdout)
        self.assertNotIn(str(self.root), p.stdout)
        return p.stdout

    def test_file_role_not_path(self):
        for role, name in (("input", "source"), ("report", "report"), ("artifact", "file")):
            args = ["private-marker" if item == name else item for item in self.create]
            doc = json.loads(self.invoke(3, *args, "--json"))
            self.assertEqual(doc["error"], "unavailable_file")
            self.assertEqual(doc["role"], role)
            self.assertFalse(doc["reusable"])
            self.assertIn("--" + role, self.invoke(3, *args))

    def test_missing_observation_is_not_an_unrecorded_stage(self):
        doc = json.loads(self.invoke(3, "check", "private-marker.json", "--json"))
        self.assertEqual(doc["role"], "receipt")
        self.assertIn("receipt", self.invoke(3, "check", "private-marker.json"))
        self.assertIn("not proof of failure", self.invoke(1, "check", "first.json", "--require", "run"))

    def test_windows_hint_keeps_path_validation(self):
        self.assertIn("forward slashes", self.invoke(3, "check", r".\first.json"))
        self.assertIn("--out", self.invoke(3, *self.create))
        self.assertIn("check --help", self.invoke(3, "check", "first.json", "--unknown"))

    def test_wrong_copy_hint_and_no_old_pass(self):
        output = self.invoke(2, "check", "first.json", "--against", "source")
        self.assertIn("--against", output)
        self.assertNotIn("passed", output)
        self.assertNotIn("test=withheld", output)
        self.assertIn("build=withheld", output)
