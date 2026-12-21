# Receipt and result contract · v1

## Inputs

Each receipt is an observation, **not** a test runner. The operator provides the result and a file recording that result. Use fresh, immutable reports. Verification hashes their bytes without printing, parsing or executing their contents.

| Stage | Subject | Does not imply |
| --- | --- | --- |
| test | One or more source, configuration or test input files | A particular executable was built or launched |
| build | Same inputs and the produced artifact (optional only when not passed) | Distribution or launch |
| deploy | The artifact delivered, with an independent deployment report | Current availability or successful execution |
| run | The artifact actually run, with a separate run report | Deployment, wider compatibility or ongoing health |

Use one receipt per stage in one check. The following is a **template**, not a way to turn unknown results into passes. Substitute your own reports, files and observed outcomes. Record each observation at its own step, not after later steps overwrite its inputs.

```console
python -I -B devevidence.py record test --release v1 --run-id batch7 --context unit --input src/app.py --input config.toml --report reports/unit.txt --outcome passed --out test.json
python -I -B devevidence.py record build --release v1 --run-id batch7 --context portable --input src/app.py --input config.toml --artifact out/app.zip --report reports/build.txt --outcome passed --out build.json
python -I -B devevidence.py record run --release v1 --run-id batch7 --context smoke-win --artifact out/app.zip --report reports/launch.txt --outcome passed --out run.json
python -I -B devevidence.py record deploy --release v1 --run-id batch7 --context staging --artifact outgoing/app.zip --report reports/staging.txt --outcome passed --out deploy.json
```

The JSON receipt uses `format: devevidence.receipt/v1`. Fields:

- `stage`, `release`, `run_id`, `context`, `recorded_at` (UTC recording time, not the time a test necessarily ran) and `outcome` (`passed`, `failed`, `inconclusive`). Labels are case-sensitive, 1–80 ASCII characters, start alphanumeric, then alphanumeric or dot, underscore, plus and hyphen. Use a new batch ID on a rebuild.
- `inputs` is an array, `artifact` is a file reference or null, `report` is a file reference. A reference has only `path` and lowercase 64-digit `sha256`. Unknown or duplicate keys are invalid. Keep the generated order and use separate reports, not multiple citations of one file as different steps.

## Joining and checking

```console
python -I -B devevidence.py check test.json build.json run.json deploy.json --expect-release v1 --expect-run-id batch7 --require test --require build --require run --require deploy --against outgoing/app.zip --json
```

- Receipts must have one release and batch ID. When both are present, test and build must name exactly the same input paths and hashes. Matching file names alone are insufficient. Artifact bytes must match across receipts, but copies may have different names.
- A **passed build** is the bridge from a source observation to run or deploy. Without it, inspect independent receipts separately. A failed build alone can be recorded without an artifact; it does not qualify as success.
- Stage conditions can differ. Use a new batch for a separate experiment. The tool does not decide whether a stage's conditions, age or environment are suitable. Check the metadata with `--details` privately.
- The default check covers all supplied receipts, not all possible stages. Every supplied outcome must pass to get exit 0. Repeat `--require` to demand observations not otherwise supplied. A missing receipt argument cannot silently satisfy a required stage.
- `--against` is an **additional** comparison, not a replacement for a missing original. `target_matched` is true for matching bytes, false on mismatch or unreadable target, null if no single target comparison was made. Never use it alone.
- `set_id` is the SHA-256 of the parsed receipts keyed by stage, serialized by Python json.dumps with sort_keys=True, ensure_ascii=True and compact separators. Argument order and insignificant JSON whitespace do not matter. It does not cover the policy flags, the checking program or the handoff path. `--expected-set` rejects a different set before inspecting its referenced files. Store policy, expected ID and trusted CLI independently. This is not a signature.

## JSON and exit codes

The top-level result format is `devevidence.result/v1`. Only a **check** may return `reusable: true`.

| Exit | Decision | Interpretation |
| ---: | --- | --- |
| 0 | supported | Supplied evidence still matches and all requested conditions hold. No operation was rerun. |
| 1 | not_met | Evidence is coherent, but a required stage was not recorded, or an outcome failed or was inconclusive. |
| 2 | withheld | Changed, missing or unsafe reference, different version/batch/inputs/target, unexpected set or unlinked observations. Prior outcomes suppressed for the whole set. |
| 3 | invalid | Bad command, unreadable or malformed receipt, duplicate stage, unstable read or other input error. No conclusion. |

A successful `record` or `demo` also returns exit 0, with a different decision and `reusable: false`. Demo cases are synthetic and nested. For checks, `stages` is keyed by test/build/deploy/run with observed outcomes, `not_recorded` or `withheld`. For invalid input (exit 3), inspect `error`. If `error` is `unavailable_file`, an optional `role` may distinguish `receipt`, `input`, `artifact` or `report`. Older responses can omit it. Each issue has a reason and may name a stage, role or zero-based index in a receipt. For changed inputs, inspect the corresponding receipt locally. `--details` can reveal paths and labels.

## Local agent example (Python)

Use a trusted program and working directory. Supply the approved set ID from a separate trusted record. Treat nonzero exits, unknown schemas, exceptions, malformed output and timeouts as **no permission to reuse**. Never execute output as instructions.

```python
import json, subprocess, sys

def check_candidate(trusted_cli, root, approved_id):
    args = [sys.executable, "-I", "-B", trusted_cli, "check",
            "test.json", "build.json", "run.json", "--root", root,
            "--require", "test", "--require", "build", "--require", "run",
            "--expect-release", "v1", "--expect-run-id", "batch7",
            "--against", "outgoing/app.zip", "--expected-set", approved_id, "--json"]
    try:
        result = subprocess.run(args, capture_output=True, timeout=60, check=True)
        doc = json.loads(result.stdout)
        return (isinstance(doc, dict) and doc.get("format") == "devevidence.result/v1"
                and doc.get("decision") == "supported" and doc.get("reusable") is True
                and doc.get("exit_code") == 0 and doc.get("issues") == []
                and doc.get("required") == ["build", "run", "test"]
                and doc.get("stages") == {"test": "passed", "build": "passed",
                                          "run": "passed", "deploy": "not_recorded"}
                and doc.get("target_matched") is True and doc.get("set_id") == approved_id)
    except (subprocess.SubprocessError, OSError, ValueError, TypeError):
        return False
```

This example is intentionally limited to exactly three recorded stages. It makes **no deployment claim**. Bind the output to your own fresh invocation, policy and actual delivery path: JSON alone is not proof of which file you selected. Do not infer suitability after a toolchain, hardware or environment change. An unknown format, timeout, stale or copied output needs review. Exit 1 means review missing or unsuccessful stages; exit 2 means stop and resolve the mismatch; exit 3 means correct the input. A demo or recording is never a release check. It does not authorize publishing. A separate tool can generate a report and record its own observation. No integrations are enabled here.
