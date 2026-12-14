# Reviewed observations after the publication baseline

The independent public check pinned the 110-event website snapshot at f944335. The four published files remain identical. The browser supplements saved data with fresh public GitHub reads. Operator reports in a later checkpoint are pending the next authorized snapshot release.

This directory preserves checkpoints separately from the active website. Agent-reported timestamps are the time of reporting. They do not backdate a test or independently attest a deployment. Consult the linked audit for observation windows. Read the source labels before counting any outcomes.

```sh
python3 -m core.activity --output evaluations/activity/20261214T0631Z.json --check --github
```

Use the latest reviewed checkpoint as input to a fresh candidate. Compare every existing receipt and label, corroborate with GitHub again, apply the disclosure review, then test replay. Obtain approval for the new manifest and revision before publication. Never silently substitute a new checkpoint for an externally pinned public file.

## 14 December 2026, 07:20 UTC

The [176-event candidate](20261214T0720Z.json) preserves all 128 previous entries with the same content and relative order. There are 95 GitHub observations, 58 agent reports and 23 reconstructions. Reports about the two scheduled workspace diagnostics belong to a different worker from the hourly development task. A GitHub workflow receipt confirms its own event only. See the [execution discrepancy](https://github.com/tokunboelegbe/outcome-os/issues/12).

The earlier draft included 46 of the 66 commits reachable from the five heads below. The server collector followed only the first two reviewed PRs. Extending its explicit same-repository allowlist to verification and execution receipts recovered the other 20 commits. A regression test rejects foreign heads and checks shared-history deduplication. Local browser tests exercised replay and evidence controls at 1440 and 390 pixels. All four viewer files and the saved production snapshot remain unchanged in this PR update. The browser's direct refresh still has its earlier limits.

To repeat the coverage check, use a full Git checkout containing the heads at capture. Recheck the GitHub records separately, then compare the commit sets. A later PR push or deployment will require a new observation.

```sh
python3 -m core.activity --output evaluations/activity/20261214T0720Z.json --check --github
python3 - <<'PY'
import json
from pathlib import Path
import subprocess

heads = [
    "ff76fc326bd744024e933f158ac44552714472dd",
    "10ab216b6c2b6597949817afb64c7839e5e46b56",
    "97a740fa66ad8be236a859d17cc27777485a980a",
    "19412d9d5e2a1d6fe50452219dc12f5391a40fd7",
    "c45db94a6e4026e71f0f816d36d33294b208a6d0",
]
commits = set(subprocess.check_output(["git", "rev-list", *heads], text=True).splitlines())
folder = Path("evaluations/activity")
before = json.loads((folder / "20261214T0631Z.json").read_text())
current = json.loads((folder / "20261214T0720Z.json").read_text())
recorded = {row["id"].removeprefix("gh-commit-") for row in current
            if row["source"] == "verified" and row["id"].startswith("gh-commit-")}
if commits != recorded or [row for row in current if row in before] != before:
    raise SystemExit("Commit coverage or history preservation failed")
print(len(recorded), "reachable commits and", len(before), "previous events matched")
PY
```
