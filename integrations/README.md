# Offline provider rehearsal

## Acceptance criteria for 0.1.0

No live provider access, customer records, permission escalation or external side effects. With Python 3.11+ and synthetic data only, the rehearsal must meet these checks.

- Record each synthetic object once, including after restart and concurrent delivery. A changed payload with the same key must fail closed.
- Accept only explicitly granted operations for a single shipment. Reject expired and revoked grants, unknown fields, commands and non-integral money.
- Preserve uncertainty across restarts and retries until a separate observation agrees. Match net settlement using exact currency, reference and minor units. Hold any discrepancy.
- Validate adapter and evidence outputs against the shared v0.1.0 contracts. Never infer regulatory clearance, real payment or a customer message.
- Offer a scoped read-only MCP fixture. Reject unauthorized calls and invalid input without logging or reflecting arbitrary content. Check the protocol from a subprocess.

## Try it

Run at the root of a reviewed checkout. The commands below use the bundled [synthetic fixture](synthetic.json). The rehearsal and stdio server need only the Python standard library. The suite also needs the [contract test dependency](../core/contracts/README.md).

```sh
python3 -m integrations.sandbox
python3 -m unittest discover -s tests -p test_adapters.py -v
```

Expected output from the first command

```json
{"intake_summary":{"documents":1,"inquiries":1,"synthetic":true},"settlement_summary":{"comparison":"matched","synthetic":true}}
```

This runs four **offline simulations** over normalized observations. It never contacts a provider or accepts a token. The outputs show the expected observations in the journal. They cannot establish ownership, funds received, authorization to act, regulatory clearance or live integration readiness.

| Operation | Identity and comparison | Limit |
|---|---|---|
| `workspace.document` | Synthetic document ID and SHA-256. The demonstration digest covers the UTF-8 bytes of `synthetic` without a newline. | No download or extraction. Supply a distinct immutable ID for each version. |
| `highlevel.inquiry` | Inquiry ID plus normalized channel | No contact details, messages or sends. |
| `stripe.payment` | Payment ID, positive gross, nonnegative fee, settled flag | GBP minor units only. Refunds, disputes, reserves, splits and FX are outside scope. |
| `bkper.entry` | Unique posting ID linked by payment ID, positive net and posted flag | Requires exactly one payment and one posting. No accounting actions. |

## Repeat a run and recover

The caller is trusted test code. Give each rehearsal an idle SQLite connection dedicated to one synthetic organization, using the default transaction mode. SQLite autocommit is unsupported. Use one connection per worker. Grant only the named operations and one synthetic shipment per session. The default grant is empty. A grant expires after 300 seconds by default. Calling `revoke()` closes the session grant. These are mock grants. The caller controls the database and can create new grants. Do not attach a private database or treat the class as an authentication boundary.

```python
import json
import sqlite3
from pathlib import Path
from integrations.sandbox import Rehearsal

fixture = json.loads(Path("integrations/synthetic.json").read_text())
db = sqlite3.connect(":memory:")
try:
    run = Rehearsal(db, fixture["shipment"], ["stripe.payment"])
    payload = fixture["observations"]["stripe.payment"]
    receipt, evidence = run.observe("stripe.payment", payload, lost_ack=True)
    assert receipt["reconciliation_required"]
    assert run.observe("stripe.payment", payload) == (receipt, evidence)
finally:
    db.close()
```

A repeated delivery returns the stored status. A separate `reconcile(operation, observation)` call requires an exact match with the original observation before clearing uncertainty. The caller must supply an independent observation. A simulation cannot authenticate its source. Changed or invalid updates to a known key within the shipment grant mark the key disputed, preserving the original. A different entry ID for the same payment anywhere in the organization’s journal causes a hold. Never clear a hold by changing keys or treating retries as confirmation.

Each successful call returns [adapter and evidence records](../core/contracts/README.md). The digest covers the original normalized observation serialized with sorted keys and compact JSON separators. The evidence identifies the object ID field. It describes the simulated observation, with no verified real-world fields. SQLite stores local observations and an audit of decisions. It has no tamper resistance. For a disposable fixture, repeat from scratch in a fresh database. To test restart, preserve the original database, use SQLite backup, reopen the copy and verify the same receipts and counts. There is no previous journal format or migration.

## Connect a local MCP client

Only attach an inspected, pinned checkout. From the repository root, the following optional [Claude Code setup](https://code.claude.com/docs/en/mcp) registers a local stdio command. Use a trusted absolute Python 3.11+ executable if your client has a different PATH.

```sh
claude mcp add --transport stdio outcome-rehearsal -- python3 -I "$PWD/integrations/mcp_stdio.py"
```

A compatible host can instead launch `python3 -I /absolute/path/to/integrations/mcp_stdio.py`. Start with no extra flags. Ask it to list tools, then call `intake_summary` with an empty object. Expect counts of one document and one inquiry. The optional startup flag `--finance` also exposes `settlement_summary` for the synthetic example. End the process to revoke access. Remove the local registration with `claude mcp remove outcome-rehearsal`. The server has no network listener, arbitrary paths, query interface or mutation tools. Startup options are controlled by the host. Local process access is the trust boundary. Tool calls cannot grant new scopes. The server prints fixed decision categories to stderr and accepts lines up to 65,536 bytes.

Protocol scope covers the MCP 2025-06-18 [stdio transport](https://modelcontextprotocol.io/specification/2025-06-18/basic/transports), [initialization](https://modelcontextprotocol.io/specification/2025-06-18/basic/lifecycle), ping, [tools/list and tools/call](https://modelcontextprotocol.io/specification/2025-06-18/server/tools). The evidence section records the Python MCP SDK smoke test. Individual desktop and hosted clients, remote auth, tenant isolation and deployment remain unverified.

## Evidence

On 2026-12-14 UTC, Python 3.12.14 on Linux passed all 14 tests in [test_adapters.py](../tests/test_adapters.py). Twelve concurrent deliveries produced one stored observation. A restored journal returned the same receipt. Peer review found that cross-shipment duplicate postings and invalid updates could leave a match in place. New regression tests reproduced both issues before correction. Duplicate postings on either shipment, changed amounts, invalid updates, unknown references and ambiguous results now hold settlement. A disputed key remained on hold after restart. Both SQLite autocommit modes were rejected. Expired and revoked grants failed closed. Malformed MCP handshakes, requests and undeclared arguments failed without reflecting tool input. The optional installed Python MCP SDK 1.29.0 negotiated 2025-06-18, listed one tool by default and two with `--finance`, and returned the projections shown above. No external account was connected. These results cover the synthetic environment only.

Read the [provider research and outstanding gates](providers.md) before designing a private integration.
