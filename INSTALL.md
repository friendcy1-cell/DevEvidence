# Setup and local verification

Use a trusted CPython 3.11 or later installation with its standard library. The CLI is a single file. There is no installer, pip dependency, account, daemon or paid service. Keep the whole folder for the examples and checks.

## Windows PowerShell

Open PowerShell in the extracted directory that contains `devevidence.py`. Run one line at a time:

```powershell
python --version
python -I -B devevidence.py --version
python -I -B devevidence.py demo
python -I -B example/try_it.py
python -I -B example/handoff.py
python -I -B -m unittest discover -s tests -v
```

The version check should print 0.1.0-rc2. If needed, replace `python` with `py -3.12`. Use `$LASTEXITCODE` immediately after a command to inspect the exit code.

## Other platforms

The same commands can be tried with `python3`. Windows x64 with CPython 3.11 and 3.12 is the local test target for this candidate. Other platforms and versions need independent checks. The suite contains 46 tests. A test can be skipped if the temporary filesystem does not allow hard links. Check the reported number of tests and skips.

## Which files are needed?

Use the whole extracted folder for the [quick start](README.md) and [handoff exercise](HANDOFF.md). If you only need the CLI, use the single script with a trusted interpreter. The optional examples create their own fictional inputs, never your project. No global install, PATH edits or package manager are required.

## Another project

Copy only `devevidence.py` for the CLI. Run it from your project's root or add `--root project-folder` after `check` or `record`. All evidence paths, including the receipt name, are relative to that one root. Use forward slashes even in PowerShell, no leading `./`, and quote spaces. For example:

```console
python -I -B devevidence.py check --root "Example Project" evidence/test.json --require test
```

Use a new output name in an existing folder for each recording. Do not put passwords, release tokens, absolute paths or user information in arguments. For a review, copy complete, unmodified inputs including reports to an isolated local folder. Text line endings count as bytes.

## What gets written?

`record` creates exactly the requested JSON receipt. `check` is read-only. The demo, tests and optional example use temporary fixtures. The README walkthrough creates a persistent sample receipt if you run the record command. No global configuration is installed. Removing a receipt also removes your ability to verify that observation, so keep any real evidence you need.
