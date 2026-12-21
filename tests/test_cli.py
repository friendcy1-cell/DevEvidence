"""Offline public contract tests. All inputs are synthetic, never application code."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).resolve().parents[1] / "devevidence.py"


class CliTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="example space ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for name in ["src.txt", "package.bin", "test.log", "build.log", "deploy.log", "run.log"]:
            self.write(name, "synthetic private value: " + name)

    def write(self, name, data):
        (self.root / name).write_text(data, encoding="utf-8")

    def call(self, *args, code=0):
        proc = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(CLI), *args, "--json"],
                              cwd=self.root, text=True, encoding="utf-8",
                              capture_output=True, timeout=10)
        self.assertEqual(proc.returncode, code, (proc.stdout, proc.stderr))
        self.assertEqual(proc.stderr, "")
        self.assertNotIn("synthetic private", proc.stdout)
        self.assertNotIn(str(self.root.name), proc.stdout)
        return json.loads(proc.stdout)

    def record(self, stage, *, version="v1", outcome="passed", run="batch1", code=0):
        args = ["record", stage, "--release", version, "--run-id", run,
                "--context", "portable", "--outcome", outcome, "--report", stage + ".log",
                "--out", stage + ".json"]
        if stage in ("test", "build"):
            args += ["--input", "src.txt"]
        if stage != "test":
            args += ["--artifact", "package.bin"]
        return self.call(*args, code=code)

    def check(self, *args, code=0):
        result = self.call("check", *args, code=code)
        self.assertEqual(result["exit_code"], code)
        self.assertEqual(result["reusable"], code == 0)
        if code in (2, 3):
            self.assertNotIn("passed", json.dumps(result))
        return result

    def test_only_observed_stages_are_supported(self):
        self.record("test")
        self.record("build")
        r = self.check("test.json", "build.json")
        self.assertEqual(r["stages"], {"test":"passed", "build":"passed",
                                       "deploy":"not_recorded", "run":"not_recorded"})
        self.assertEqual(r["decision"], "supported")
        self.assertNotIn("src.txt", json.dumps(r))

    def test_stale_input_and_missing_report(self):
        self.record("test")
        self.record("build")
        self.write("src.txt", "different")
        (self.root / "build.log").unlink()
        result = self.check("test.json", "build.json", code=2)
        self.assertEqual(result["decision"], "withheld")
        self.assertEqual({e["reason"] for e in result["issues"]}, {"changed", "missing"})

    def test_intentional_split_never_transfers_a_pass(self):
        self.record("test")
        self.record("build", version="v2")
        self.check("test.json")
        self.check("build.json")
        r = self.check("test.json", "build.json", code=2)
        self.assertIn("different_releases", [e["reason"] for e in r["issues"]])

    def test_swapped_artifact(self):
        self.record("build")
        self.write("package.bin", "another build of v1")
        r = self.check("build.json", code=2)
        self.assertEqual(r["issues"][0]["role"], "artifact")

    def test_missing_runtime_is_not_success(self):
        self.record("build")
        r = self.check("build.json", "--require", "run", code=1)
        self.assertEqual(r["decision"], "not_met")
        self.assertEqual(r["stages"]["run"], "not_recorded")

    def test_hand_off_another_filename_not_another_binary(self):
        self.record("build")
        self.write("전달 файл.bin", "synthetic private value: package.bin")
        r = self.check("build.json", "--against", "전달 файл.bin")
        self.assertTrue(r["target_matched"])
        self.write("전달 файл.bin", "different")
        r = self.check("build.json", "--against", "전달 файл.bin", code=2)
        self.assertFalse(r["target_matched"])
        self.assertEqual(r["issues"][0]["reason"], "different_target")

    def test_source_alone_cannot_cover_an_artifact(self):
        self.record("test")
        r = self.check("test.json", "--against", "package.bin", code=2)
        self.assertEqual(r["issues"][0]["reason"], "no_recorded_artifact")

    def test_old_folder_still_intact(self):
        self.record("build")
        self.check("build.json", "--expect-release", "v1", "--expect-run-id", "batch1")
        self.check("build.json", "--expect-release", "v2", code=2)
        self.check("build.json", "--expect-run-id", "batch2", code=2)

    def test_all_four_stages_are_independent(self):
        names = []
        for stage in ("test", "build", "run", "deploy"):
            self.record(stage)
            names.append(stage + ".json")
        r = self.check(*names, "--require", "deploy", "--require", "test")
        self.assertEqual(list(r["stages"].values()), ["passed"]*4)
        self.check(*reversed(names), "--expected-set", r["set_id"])
        self.check(*names[:-1], "--expected-set", r["set_id"], code=2)

    def test_no_source_to_artifact_jump(self):
        self.record("test")
        self.record("run")
        self.check("run.json")
        r = self.check("test.json", "run.json", code=2)
        self.assertIn("no_build_link", [i["reason"] for i in r["issues"]])

    def test_failed_or_inconclusive_is_never_supported(self):
        self.record("test", outcome="inconclusive")
        self.record("build", outcome="failed")
        r = self.check("test.json", "build.json", code=1)
        self.assertEqual(r["stages"]["test"], "inconclusive")
        self.assertEqual(r["stages"]["build"], "failed")

    def test_deploy_does_not_mean_run(self):
        self.record("deploy")
        r = self.check("deploy.json", "--require", "run", code=1)
        self.assertEqual(r["stages"]["deploy"], "passed")
        self.assertEqual(r["stages"]["run"], "not_recorded")

    def test_split_batches_cannot_support_one_another(self):
        self.record("build")
        self.record("run", run="batch2")
        r = self.check("build.json", "run.json", code=2)
        self.assertIn("different_runs", [i["reason"] for i in r["issues"]])

    def test_same_version_different_deliverables(self):
        self.record("build")
        self.write("other.bin", "separate")
        self.call("record", "run", "--release", "v1", "--run-id", "batch1",
                  "--context", "test", "--outcome", "passed", "--report", "run.log",
                  "--artifact", "other.bin", "--out", "run.json")
        r = self.check("build.json", "run.json", code=2)
        self.assertIn("different_artifacts", [i["reason"] for i in r["issues"]])

    def test_same_version_different_source_sets(self):
        self.record("test")
        self.call("record", "build", "--release", "v1", "--run-id", "batch1",
                  "--context", "test", "--outcome", "passed", "--report", "build.log",
                  "--input", "src.txt", "--input", "run.log",
                  "--artifact", "package.bin", "--out", "build.json")
        r = self.check("build.json", "test.json", code=2)
        self.assertIn("different_inputs", [i["reason"] for i in r["issues"]])

    def test_receipt_edit_requires_review_of_a_new_set(self):
        self.record("run", outcome="failed")
        first = self.check("run.json", code=1)
        f = self.root / "run.json"
        data = json.loads(f.read_text(encoding="utf-8"))
        data["outcome"] = "passed"
        self.write("run.json", json.dumps(data))
        r = self.check("run.json", "--expected-set", first["set_id"], code=2)
        self.assertEqual(r["issues"], [{"reason": "unexpected_set"}])

    def test_no_report_body_in_receipt_or_json(self):
        self.record("test")
        text = (self.root / "test.json").read_text(encoding="utf-8")
        self.assertNotIn("synthetic private", text)
        receipt = json.loads(text)
        digest = hashlib.sha256((self.root/"test.log").read_bytes()).hexdigest()
        self.assertEqual(receipt["report"]["sha256"], digest)
        self.write("test.log", "replace the report")
        r = self.check("test.json", code=2)
        self.assertNotIn("test.log", json.dumps(r))
        self.assertNotIn("batch1", json.dumps(r))
        d = self.check("test.json", "--details", code=2)
        self.assertEqual(d["issues"][0]["path"], "test.log")

    def test_repeat_record_does_not_overwrite(self):
        self.record("test")
        original = (self.root / "test.json").read_bytes()
        self.record("test", version="new", code=3)
        self.assertEqual((self.root / "test.json").read_bytes(), original)

    def test_invalid_or_duplicate_receipts(self):
        self.record("build")
        self.check("build.json", "build.json", code=3)
        self.check("missing.json", code=3)
        self.write("bad.json", '{"x":1,"x":2}')
        r = self.check("bad.json", code=3)
        self.assertEqual(r["error"], "duplicate_key")
        self.call("check", "build.json", "--unknown-option", "private-value", code=3)

    def test_demo_is_not_live_evidence(self):
        result = self.call("demo")
        self.assertFalse(result["reusable"])
        self.assertEqual([case["exit_code"] for case in result["cases"]], [0, 1, 2, 2, 2, 2])
        self.assertFalse((self.root / "test.json").exists())
