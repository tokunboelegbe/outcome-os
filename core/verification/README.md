# Independent lifecycle gate v1

For a release owner who needs to know which claims have evidence. The gate records **one** transition per successful invocation. It performs no deployment or provider operation. The offline tests use invented records and temporary keys.

## Who controls the decision

Run a pinned, independently reviewed copy on a separate Linux runner with Python 3.11+, SQLite and OpenSSH `/usr/bin/ssh-keygen` supporting SSH signatures. The candidate must have **no write access** to that installation, its configuration, clock, key enrollment, invocation, evidence collectors, release decisions or history. A PR test alone cannot enforce this boundary. The release system must consume only the protected runner's result for the requested attempt, capability, stage and artifact.

The owner controls a private directory (mode 0700, owned by the runner), an approved `register.json`, the authority's `root.pub` and one persistent history. Never source them from a candidate branch. Pin each private target identifier to exactly one production resource in the protected collector. Review target, actual user role, scope and the real people or service principals behind the keys before signing a plan. Distinct strings and keys alone cannot establish organizational independence.

Prepare a read-only, stable snapshot outside the trust directory. Keep private material out of Git. Each authorized signer inspects the original evidence and checks the specific requirement before signing. The independent verifier must observe the actual target as the specified user role and verify the deployed bytes. A local build, preview URL, mock response or schedule cannot satisfy that obligation. The gate checks signatures, bytes and structured decisions. It verifies a digest of the original observation but cannot detect dishonest signers or independently interpret arbitrary provider formats.

## Run

Set the following variables independently on the runner. `GATE` names its trusted gate.py, `TRUST` the private directory, `BUNDLE` the stable snapshot and `ATTEMPT` a fresh random 128-bit ID in lowercase hex. Use the approved capability ID as `CAPABILITY`.

```sh
python3 -I -S "$GATE" check-register "$TRUST/register.json"
# Run once when first provisioning the runner, never once per attempt.
python3 -I -S "$GATE" init-history --trust "$TRUST"
python3 -I -S "$GATE" advance --trust "$TRUST" --bundle "$BUNDLE" \
  --capability "$CAPABILITY" --attempt "$ATTEMPT" --to planned
```

Repeat only the last command, changing `--to` to the next stage after its evidence is ready. Each successful invocation emits JSON with the stage and SHA-256 digests of the signed document, policy and artifact (null until implementation). Keep the exact bytes for every later invocation. Any failure blocks progression. After an interruption, reconcile the protected SQLite `history` table by attempt, zero-based step and digest before retrying. Retain failed evidence. Recover missing history from a trusted current backup and reconcile later writes. Never reset it. A changed plan, expired window or revoked signer requires suspending the affected attempt and obtaining a new plan.

## Evidence format

All documents use UTF-8 JSON with exact, unique fields. Sign the original bytes with `ssh-keygen -Y sign -f KEY -n outcome-os.lifecycle.v1 FILE` on each signer's trusted system. Deliver `FILE.sig` alongside `FILE`. Public keys are single `ssh-ed25519 BASE64` values without comments. Use integer Unix seconds and lowercase hex SHA-256 digests.

* The register maps each capability ID to `target`, `user_role`, `observation`, a nonempty `criteria` map of ID to expectation and an `evidence` map of the five stages below to required proof descriptions.
* For **planned**, the authority signs `policy.json` with `version` 1, `capability`, the complete register entry as `requirements`, `attempt`, `issued_at`, `expires_at` and `signers`. Map each stage below to its own `identity` and `key`. Use distinct actors and keys, separate from the authority. Choose the shortest appropriate validity window, at most seven days. All observations must fall inside it and follow admission of the preceding stage.
* From implementation onward, include the exact `artifact` file (up to 64 MiB). For each stage sign `STAGE.json` containing `stage`, `identity`, `policy_sha256`, `previous_sha256`, `artifact_sha256` and `evidence_sha256`. The previous digest is initially the policy digest, then the preceding signed JSON digest. The evidence digest covers the exact `STAGE.evidence` file.
* Each `STAGE.evidence` contains `attempt`, `stage`, `artifact_sha256`, `target`, `user_role`, `observed_at`, a durable source `reference`, `source_sha256`, `source`, `result` and `checks`. Include the original observation as `STAGE.source` (up to 16 MiB), hashed in `source_sha256`. The target and role identify the intended use throughout. For “all” below, map **every** criterion ID to `"pass"`. Otherwise use `{}`. JSON files are limited to 256 KiB.

| Stage | Required source | Required result | Checks |
| --- | --- | --- | --- |
| implemented | build | built | none |
| tested | test_run | passed | all |
| deployed | production_deployment | deployed | none |
| independently_verified | Exact registered observation | completed | all |
| accepted | owner_review | accepted | all |

Choose the observation from `production_user_session`, `production_provider_receipt`, `production_completed_run` or `production_installation`. Use the [executable example](../../tests/test_verification.py) to exercise all six stages, failed proofs and recovery with `python3 -m unittest discover -s tests -p test_verification.py -v`.
