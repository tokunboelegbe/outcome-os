# Check the draft 0.1.0 contract examples

Use this optional check before reporting a result on [issue 2](https://github.com/tokunboelegbe/outcome-os/issues/2).
The producer and receiver can run the same nine tests on the same public
inputs. Use a clean, trusted Linux host with Python 3.11 or newer and
`venv`. No account, private mapping, shipment export or service is needed.

**Why check the individual tests?** In an incomplete copy, Python 3.11.18
returned exit 0 and `OK` for zero tests. Python 3.12.14 refused the empty
suite but also reported success on a partial suite. A skipped case can
still count toward nine. Inspect the individual results.

## Reproduce the pinned inputs

Obtain the reviewed [rehearsal program](contract_rehearsal.py) separately.
Put it in a new empty directory as `contract_rehearsal.py`. Review the
program and [issue 2 reference](https://github.com/tokunboelegbe/outcome-os/tree/41638601be18850ea3e2586748295484a33febde/core/contracts)
before running. This exercise tests that draft. The historical skill ZIP
has its own schemas and requires no contract dependencies.

The following preparation downloads the public commit archive and locked
wheels. Check the pins against the reviewed revision. GitHub can regenerate
an archive. If a checksum changes, preserve both observations and investigate
before extracting or installing anything.

```sh
set -eu
ref=41638601be18850ea3e2586748295484a33febde
curl -fLsS --proto '=https' --proto-redir '=https' \
  "https://github.com/tokunboelegbe/outcome-os/archive/$ref.zip" -o contracts.zip
echo 'e18d40e261f0ac271fdd471dadfc02f45299b5f9f50b6f93eb09c40fd4495ca8  contracts.zip' | sha256sum -c -
python3 -I -S -B -m zipfile -e contracts.zip .
echo "f0148fd6f3e176ae6ac8d596e7ea14cd6f5010692c10ba7c6ce5173212ccce42  outcome-os-$ref/requirements.txt" | sha256sum -c -
python3 -I -m venv env
env/bin/python -I -m pip --isolated --disable-pip-version-check --no-cache-dir install \
  --only-binary=:all: --require-hashes -r "outcome-os-$ref/requirements.txt"
```

## Run offline

In the same terminal, disconnect network access for the rehearsal. Run
from the directory containing the reviewed program and the new environment.

```sh
set -eu
env/bin/python -I -B contract_rehearsal.py "outcome-os-$ref"
```

Require exit 0 and one JSON result of kind `synthetic-contract-rehearsal`
with `v` equal to 1. Check the full reference above, version `0.1.0`,
the interpreter and 18 inputs. The input digest must be
`a54bf2de78debfb7493fbcae77576f395d4c97127db02765b048916be48d9391`.
The nine distinct names in `passed` must match the nine methods of
`test_contracts.ContractTests` in the [reference test module](https://github.com/tokunboelegbe/outcome-os/blob/41638601be18850ea3e2586748295484a33febde/tests/test_contracts.py).
They cover the version pin, six schemas and fixtures, evidence and its
source, broken links, deadlines, capability limits, adapter reconciliation,
release identity and malformed command inputs.

The program checks all 16 files under the reference's core/contracts
directory, the dependency lock and the test module. The digest is SHA-256
of the compact, key-sorted JSON object mapping each relative path to the
lowercase SHA-256 of its bytes. The program copies only matching bytes into
a private temporary directory, checks the six installed distribution
versions, runs the unchanged suite and compares the inputs again. Use a
quiescent source, a trusted interpreter and a local filesystem. Do not
select a private project. Extra files are outside the comparison and
are excluded from the test copy. The program cannot authenticate the
interpreter, dependencies or operator.

## Report the scope accurately

Preserve failed checks privately. If inputs are missing, stale or linked,
return to the pinned download in a fresh directory. If a dependency fails
to install, use a supported interpreter and its own pip with the same lock.
Do not remove a failing test or weaken a dependency pin.

An accurate result can say which version, interpreter and nine public cases
passed. Report discrepancies using invented examples only. Never post raw
logs, paths or private records. The receipt cannot establish whether an
application maps the fields correctly. The receiver still needs to test
their own mappings, migration and rollback and explicitly record agreement
or concerns on issue 2. Historical sample results belong on
[issue 3](https://github.com/tokunboelegbe/outcome-os/issues/3).
