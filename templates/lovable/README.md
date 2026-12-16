# Lovable sandbox · synthetic shipment intake

**Scope** — This template adds a small authenticated intake flow to a Lovable app in an isolated test environment. An operator chooses one of two synthetic cases. PostgreSQL stores an immutable receipt under that operator's account. The missing invoice stays blocked. No files, arbitrary field values, customer messages, charges, bookings or declarations cross this interface.

The executable contract is [shipment 0.1.0](../../core/contracts/v0.1.0/shipment.schema.json). The database creates the synthetic fields. A client cannot pick an owner, status or timestamp. A receipt proves local intake only. It says nothing about customs eligibility, document authenticity or financial authority.

## Test without connecting an account

In the full repository, run with Node 22 or 24 and npm.

```sh
cd templates/lovable
npm ci --ignore-scripts --no-fund
npm test
```

The test uses [PGlite](https://pglite.dev/) 0.6.3 (Apache-2.0, development only) to run the migrations in a disposable local PostgreSQL database. It simulates Auth claims and compares a receipt to the shared contract fixture. Successful checks include role denials, owner separation, failed transaction rollback, replay after restart, and restoration into a new database from a snapshot. No hosted account is contacted during the tests. Dependency installation downloads the locked test package.

## Connect a disposable Lovable sandbox

1. With the project owner's permission, identify the current hosting region, active branch, backend, authentication, migrations, integrations and release process. Keep this inventory private. Create an isolated test copy with no production keys, webhooks or customer records. A branch alone does not isolate a database. Confirm the test database identifier before migration. Preserve the existing site.
2. Prefer the app's existing backend type. For a fresh sandbox, select Lovable's built-in backend or an isolated Supabase project. Confirm that Supabase Auth helpers, a signed-in browser client, row level security and the public schema RPC endpoint are available. Never use service-role credentials in a browser. Review [platform boundaries](research.md) before connecting anything.
3. For a new sandbox, apply the [initial setup](supabase/migrations/20261214000100_outcome_sandbox.sql) followed by the [privilege repair](supabase/migrations/20261214000300_intake_grants.sql) via the sandbox owner's reviewed migration process. For an existing v1 install, apply only the repair. For a Supabase CLI layout, copy into the app's `supabase/migrations/` in sequence, adjusting the migration timestamp before first use for ordering. For a different layout, review and port the SQL with the app's normal tooling. Stop if existing names, permissions, default grants or policies conflict. Regenerate private application types.
4. Create two permanent test users. The database owner must enroll each permitted test user directly in `public.outcome_sandbox_members_v1(user_id)` using the UUID from Auth. No self-enrollment path is supplied. Removing the membership denies further reads and inserts, including for already issued sessions. Retain or dispose of previous test receipts under the sandbox retention policy. Never commit test identities, JWTs or user lists.
5. Copy [sandbox.mjs](sandbox.mjs) into the sandbox app. Import it in a signed-in client page. Pass the existing Supabase browser client. Use an explicit button click and display the three result fields as plain text. Disable the button while pending. Never use values from an untrusted document as instructions.

```js
import { submitSandboxCase } from "./sandbox.mjs";

async function onTryCase(supabase) {
  const receipt = await submitSandboxCase(supabase, "invoice", "web");
  return [receipt.result, receipt.shipment.shipment_id, receipt.shipment.status];
}
```

### Privilege repair and upgrades

A broad default grant previously allowed a privileged service role to read or change intake tables even with row level security enabled. The initial setup removes direct service grants before committing. The forward migration also repairs earlier installations, including stale column permissions. It preserves the receipts, enrollment data, policies and unrelated project defaults. The service role is optional. No new role or credential is created.

Before upgrading, isolate the sandbox and verify a backup. Use its migration owner. Keep client and service access disabled until both the migration and effective permission checks pass. If the migration raises SQLSTATE 42501, the transaction rolls back and prior grants can remain in place. Have the project owner resolve unexpected role inheritance or ownership, or move the test into a separate project. Reapply the repair and retest. Do not restore old broad grants as a rollback. Repeat the permission checks after database restores and subsequent role or schema changes.

Verify privileges with the database owner's administrative tools. The effective permissions for the API roles on the two intake tables and intake RPC should match this matrix. No service key belongs in a browser.

| Role | Enrollment table | Intake table | Intake RPC |
| --- | --- | --- | --- |
| `anon` | None | None | None |
| `authenticated` | Select under row policy | Select under row policy and insert only `case_id` and `channel` | Execute as caller |
| `service_role`, if present | None | None | None |

The local grant test simulates broad defaults, checks table and column privileges, challenges the service role directly, reapplies the repair, replays an existing receipt and rejects residual inherited access. Hosted permissions still require independent verification.

### Suggested Lovable prompt after owner setup

> On the isolated sandbox branch, add a signed-in preview page with two buttons. Call the supplied submitSandboxCase helper with the existing signed-in browser client, the case invoice or missing, and channel web. Show the returned result, shipment ID and status as text. Prevent repeated clicks while pending. Show a recovery message on error. Keep all other routes unchanged. Do not change the database, connect services, submit real data or publish.

## Hosted verification still required

Run the matrix using real test sessions on the target sandbox, including the browser and its gateway. Record the deployed migration revision, platform, test role, expected outcome, observed outcome and UTC time privately. Share only synthetic results upstream.

| Test | Expected result |
| --- | --- |
| Signed out, anonymous Auth session, missing anonymous flag or no enrollment | No receipt available |
| Enrolled A submits invoice from web twice | `recorded`, then `replayed` with the original timestamp and status `intake` |
| A submits invoice from import | Conflict, SQLSTATE 23505. Original unchanged |
| A submits missing | A distinct receipt, status `blocked`, no document references |
| Enrolled B lists receipts before own submission | Empty, including if filtering on A's UUID |
| B tries to choose an owner or update a receipt | Denied |
| Revoke enrollment while signed in | Further selects return no rows and submissions fail |
| Two simultaneous submits with the same case and channel | One receipt. Check the result after any transport error |

**Audit and recovery.** The primary key is the signed-in owner and case. Each owner can have at most two immutable rows. The timestamp, source channel, generated shipment and configuration version form the receipt. No separate retry ledger is kept. If a response is lost, read the current user's `case_id, channel, received_at, shipment` from `outcome_intakes_v1` for that case. Compare channel and expected fields before resubmitting the same pair. Stop on conflicts or unavailable verification. Never retry by changing identity. No background worker, external queue or third-party write is involved.

**Rollback.** Revoke test memberships and disable the page. Revert the app change through review. The new tables can remain isolated while the owner verifies backup restoration in a separate test environment. Preserve evidence before any approved cleanup. App history cannot restore data. Future changes require a reviewed forward migration and regression run.

**Limits.** The local tests simulate request claims without verifying JWTs, hosted gateway behavior, account recovery, actual access logs, concurrency, cost or the provider's backup process. The synthetic shipment IDs repeat across test users. Never combine them as real records. Do not enable production workflows on this schema.
