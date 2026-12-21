"""Run only a tiny example created here. No project data or deployment."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZipFile

PROGRAM = b'''def greet():
    return "Hello, example!"

if __name__ == "__main__":
    print(greet())
'''
CLI = Path(__file__).resolve().parents[1] / "devevidence.py"


def run(root, *args):
    return subprocess.check_output([sys.executable, "-I", "-B", *args],
                                   cwd=root, timeout=20)


def observe(root, stage, report, *args):
    run(root, str(CLI), "record", stage, "--release", "v1", "--run-id", "hello-1",
        "--context", "local-python", "--report", report, "--outcome", "passed",
        "--out", stage + ".json", *args)


def example(root):
    (root / "hello.py").write_bytes(PROGRAM)
    expected = b"Hello, example!"
    if run(root, "hello.py").strip() != expected:
        raise RuntimeError("Source output did not match")
    (root / "test.txt").write_text("Expected greeting from source confirmed.\n", encoding="utf-8")
    observe(root, "test", "test.txt", "--input", "hello.py")

    package = root / "hello.pyz"
    with ZipFile(package, "x") as z:
        z.write(root / "hello.py", "__main__.py")
    with ZipFile(package) as z:
        if z.read("__main__.py") != PROGRAM:
            raise RuntimeError("Unexpected package contents")
    (root / "build.txt").write_text("ZIP entry matches the tested file.\n", encoding="utf-8")
    observe(root, "build", "build.txt", "--input", "hello.py", "--artifact", "hello.pyz")

    if run(root, "hello.pyz").strip() != expected:
        raise RuntimeError("Packaged output did not match")
    (root / "run.txt").write_text("Packaged greeting confirmed.\n", encoding="utf-8")
    observe(root, "run", "run.txt", "--artifact", "hello.pyz")
    shutil.copyfile(package, root / "handoff.pyz")
    command = [str(CLI), "check", "test.json", "build.json", "run.json",
               "--expect-release", "v1", "--require", "test", "--require", "build",
               "--require", "run", "--against", "handoff.pyz", "--json"]
    good = json.loads(run(root, *command))
    if not good["reusable"] or good["stages"]["deploy"] != "not_recorded":
        raise RuntimeError("Unexpected scope")
    print("1. Tested source, built a Python zip app and ran it locally. No deployment.")
    print(json.dumps(good["stages"], sort_keys=True))

    # Keep every original untouched; only change the copy intended for delivery.
    (root / "handoff.pyz").write_bytes(b"different package; not executed")
    bad = subprocess.run([sys.executable, "-I", "-B", *command, "--expected-set", good["set_id"]],
                         cwd=root, capture_output=True, timeout=20)
    if bad.returncode != 2 or json.loads(bad.stdout)["issues"] != [
        {"role":"target", "reason":"different_target"}]:
        raise RuntimeError("Wrong handoff was not caught")
    print("2. Replaced only the handoff copy: WITHHELD (different_target).")
    print("The tested build did not change. The copy going out did.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="evidence-sample-") as temp:
        example(Path(temp))
