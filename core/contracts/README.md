# Shared contracts 0.1.0

Use these draft JSON Schema 2020-12 documents to build private mappings against a pinned revision. All bundled examples are synthetic, including the release receipt and its placeholder commit. These records describe inputs, limits and results. They grant no permissions.

## Acceptance criteria

1. Each self-contained schema must validate as Draft 2020-12 and accept its own fixture.
2. The validator must reject omitted fields, unknown keys, invalid versions, duplicate references, invalid timestamps, unsafe adapter results and inconsistent evidence links.
3. A separate check must resolve the synthetic evidence, recompute the original checksum and compare the referenced value. No provider or network access is needed.
4. Retain an immutable compatibility baseline for each accepted revision. A changed interface needs an issue, agreement from affected owners, a new version directory, migration and rollback guidance, and successful old and new contract suites in both environments.

## Use

From the repository root with Python 3.11+ and the pinned requirements installed, run `python -m unittest discover -s tests -p test_contracts.py`. Validate individual UTF-8 JSON files offline with `python -m core.contracts shipment core/contracts/v0.1.0/fixtures/shipment.json`. Choose the kind from a trusted workflow. Unknown kinds and versions fail closed. The command accepts one file up to 1 MiB and emits no field values. Keep private paths, records and failures within authorized systems.

```python
from core.contracts import validate, validate_shipment

validate("shipment", shipment)
validate_shipment(shipment, evidence_records)
```

Map external IDs to stable opaque references inside the business boundary. Use a separate private store to resolve references and authorize each read. Preserve originals. A reference must point at the exact version of its evidence. A verified field still requires an independent comparison against an authorized source. Only an external policy engine can approve transitions, access or live actions.

| Record | Meaning and extra checks |
| --- | --- |
| [Shipment](v0.1.0/shipment.schema.json) | Intake may lack documents and deadlines. Deadlines reference evidence and use UTC. Port uses five-character location codes. Verify locations, authority, source documents and status independently. |
| [Evidence](v0.1.0/evidence.schema.json) | An observation scoped to one field. Compute the lowercase SHA-256 digest over the original bytes before normalization. Scope never authorizes publication. |
| [Capability](v0.1.0/capability.schema.json) | One invocation specification. Resolve schema names only within a trusted registry. Enforce zero spend and zero external writes in the executor. |
| [Adapter](v0.1.0/adapter.schema.json) | Sandbox receipt. Authenticate and check scopes separately. Persist one key per operation and input digest. On ambiguity, stop retries and reconcile against independent evidence. |
| [Exception](v0.1.0/exception.schema.json) | Isolate the referenced entity, retain attempt counts and require explicit authorization before recovery. |
| [Release](v0.1.0/release.schema.json) | Resolve the revision, compatibility and test evidence against the actual release before installing. |

Treat all payloads as untrusted data. The reference validator adds calendar, membership and cross-record checks that JSON Schema alone cannot guarantee. It does not verify source authenticity, permissions or legal validity. Keep private extensions in separate records keyed by ID. Standalone historical records use the schemas in that skill's package.
