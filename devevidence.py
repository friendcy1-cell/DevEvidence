"""DevEvidence: compare local files against explicit, stage-specific receipts.

Python 3.11+; standard library only. Never runs the software or parses a log
for success. The operator is responsible for recording truthful observations.
"""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import stat
import sys
import tempfile

VERSION = "0.1.0-rc2"
FORMAT = "devevidence.receipt/v1"
STAGES = ("test", "build", "deploy", "run")
OUTCOMES = ("passed", "failed", "inconclusive")
MAX_RECEIPT = 64 * 1024
MAX_FILE = 512 * 1024 * 1024
MAX_TOTAL = 2 * 1024 * 1024 * 1024
MAX_INPUTS = 64


class Problem(Exception):
    """Only constant codes are safe for machine output."""

    def __init__(self, code, *, role=None):
        super().__init__(code)
        self.role = role


@contextmanager
def reading(role):
    """Identify the failed step, never the path or system error."""
    try:
        yield
    except OSError:
        raise Problem("unavailable_file", role=role) from None


def must(ok, code="invalid_receipt"):
    if not ok:
        raise Problem(code)


def validate_path(name):
    must(isinstance(name, str) and 0 < len(name) <= 512, "invalid_path")
    for part in name.split("/"):
        must(part and not part.endswith((" ", ".")) and len(part) <= 240, "invalid_path")
        must(not re.search(r'[\\:*?"<>|\x00-\x1f\x7f-\x9f\ud800-\udfff]', part), "invalid_path")
        stem = part.split(".")[0].rstrip().upper()
        must(not re.fullmatch(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9¹²³]", stem),
             "invalid_path")


def file_path(root, name, *, new=False):
    validate_path(name)
    path = root
    parts = name.split("/")
    for i, part in enumerate(parts):
        path = path / part
        if new and i == len(parts)-1:
            break  # only opened with exclusive creation
        info = path.lstat()
        must(not stat.S_ISLNK(info.st_mode)
             and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
             "linked_path")
        if i < len(parts)-1:
            must(stat.S_ISDIR(info.st_mode), "not_directory")
        else:
            must(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "not_single_file")
    return path


def identity(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


class Reader:
    """Read only named files in a trusted, quiescent local directory."""
    def __init__(self, root):
        self.root = root
        self.remaining = MAX_TOTAL
        self.seen = {}

    def stamp(self, name, *, allow_empty=False):
        path = file_path(self.root, name)
        before = path.lstat()
        must(allow_empty or before.st_size > 0, "empty_file")
        must(before.st_size <= MAX_FILE, "file_too_large")
        if name in self.seen:
            previous, digest = self.seen[name]
            must(identity(before) == previous, "changed_during_check")
        else:
            self.remaining -= before.st_size
            must(self.remaining >= 0, "total_too_large")
            h = hashlib.sha256()
            with path.open("rb") as f:
                size = 0
                while block := f.read(1024 * 1024):
                    size += len(block)
                    must(size <= before.st_size, "changed_during_check")
                    h.update(block)
            must(size == before.st_size and identity(path.lstat()) == identity(before),
                 "changed_during_check")
            digest = h.hexdigest()
            self.seen[name] = identity(before), digest
        return {"path": name, "sha256": digest}

    def finish(self):
        for name, (expected, _) in self.seen.items():
            must(identity(file_path(self.root, name).lstat()) == expected, "changed_during_check")


def unique_object(pairs):
    obj = dict(pairs)
    must(len(obj) == len(pairs), "duplicate_key")
    return obj


def references(receipt):
    for i, ref in enumerate(receipt["inputs"]):
        yield "input", i, ref
    if receipt["artifact"] is not None:
        yield "artifact", 0, receipt["artifact"]
    yield "report", 0, receipt["report"]


def validate(receipt):
    must(isinstance(receipt, dict) and set(receipt) == {
        "format", "stage", "release", "run_id", "context", "recorded_at",
        "outcome", "inputs", "report", "artifact"})
    must(receipt["format"] == FORMAT)
    for field in ("release", "run_id", "context"):
        value = receipt[field]
        must(isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,79}", value),
             "invalid_label")
    stamp = receipt["recorded_at"]
    must(isinstance(stamp, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", stamp))
    datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ")
    stage = receipt["stage"]
    must(stage in STAGES and receipt["outcome"] in OUTCOMES)
    inputs = receipt["inputs"]
    must(isinstance(inputs, list) and len(inputs) <= MAX_INPUTS)
    must(bool(inputs) == (stage in ("test", "build")), "input_scope")
    artifact = receipt["artifact"]
    if stage == "test":
        must(artifact is None, "test_is_source_only")
    if stage in ("deploy", "run") or (stage == "build" and receipt["outcome"] == "passed"):
        must(artifact is not None, "artifact_required")
    names = set()
    for _, _, ref in references(receipt):
        must(isinstance(ref, dict) and set(ref) == {"path", "sha256"})
        validate_path(ref["path"])
        key = ref["path"].casefold()
        must(key not in names, "repeated_path")
        names.add(key)
        h = ref["sha256"]
        must(isinstance(h, str) and re.fullmatch(r"[0-9a-f]{64}", h))


def load(root, name):
    with file_path(root, name).open("rb") as f:
        data = f.read(MAX_RECEIPT + 1)
    must(len(data) <= MAX_RECEIPT, "receipt_too_large")
    receipt = json.loads(data.decode("utf-8"), object_pairs_hook=unique_object)
    validate(receipt)
    return receipt


def record(root, stage, release, run_id, context, outcome, inputs, report, artifact, out):
    must(len(inputs) <= MAX_INPUTS, "too_many_inputs")
    must(out.endswith(".json"), "output_must_end_in_json")
    output = file_path(root, out, new=True)
    reader = Reader(root)
    with reading("input"):
        sources = [reader.stamp(name, allow_empty=True) for name in sorted(inputs)]
    with reading("artifact"):
        package = reader.stamp(artifact) if artifact is not None else None
    with reading("report"):
        evidence = reader.stamp(report)
    receipt = {
        "format": FORMAT, "stage": stage, "release": release, "run_id": run_id,
        "context": context, "outcome": outcome,
        "recorded_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "inputs": sources, "artifact": package, "report": evidence,
    }
    validate(receipt)
    data = (json.dumps(receipt, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    must(len(data) <= MAX_RECEIPT, "receipt_too_large")
    reader.finish()
    with output.open("xb") as f:
        f.write(data)
    return {"decision": "recorded", "stage": stage, "exit_code": 0, "reusable": False}


def consistency(receipts):
    """A build is the only bridge between a source observation and an artifact."""
    for key, reason in (("release", "different_releases"), ("run_id", "different_runs")):
        if len({r[key] for r in receipts.values()}) != 1:
            yield reason
    roles = {}
    for receipt in receipts.values():
        for role, _, ref in references(receipt):
            previous = roles.get(ref["path"].casefold())
            if previous and (previous != role or role == "report"):
                yield "role_conflict"
                return
            roles[ref["path"].casefold()] = role
    sources = {tuple(sorted((ref["path"], ref["sha256"]) for ref in r["inputs"]))
               for r in receipts.values() if r["inputs"]}
    binaries = {r["artifact"]["sha256"] for r in receipts.values() if r["artifact"]}
    if len(sources) > 1:
        yield "different_inputs"
    if len(binaries) > 1:
        yield "different_artifacts"
    if sources and ({"deploy", "run"} & receipts.keys()):
        if receipts.get("build", {}).get("outcome") != "passed":
            yield "no_build_link"


def issue_for(reader, ref, *, allow_empty=False):
    try:
        if reader.stamp(ref["path"], allow_empty=allow_empty) != ref:
            return "changed"
    except FileNotFoundError:
        return "missing"
    except OSError:
        return "unreadable"
    except Problem as exc:
        return str(exc)
    return None


def check(root, names, require=(), expected_set=None, details=False,
          against=None, expect_release=None, expect_run_id=None):
    must(1 <= len(names) <= len(STAGES), "receipt_count")
    receipts = {}
    baseline = {}
    for name in names:
        with reading("receipt"):
            baseline[name] = identity(file_path(root, name).lstat())
            r = load(root, name)
        must(r["stage"] not in receipts, "duplicate_stage")
        receipts[r["stage"]] = r
    raw = json.dumps(receipts, sort_keys=True, separators=(",", ":")).encode("ascii")
    set_id = hashlib.sha256(raw).hexdigest()
    result = {
        "decision": "withheld", "exit_code": 2, "reusable": False, "set_id": set_id,
        "stages": {s: "withheld" if s in receipts else "not_recorded" for s in STAGES},
        "required": sorted(set(require)), "issues": [], "target_matched": None,
    }
    issues = result["issues"]
    if expected_set is not None:
        must(re.fullmatch("[0-9a-f]{64}", expected_set), "invalid_set_id")
        if set_id != expected_set:
            issues.append({"reason": "unexpected_set"})
            return result
    if details:
        result["observations"] = {
            s: {k: r[k] for k in ("run_id", "release", "recorded_at", "context")}
            for s, r in receipts.items()}
    issues.extend({"reason": reason} for reason in consistency(receipts))
    for key, expected in (("release", expect_release), ("run_id", expect_run_id)):
        if expected is not None and any(r[key] != expected for r in receipts.values()):
            issues.append({"reason": "unexpected_" + key})
    reader = Reader(root)
    if against is not None:
        hashes = {r["artifact"]["sha256"] for r in receipts.values() if r["artifact"]}
        if not hashes:
            issues.append({"reason": "no_recorded_artifact"})
        elif len(hashes) == 1:
            reason = issue_for(reader, {"path": against, "sha256": next(iter(hashes))})
            if reason:
                issues.append({"role": "target", "reason":
                               "different_target" if reason == "changed" else reason})
            result["target_matched"] = reason is None
    for stage in STAGES:
        if stage not in receipts:
            continue
        for role, index, ref in references(receipts[stage]):
            reason = issue_for(reader, ref, allow_empty=role == "input")
            if reason is None:
                continue
            issue = {"stage": stage, "role": role, "index": index, "reason": reason}
            if details:
                issue["path"] = ref["path"]
            issues.append(issue)
    if issues:
        return result  # no old outcome survives an incomplete or incoherent evidence set
    reader.finish()
    for name, before in baseline.items():
        must(identity(file_path(root, name).lstat()) == before, "receipt_changed_during_check")
    for stage, receipt in receipts.items():
        result["stages"][stage] = receipt["outcome"]
        if receipt["outcome"] != "passed":
            issues.append({"stage": stage, "reason": "not_passed"})
    for stage in sorted(set(require) - receipts.keys()):
        issues.append({"stage": stage, "reason": "required_stage_missing"})
    if issues:
        result.update(decision="not_met", exit_code=1)
    else:
        result.update(decision="supported", exit_code=0, reusable=True)
    return result


def demo():
    """The demo creates disposable fake bytes. It never executes a sample."""
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for name in ("input.txt", "app.bin", "unit.txt", "pack.txt", "launch.txt"):
            (root/name).write_bytes(("example " + name).encode("ascii"))
        record(root, "test", "v1", "batch", "unit", "passed", ["input.txt"],
               "unit.txt", None, "test.json")
        record(root, "build", "v1", "batch", "pack", "passed", ["input.txt"],
               "pack.txt", "app.bin", "build.json")
        names = ["test.json", "build.json"]

        def scenario(title, expected, reason=None, **options):
            report = check(root, names, **options)
            must(report["exit_code"] == expected, "demo_failed")
            if reason:
                must(reason in [i["reason"] for i in report["issues"]], "demo_failed")
            rows.append({"case": title, **report})

        scenario("Same files, test + build only", 0)
        scenario("Run requested but never observed", 1, "required_stage_missing", require=["run"])
        (root/"input.txt").write_bytes(b"edited")
        scenario("Source edited", 2, "changed")
        (root/"input.txt").write_bytes(b"example input.txt")
        (root/"unit.txt").unlink()
        scenario("Test report gone", 2, "missing")
        (root/"unit.txt").write_bytes(b"example unit.txt")
        (root/"app.bin").write_bytes(b"new build")
        scenario("Package replaced", 2, "changed")
        record(root, "run", "v2", "batch", "launch", "passed", [],
               "launch.txt", "app.bin", "run.json")
        names = ["test.json", "run.json"]
        scenario("v1 test vs intentional v2 run", 2, "different_releases")
    return {"decision": "demo_complete", "exit_code": 0, "reusable": False, "cases": rows}


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Problem("invalid_arguments")


def arguments(argv):
    # argparse otherwise lets a second outcome, label or target replace the first.
    seen = set()
    for arg in argv:
        opt = arg.partition("=")[0]
        if opt.startswith("--") and opt not in ("--input", "--require"):
            must(opt not in seen, "duplicate_option")
            seen.add(opt)
    cli = Parser(description="Check whether existing evidence still applies.", allow_abbrev=False)
    cli.add_argument("--version", action="version", version=VERSION)
    sub = cli.add_subparsers(dest="command", required=True)
    for cmd, desc in [("demo", "try synthetic examples"), ("record", "create a new observation"),
                      ("check", "verify one to four existing receipts")]:
        p = sub.add_parser(cmd, help=desc, allow_abbrev=False)
        p.add_argument("--json", action="store_true", help="structured result on stdout")
        if cmd == "demo":
            continue
        p.add_argument("--root", default=".", help="trusted directory for all relative paths")
        if cmd == "record":
            p.add_argument("stage", choices=STAGES)
            for label in ["release", "run-id", "context", "report", "out"]:
                p.add_argument("--" + label, required=True)
            p.add_argument("--outcome", choices=OUTCOMES, required=True)
            p.add_argument("--input", dest="inputs", action="append", default=[],
                           help="test/build only; repeat for each source or configuration file")
            p.add_argument("--artifact", help="built, deployed or executed file")
        else:
            p.add_argument("names", nargs="+", help="one JSON receipt per stage")
            p.add_argument("--require", action="append", choices=STAGES, default=[])
            p.add_argument("--against", help="also require this handoff file to match the recorded artifact")
            p.add_argument("--expect-release", help="require this exact release label")
            p.add_argument("--expect-run-id", help="require this exact evidence batch label")
            p.add_argument("--expected-set", help="expected receipt set ID from a trusted source")
            p.add_argument("--details", action="store_true", help="include local metadata and issue paths")
    if argv[:1] == ["--json"]:
        argv = argv[1:] + ["--json"]
    return cli.parse_args(argv)


def render(result):
    if "cases" in result:
        print("Synthetic observations only. No package was run or deployed.")
        for row in result["cases"]:
            print("\n" + row["case"])
            render(row)
        print("\nDifferent versions can be intentional. Check them separately.")
        return
    print(result["decision"].upper(), end="  ")
    if "stages" in result:
        print("  ".join(f"{k}={v}" for k, v in result["stages"].items()))
    else:
        print(result.get("stage", result.get("error", "")))
    for issue in result.get("issues", []):
        print("  -", " ".join(f"{k}={json.dumps(v)}" for k, v in issue.items()))
    if "observations" in result:
        print(json.dumps(result["observations"]))
    if result.get("reusable"):
        print("Only the recorded scope is supported. No checks were rerun.")
    if result.get("target_matched") is not None:
        print("Handoff bytes:", "match" if result["target_matched"] else "not confirmed")
    if result["decision"] == "withheld":
        print("Do not reuse these results together. Verify the files or separate the evidence.")
        if result["target_matched"] is False:
            print("Check --against: use the actual outgoing file, not its container or a previous build.")
        if any(i.get("reason") in ("missing", "changed") for i in result["issues"]):
            print("Use --details locally to find the affected file. Restore the original or rerun that step.")
    if result["decision"] == "not_met":
        print("The requested evidence is missing, failed or inconclusive.")
        if any(i["reason"] == "required_stage_missing" for i in result["issues"]):
            print("A missing stage is not proof of failure. Supply its receipt or verify the stage first.")
    if result["decision"] == "invalid":
        hints = {
            "output_exists": "Use a new --out name for a new observation. To check again, use check.",
            "invalid_path": "Use relative paths with forward slashes, without ./ or parent segments.",
            "invalid_arguments": "Use record --help or check --help for the exact options.",
            "unavailable_file": "Check the working folder, --root, output folder and file permissions.",
        }
        role = result.get("role")
        if role:
            item = "receipt" if role == "receipt" else "--" + role
            print("Cannot read the " + item + " file. Check its name and location relative to --root.")
        else:
            print(hints.get(result["error"], "Check the inputs or use --help. No conclusion is available."))
    if result["decision"] == "recorded":
        print("Observation saved, not verified. Use check before relying on it.")


def main(argv):
    try:
        options = vars(arguments(argv))
        cmd = options.pop("command")
        options.pop("json")
        if cmd == "demo":
            result = demo()
        else:
            location = options.pop("root")
            must(location and not location.replace(chr(92), "/").startswith("//"), "invalid_root")
            root = Path(location).resolve(strict=True)
            must(root.is_dir(), "invalid_root")
            result = (check if cmd == "check" else record)(root, **options)
    except (Problem, OSError, ValueError, OverflowError, RecursionError) as exc:
        reason = "bad_data"
        if isinstance(exc, Problem):
            reason = str(exc)
        elif isinstance(exc, FileExistsError):
            reason = "output_exists"
        elif isinstance(exc, OSError):
            reason = "unavailable_file"
        result = {"decision": "invalid", "error": reason, "exit_code": 3, "reusable": False}
        if isinstance(exc, Problem) and exc.role is not None:
            result["role"] = exc.role
    if "--json" in argv:
        print(json.dumps({"format": "devevidence.result/v1", "tool_version": VERSION, **result},
                         sort_keys=True))
    else:
        render(result)
    return result["exit_code"]


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
