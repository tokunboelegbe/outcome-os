# Independent lifecycle gate v1

For a release owner who needs to know which claims have evidence. The gate records **one** transition per successful invocation. It performs no deployment or provider operation. The offline tests use invented records and temporary keys.

## Who controls the decision

Run a pinned, independently reviewed copy on a separate Linux runner with Python 3.11+, SQLite and OpenSSH `/usr/bin/ssh-keygen` supporting SSH signatures. The candidate must have **no write access** to that installation, its configuration, clock, key enrollment, invocation, evidence collectors, release decisions or history. A PR test alone cannot enforce this boundary. The release system must consume only the protected runner's result for the requested attempt, capability, stage and artifact.

The owner controls a private directory (mode 0700, owned by the runner), an approved `register.json`, the authority's `root.pub` and one persistent history. Never source them from a candidate branch. Pin each private target identifier to exactly one production resource in the protected collector. Review target, actual user role, scope and the real people or service principals behind the keys before signing a plan. Distinct strings and keys alone cannot establish organizational independence.

Prepare a read-only, stable snapshot outside the trust directory. Keep private material out of Git. Each authorized signer inspects the original evidence and checks the specific requirement before signing. The independent verifier must observe the actual target as the specified user role and verify the deployed bytes. A local build, preview URL, mock response or schedule cannot satisfy that obligation. The protected collector must obtain evidence directly, resolve each source reference, compare it with the named criteria and sign only its own findings. The gate checks signatures, bytes and typed comparisons offline. It cannot detect dishonest signers, authenticate an external provider itself or resolve a claimed run ID.

## Run

Set the following variables independently on the runner. `GATE` names its trusted gate.py, `TRUST` the private directory, `BUNDLE` the stable snapshot and `ATTEMPT` a fresh random 128-bit ID in lowercase hex. Use the approved capability ID as `CAPABILITY`.

```sh
python3 -I -S "$GATE" check-register "$TRUST/register.json"
# Run once when first provisioning the runner, never once per attempt.
python3 -I -S "$GATE" init-history --trust "$TRUST"
python3 -I -S "$GATE" advance --trust "$TRUST" --bundle "$BUNDLE" \
  --capability "$CAPABILITY" --attempt "$ATTEMPT" --to planned
```

Repeat only the last command, changing `--to` to the next stage after its evidence is ready. Each successful invocation emits JSON with the stage and SHA-256 digests of the signed document, policy and artifact (null until implementation). The runner also returns a random 256-bit `next_challenge`. Pass this to the next authorized collector before it observes the target. Keep the exact bytes for every later invocation. Any failure blocks progression. After an interruption, reconcile the protected SQLite `history` table by attempt, zero-based step and digest before retrying. Retain failed evidence. Recover missing history from a trusted current backup and reconcile later writes. Never reset it. Earlier experimental histories without challenges cannot advance. Archive them and start new attempts under the reviewed verifier with fresh IDs and keys. A changed plan, expired window or revoked signer requires suspending the affected attempt and obtaining a new plan.

## Evidence format

All documents use UTF-8 JSON with exact, unique fields. Sign the original bytes with `ssh-keygen -Y sign -f KEY -n outcome-os.lifecycle.v1 FILE` on each signer's trusted system. Deliver `FILE.sig` alongside `FILE`. Public keys are single `ssh-ed25519 BASE64` values without comments. Use integer Unix seconds and lowercase hex SHA-256 digests.

* The register maps each capability ID to `target`, `user_role`, `observation`, a nonempty `criteria` map of ID to expectation and an `evidence` map of the five stages below to required proof descriptions. For a known build, supply both `artifact_sha256` and `revision_sha256`. The latter hashes the 40 lowercase ASCII characters of the independently resolved active commit without a newline. This pin is mandatory for `historical` (exact published archive) and `live_page` (exact reviewed four-file JSON manifest).
* For **planned**, the authority signs `policy.json` with `version` 1, `capability`, the complete register entry as `requirements`, `attempt`, `issued_at`, `expires_at` and `signers`. Map each stage below to its own `identity` and `key`. Use distinct actors and keys, separate from the authority. Choose the shortest appropriate validity window, at most seven days. All observations must fall inside it and follow admission of the preceding stage.
* From implementation onward, include the exact `artifact` file (up to 64 MiB). For each stage sign `STAGE.json` containing `stage`, `identity`, `challenge` from the last admission, `policy_sha256`, `previous_sha256`, `artifact_sha256` and `evidence_sha256`. The previous digest is initially the policy digest, then the preceding signed JSON digest. The evidence digest covers the exact `STAGE.evidence` file.
* Each `STAGE.evidence` contains `attempt`, `stage`, `artifact_sha256`, `target`, `user_role`, `observed_at`, a durable source `reference`, `source_sha256`, `source`, `result` and `checks`. Hash the protected collector's original JSON `STAGE.source` in `source_sha256`. The target and role identify the intended use throughout. For “all” below, map **every** criterion ID to `"pass"`. Otherwise use `{}`. JSON files are limited to 256 KiB.

| Stage | Required source | Required result | Checks |
| --- | --- | --- | --- |
| implemented | build | built | none |
| tested | test_run | passed | all |
| deployed | production_deployment | deployed | none |
| independently_verified | Exact registered observation | completed | all |
| accepted | owner_review | accepted | all |

## Collector records

Each `STAGE.source` repeats all evidence fields except `source_sha256` and adds `challenge`, `environment` and a `details` object. The previous admission's challenge must match the signed receipt and the original observation. The observation time must be strictly later than the previous admission in whole seconds. Use `build` for implementation, `test` for testing and `production` thereafter. The verification source must be one of the four registered production observation classes below. Match all IDs to authoritative records.

| Source | Exact details fields and expectations |
| --- | --- |
| build | `revision` is the full 40-character lowercase Git hash |
| test_run | Same `revision`, positive integer `passed`, zero `failed` and zero `exit_code` |
| production_deployment | `deployment_id`, `active_revision` matching the build, `state` active |
| production_completed_run | Same `active_revision`, `run_id`, `started_at` at or after deployment admission, later `finished_at` by observation time, `outcome` success and `result_sha256` |
| production_installation | Same `active_revision`, `installation_id`, zero `exit_code`, `installed_sha256` matching the artifact |
| production_provider_receipt | Same `active_revision`, `receipt_id`, `provider_target` matching target, `status` confirmed and `mode` live |
| production_user_session | Same `active_revision`, `session_id`, `observed_role` matching the required role and `status` completed |
| production_user_session for live_page | Same `active_revision`, `session_id`, exact `final_url`, `status_code` 200, `desktop`, `mobile`, `reload` and `isolation` each pass, and observed `assets` matching the manifest map of view.js, view.css, source.js and events.json to SHA-256 digests |
| owner_review | `verified_sha256` matching the independent receipt and `decision` approved |

Use the [executable example](../../tests/test_verification.py) to exercise all six stages, failed proofs and recovery with `python3 -m unittest discover -s tests -p test_verification.py -v`.
