# DevEvidence

**Is this the file we tested, or just a file with the right name?**

Check whether a recorded result still fits the source, reports and outgoing file in front of you. A build is not a launch. A launch is not a deployment.

**0.1.0-rc2 · Release candidate** · CPython 3.11+ · Standard library only · No account or API
[Setup](INSTALL.md) · [Agent handoff](HANDOFF.md) · [CLI & JSON](CONTRACT.md) · [Trust boundaries](SECURITY.md) · [MIT](LICENSE) · [Scope](LICENSE-STATUS.md)

Use it **after** collecting evidence, **before** repeating a claim. It compares file bytes to explicit records. It does not run your project, certify a publisher, or decide whether a report is truthful.

## Five-minute quick start

Extract the ZIP to a new, writable folder. Open a terminal **inside the folder containing `devevidence.py`**. Use `python3` or `py -3.12` instead of `python` if needed. Use forward slashes in file arguments, even on Windows.

**Goal:** run the first five commands one at a time. The first two prepare the exercise. The last three compare the right file, a mistaken selection and an unobserved deployment. No network or real reports are needed.

### 1. See the mistake in one command

```console
python -I -B example/try_it.py
```

The example creates, tests, packages and runs its own tiny Python program in a temporary folder. Then it changes only the copy intended for delivery. **Seeing `WITHHELD (different_target)` at the end is the intended result.** The example exits 0 because it caught the mistake. It never deploys anything.

### 2. Make your first record

A receipt is a small JSON note linking one observed outcome to the exact files involved. In this fictional exercise, a build turned the greeting in `example/message.txt` into an uppercase `example/poster.txt`. The build report is `example/build.txt`. Run this **once** in a fresh copy:

```console
python -I -B devevidence.py record build --release v1 --run-id first --context uppercase --input example/message.txt --artifact example/poster.txt --report example/build.txt --outcome passed --out demo.json
```

Expect **RECORDED**. This writes only `demo.json`. It records the supplied claim, not a new test. If the file already exists from this exercise, skip this step and check it below. For a new observation use a new name.

### 3. Decide what you can hand off

Run these lines **one at a time**. The last two intentionally return nonzero. No files are modified.

```console
python -I -B devevidence.py check demo.json --require build --against example/poster.txt
python -I -B devevidence.py check demo.json --require build --against example/message.txt
python -I -B devevidence.py check demo.json --require deploy
```

| Command | Expect | Meaning |
| --- | --- | --- |
| First | **SUPPORTED · 0** | The recorded build and proposed file match. No tests, launch or deployment were recorded here. |
| Second | **WITHHELD · 2** | You picked the original message instead of the built poster. Check the outgoing file. Do not relabel the receipt. |
| Third | **NOT_MET · 1** | No deployment was observed. Missing evidence does not mean deployment failed. |

Add `--json` to any **check** for machine-readable output. For a tour of six synthetic cases, including a changed input, missing report and mixed versions, run `python -I -B devevidence.py demo`. For a separate source-only exercise:

```console
python -I -B devevidence.py record test --release v1 --run-id demo1 --context text-check --input example/message.txt --report example/observation.txt --outcome passed --out sample.test.json
python -I -B devevidence.py check sample.test.json --require test --json
```

## If you get stuck

| Message | Next step |
| --- | --- |
| Python cannot open the script | Go into the extracted folder, not its parent. Check your Python version in [Setup](INSTALL.md). |
| `invalid · 3` or `unavailable_file` | Check the named role, file access and working folder. Put the receipt and all referenced files under the same root. |
| `invalid_path` | Use `example/message.txt`, not a Windows drive, a backslash, a leading `./` or a parent path. |
| `output_exists` | Check the existing receipt. Record new work under a fresh name; don't overwrite the old result. |
| `missing` or `changed` | Try `check ... --details` privately to identify the affected reference. Restore genuine evidence or rerun that stage. |
| `different_target` | Check the file actually being sent. A ZIP and a file inside it are different targets. |
| `different_releases`, `different_runs` or `no_build_link` | Verify each set separately. You need a passed build linking the tested inputs and the specific artifact to combine those stages. |

## Hand off a result to a teammate or agent

Run `python -I -B example/handoff.py` to compare an HTML page, a ZIP containing it, a missing deployment and a later source edit. It uses only a fictional notice in temporary folders. [See the four decisions and what to do next](HANDOFF.md).

## Use it on your own files

Use a trusted copy of the CLI. The next command is a **template**. The project and its receipts are not included. See the [complete recording example](CONTRACT.md).

1. Start in a stable local folder, at your project root. After each actual observation, record one receipt with the release, a shared batch ID, the stage's conditions, the outcome and the original report. List the same set of relevant inputs for test and build. Capture the bytes before they change. Keep these private receipts and files together.
2. For a **build** receipt, include the artifact. For **run** and **deploy**, identify the actual package and a separate report for that stage. Only record a deployment if you have deployment evidence. A launch is not proof of availability to users.
3. When checking a handoff, require the stages you need. Pass the **actual outgoing file** with `--against`. Without it, the originals can still pass even when a different copy is about to ship.

```console
python -I -B devevidence.py check test.json build.json run.json --expect-release v1 --expect-run-id batch7 --require test --require build --require run --against outgoing/app.zip --json
```

For automation, keep the accepted `set_id` from a reviewed check **outside** the writable project and require it later with `--expected-set`. Do not learn a new expected value automatically from a failing or untrusted job.

**What this cannot prove:** the tool does not run your tests, interpret free-form reports, discover omitted inputs, infer version labels from a binary, sign a release or check a live service. It checks consistency of recorded claims against bytes. If the claim was false when recorded, or you trust an edited receipt, a matching hash will not fix that.

[Full examples, exit codes and an agent integration](CONTRACT.md) · [Changes](CHANGELOG.md) · [Report a problem or contribute](CONTRIBUTING.md)
