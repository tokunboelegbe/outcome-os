# Historical Data Preparation RC1 · Offline checker

**Local review proposal, 16 December 2026.** This companion runs only the synthetic example in the [public RC1 archive](https://github.com/tokunboelegbe/outcome-os/releases/tag/historical-data-preparation-v0.1.0-rc.1). It requires no account, model or extra Python packages. It does not install a service.

## Run one fresh trial

1. Use a private, empty local folder on Linux with no concurrent writers. Use an unprivileged account, a trusted CPython 3.11–3.15 standard library with ctypes and libc renameat2. Review the checker source and compare its SHA-256 to a separate trusted project record before executing it. Keep the checker named `rc1-check.zip`. Leave it zipped.
2. Download the [pinned public commit ZIP](https://github.com/tokunboelegbe/outcome-os/archive/b429eb420a23fa15e0b8fd806b7a360ae2c1df6d.zip) separately as `component.zip` in that same folder. Its SHA-256 is `87098f4d6cb8fef6980667a652faf23d81cb45173d82c7ac858c2ddf6de91fcc`. The tag archives differ. Disconnect the network. The checker supplies no sandbox.
3. Run the following command. Do not create `trial` first.

```sh
python3 -I -S -B rc1-check.zip
```

Require exit code zero and **Fresh RC1 synthetic trial passed**. The checker verifies all 17 files, all 12 named tests and two real preparations. It compares the five output files byte for byte. It also checks the three source hashes, identity and timestamps at checkpoints, reconstructs the manifest and traces the two null statuses to the original rows. This avoids a problem with the published release block. Shell conditionals can ignore an earlier error and report success after a test fails. The old block also prepares the example only once.

## Check the evidence yourself

In `trial/evidence/skill/examples/synthetic`, row 2 of both identical CSV files says pending for SYNTHETIC-A. The first JSONL line says complete. Row 3 of both CSV files leaves the status of SYNTHETIC-B blank. Check `first/records.jsonl` and `first/issues.jsonl` under `trial/evidence`. Expect one duplicate file group, a conflict and a missing field. Both unresolved values must be null. Compare the `first` and `replay` folders from this extraction. Other extractions can have different manifest timestamps.

To check the saved result in place without repeating the tests or preparations, run this separate command in the original folder.

```sh
python3 -I -S -B rc1-check.zip --inspect
```

This reads eleven journal entries and the original files. A temporary private directory holds the four pinned helper scripts during either command. Copies, restored timestamps, a clock change or a modified trial can invalidate readback. These local checks cannot authenticate a host, prove continuous immutability, or replace an independent observer. The same account can edit local evidence.

## Recover from a failure

Stop on any error. Keep the original folder private, including incomplete attempts. Check the ZIP digests, Linux requirements, free space and the private journal. For a fresh attempt use another empty directory. Never fill gaps by reusing an old result. RC1 may mistake a repeated CSV header for data. Keep all business files out of this trial.

The original receiving operator owns the report on [issue 3](https://github.com/tokunboelegbe/outcome-os/issues/3). Share only the sanitized synthetic outcome. Never upload local logs, folders or paths. [Contract feedback](https://github.com/tokunboelegbe/outcome-os/issues/2) is separate. This diagnostic cannot authorize integration or establish deployment or acceptance.
