"""A fictional page handoff in two folders. No real records, browser or deployment."""
from html import escape
from html.parser import HTMLParser
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZipFile

CLI = Path(__file__).resolve().parents[1] / "devevidence.py"
VERSION = "sample-1"
BATCH = "paper-07"


class TextPreview(HTMLParser):
    """The only runtime under test is this small offline text reader."""
    def __init__(self):
        super().__init__()
        self.text = []

    def handle_data(self, data):
        self.text.append(data)


def invoke(folder, expected, *args):
    proc = subprocess.run([sys.executable, "-I", "-B", str(CLI), *args, "--json"],
                          cwd=folder, capture_output=True, timeout=20)
    result = json.loads(proc.stdout)
    if (proc.returncode != expected or result.get("exit_code") != expected
            or result.get("format") != "devevidence.result/v1"):
        raise RuntimeError("Unexpected result; do not rely on this observation.")
    return result


def record(folder, stage, context, note):
    report = stage + ".txt"
    (folder / report).write_text(note, encoding="utf-8")
    refs = [] if stage == "run" else ["--input", "notice.txt"]
    if stage != "test":
        refs.extend(["--artifact", "notice.html"])
    invoke(folder, 0, "record", stage, "--release", VERSION, "--run-id", BATCH,
           "--context", context, "--report", report, "--outcome", "passed",
           "--out", stage + ".json", *refs)


def make_page(author):
    source = author / "notice.txt"
    source.write_text("Paper & Ink", encoding="utf-8")
    title = source.read_text(encoding="utf-8")
    if escape(title) != "Paper &amp; Ink":
        raise RuntimeError("Escaping test failed.")
    record(author, "test", "escape-check", "Escaping the sample title matched the fixture.")

    page = author / "notice.html"
    page.write_text("<h1>" + escape(title) + "</h1>", encoding="utf-8")
    if page.read_bytes() != b"<h1>Paper &amp; Ink</h1>":
        raise RuntimeError("Page content did not match.")
    record(author, "build", "static-page", "Verified the exact HTML output.")
    with ZipFile(author / "source.zip", "x") as z:
        for path in (source, page):
            z.write(path, path.name)
    with ZipFile(author / "source.zip") as z:
        contents = z.read("notice.html")
    if contents != page.read_bytes():
        raise RuntimeError("The page inside the ZIP differs.")

    reader = TextPreview()
    reader.feed(contents.decode("utf-8"))
    reader.close()
    if reader.text != [title]:
        raise RuntimeError("Preview mismatch.")
    record(author, "run", "offline-text-reader",
           "The offline reader displayed the title from the packed HTML. No browser or hosting.")


def exercise(base):
    author, reviewer = base / "author", base / "reviewer"
    author.mkdir()
    make_page(author)
    policy = ["check", "test.json", "build.json", "run.json",
              "--expect-release", VERSION, "--expect-run-id", BATCH,
              "--require", "test", "--require", "build", "--require", "run"]
    first = invoke(author, 0, *policy, "--against", "notice.html")
    if first["stages"] != {"test": "passed", "build": "passed", "run": "passed",
                           "deploy": "not_recorded"} or first["target_matched"] is not True:
        raise RuntimeError("Unexpected initial scope.")
    # The example controls both sides. In real use the reviewer must already
    # have a trusted policy, tool and independently accepted receipt set ID.
    policy.extend(["--expected-set", first["set_id"]])
    shutil.copytree(author, reviewer)
    with ZipFile(reviewer / "source.zip") as z:
        (reviewer / "delivery.html").write_bytes(z.read("notice.html"))

    def review(label, code, target, reason=None, *extra):
        result = invoke(reviewer, code, *policy, "--against", target, *extra)
        if (result.get("reusable") is not (code == 0)
                or result.get("decision") != ("supported", "not_met", "withheld")[code]
                or (reason and reason not in [i["reason"] for i in result["issues"]])):
            raise RuntimeError("The expected decision was not reached.")
        print(label + ": " + result["decision"].upper() + " / " + str(code)
              + (" / " + reason if reason else ""))

    print("Synthetic exercise. Runtime: local text preview only. No browser or deployment.")
    review("Page taken from the ZIP", 0, "delivery.html")
    review("Also require deployment", 1, "delivery.html", "required_stage_missing", "--require", "deploy")
    review("Try to reuse page evidence for the ZIP", 2, "source.zip", "different_target")
    (reviewer / "notice.txt").write_text("Revised title", encoding="utf-8")
    review("Source changed after handoff", 2, "delivery.html", "changed")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="paper-example-") as folder:
        exercise(Path(folder))
