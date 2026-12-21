"""Small-input tests of the trust boundary. No network or other project needed."""
import copy
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("devevidence", Path(__file__).resolve().parents[1] / "devevidence.py")
ev = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ev)


class Boundaries(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        for name in ("a", "b", "report", "delivery", "build.log"):
            (self.root / name).write_bytes(b"fixture-" + name.encode())
        self.args = [self.root, "test", "1.0", "b7", "unit-mock", "passed",
                     ["a", "b"], "report", None, "t.json"]
        ev.record(*self.args)
        self.r = ev.load(self.root, "t.json")

    def test_unsafe_names_are_refused_on_every_host(self):
        for bad in ("", ".", "..", "../a", "/tmp/name", r"..\a", "a//b", "./a",
                    "a.", "b ", "COM1.log", "Lpt²", "nul", "conout$", "A:stream",
                    "C:/a", "file://server/share", "//host/dir", r"\\host\share",
                    "sub/../f", "a\n", "\x00", "a"*241, "\udfff"):
            with self.subTest(name=ascii(bad)), self.assertRaises(ev.Problem):
                ev.validate_path(bad)

    def test_invalid_output_never_created(self):
        for path in ["../receipt.json", "NUL.json", "report", "/out.json"]:
            with self.assertRaises(ev.Problem):
                ev.record(*self.args[:-1], path)

    def test_existing_files_never_rewritten(self):
        with self.assertRaises(FileExistsError):
            ev.record(*self.args)
        self.assertEqual(self.r, ev.load(self.root, "t.json"))

    def test_strict_receipt_fields(self):
        for key, value in (("format", "v9"), ("stage", "live"), ("outcome", True),
                           ("release", "a b"), ("context", []), ("run_id", ""),
                           ("recorded_at", "2026-02-30T04:03:02Z"), ("inputs", []),
                           ("report", {"path":"missing"}), ("extra", "x"),
                           ("inputs", [self.r["inputs"][0]] * 2)):
            with self.subTest(key=key), self.assertRaises((ev.Problem, ValueError)):
                ev.validate(dict(self.r, **{key:value}))

    def test_hash_and_alias_rules(self):
        for ref in [dict(self.r["report"], path="A"), dict(self.r["report"], sha256="0"*63),
                    dict(self.r["report"], sha256="G"*64), dict(self.r["report"], path="../f")]:
            with self.assertRaises(ev.Problem):
                ev.validate(dict(self.r, report=ref))

    def test_wrong_stage_shape(self):
        for stage in ("build", "deploy", "run"):
            with self.assertRaises(ev.Problem):
                ev.validate(dict(self.r, stage=stage))
        ev.validate(dict(self.r, stage="build", outcome="failed"))
        with self.assertRaises(ev.Problem):
            ev.validate(dict(self.r, artifact={"path":"delivery", "sha256":"a"*64}))

    def test_empty_report_not_evidence(self):
        (self.root/"report").write_bytes(b"")
        result = ev.check(self.root, ["t.json"])
        self.assertEqual(result["issues"][0]["reason"], "empty_file")
        self.assertFalse(result["reusable"])

    def test_empty_source_files_can_be_intentional(self):
        (self.root/"a").write_bytes(b"")
        ev.record(*self.args[:-1], "empty-input.json")
        self.assertTrue(ev.check(self.root, ["empty-input.json"])["reusable"])
        (self.root/"a").write_bytes(b"x")
        self.assertFalse(ev.check(self.root, ["empty-input.json"])["reusable"])

    def test_zero_byte_artifact_is_not_a_build(self):
        (self.root/"delivery").write_bytes(b"")
        with self.assertRaisesRegex(ev.Problem, "empty_file"):
            ev.record(self.root, "build", "v1", "batch", "local", "passed",
                      ["a"], "build.log", "delivery", "empty.json")

    def test_partial_reports_do_not_authorize_an_empty_target(self):
        self.args[1] = "build"
        self.args[-2] = "delivery"
        self.args[-1] = "build.json"
        ev.record(*self.args)
        (self.root/"empty").touch()
        r = ev.check(self.root, ["build.json"], against="empty")
        self.assertFalse(r["target_matched"])
        self.assertFalse(r["reusable"])

    def test_malformed_receipts(self):
        f = self.root / "bad.json"
        for value in [b"\xff", b"[]", b"null", b'{"stage":NaN}', b"{"*500,
                      b" "*(ev.MAX_RECEIPT + 1)]:
            f.write_bytes(value)
            with self.assertRaises((ev.Problem, ValueError)):
                ev.load(self.root, f.name)

    def test_large_or_unbounded_reads_blocked(self):
        for key in ("MAX_FILE", "MAX_TOTAL"):
            with patch.object(ev, key, 4):
                result = ev.check(self.root, ["t.json"])
                self.assertEqual(result["exit_code"], 2)
                self.assertNotIn("passed", json.dumps(result))

    def test_links_refused(self):
        linked = self.root / "alias"
        try:
            os.link(self.root / "a", linked)
        except OSError:
            self.skipTest("hard links unavailable")
        self.assertEqual(ev.check(self.root, ["t.json"])["exit_code"], 2)

    def test_reparse_flag_refused(self):
        fake = type("Junction", (), {"st_mode":0o40755, "st_file_attributes":0x400})
        with patch.object(Path, "lstat", return_value=fake):
            with self.assertRaisesRegex(ev.Problem, "linked_path"):
                ev.file_path(self.root, "linked/data.txt")

    def test_reader_final_check(self):
        reader = ev.Reader(self.root)
        reader.stamp("a")
        (self.root/"a").write_bytes(b"not the same length")
        with self.assertRaisesRegex(ev.Problem, "changed_during_check"):
            reader.finish()

    def test_binary_report_is_opaque(self):
        (self.root/"report").write_bytes(b"\x00\xffdoes-not-declare-a-result")
        ev.record(*self.args[:-1], "opaque.json")
        self.assertTrue(ev.check(self.root, ["opaque.json"])["reusable"])

    def test_sorted_inputs_and_distinct_contexts(self):
        ev.record(self.root, "build", "1.0", "b7", "linux-build", "passed",
                  ["b","a"], "build.log", "delivery", "b.json")
        result = ev.check(self.root, ["t.json", "b.json"], details=True)
        self.assertTrue(result["reusable"])
        self.assertEqual(result["observations"]["build"]["context"], "linux-build")

    def test_a_report_cannot_become_an_artifact(self):
        ev.record(self.root, "build", "1.0", "b7", "build", "passed",
                  ["b","a"], "build.log", "report", "b.json")
        result = ev.check(self.root, ["t.json", "b.json"])
        self.assertFalse(result["reusable"])
        self.assertEqual(result["issues"][0]["reason"], "role_conflict")

    def test_each_stage_needs_its_own_report(self):
        ev.record(self.root, "build", "1.0", "b7", "build", "passed",
                  ["b","a"], "report", "delivery", "b.json")
        self.assertEqual(ev.check(self.root, ["t.json", "b.json"])["exit_code"], 2)

    def test_ambiguous_arguments_rejected(self):
        with self.assertRaises(ev.Problem):
            ev.arguments(["check","t.json","--expect-release","1.0","--expect-release","2.0"])

    def test_path_does_not_escape_through_a_receipt(self):
        doc = copy.deepcopy(self.r)
        doc["inputs"][0]["path"] = "../a"
        (self.root/"bad.json").write_text(json.dumps(doc), encoding="utf-8")
        with self.assertRaisesRegex(ev.Problem, "invalid_path"):
            ev.check(self.root, ["bad.json"])
