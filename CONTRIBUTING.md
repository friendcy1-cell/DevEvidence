# Reporting a problem or proposing a change

Maintainer: Yong Choi (LumiStage). Use GitHub Issues for ordinary questions and reproducible bugs. English and Korean are welcome. See the [license and scope](LICENSE-STATUS.md).

- For a non-sensitive problem, check for duplicates first. Use the [bug template](.github/ISSUE_TEMPLATE/bug_report.md) or [idea template](.github/ISSUE_TEMPLATE/feature_request.md). Report the decision you expected, not just "it failed".
- Use invented data. A minimal reproducer is better than a full log. If the CLI exposed private information, stop and see [security guidance](SECURITY.md). Never paste the exposed material into an issue.
- For a proposed patch, keep one problem per change. Use the [review checklist](.github/PULL_REQUEST_TEMPLATE.md). Start with a failing case, preserve old receipt compatibility or document the break explicitly, and report what you did not verify. Do not include generated receipts, credentials, real archives or customer data.

## Local checks

Work from a disposable folder with synthetic files only. No live account or third-party dependency is needed.

```console
python -I -B -m unittest discover -s tests -v
python -I -B devevidence.py demo --json
python -I -B example/try_it.py
python -I -B example/handoff.py
```

The suite covers CLI output, stale and missing evidence, cross-version joins, failed and inconclusive checks, file limits and real local packaging of the greeting example. Report skipped cases along with failures. A demo exit of zero means the demo behaved as designed, not that any real project passed.

For this candidate expect 46 tests. Report the actual count and any skips. Check both human output and the JSON decision, including a negative case. A green test or a build alone does not prove anything shipped.
