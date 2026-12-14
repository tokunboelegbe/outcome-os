# Optional activity history for Lovable and Supabase

Keep GitHub as the audit source and the reviewed JSON feed as the portable snapshot. This template adds a durable, append-only copy of **public-safe** activity for an explicitly enrolled group. A host may use Supabase Realtime for faster refresh. The default dashboard needs neither a database nor credentials. No subscription, project, user, key or deployment is created here.

## Local verification

Run from a reviewed checkout with Node 22 or 24. The tests reuse the [Lovable template's lockfile](../lovable/package-lock.json) and its Apache-2.0 PGlite development dependency. No Supabase credentials or services are needed.

```sh
npm ci --ignore-scripts --prefix templates/lovable
node --test templates/live-supabase/tests/*.test.mjs
```

Acceptance requires that only the service RPC append, unapproved readers see no records, invalid or conflicting events never replace originals, replay produces one row, and backup recovery preserves ordering and revocation. On 2026-12-14 UTC Node 24.22.3 and PGlite 0.6.3 passed the [six test results](tests/store.test.mjs) on Linux with simulated Auth, broad default grants and a service role that bypasses RLS. A separate compatibility check loaded a 41-event GitHub collector snapshot twice. The first pass recorded 41 rows, the second replayed 41, and the ordered JSON equaled the input. The tests never publish their synthetic fixtures.

## Trust and redaction

1. Accept only a reviewed public event or a record derived from a trusted GitHub collector. Apply the [shared v0.1.0 validator](../../core/activity/__init__.py) **before** transport. Reject duplicate JSON keys before conversion to JSONB. A JSONB object loses duplicate-key information.
2. Treat summaries as plain text. Keep raw issue bodies, prompts, customer details, amounts, internal links, identity mappings, logs, credentials and private evidence outside the pipeline. Use only the public repository's approved evidence routes. Inspect proposed summaries for sensitive context. Pattern matching cannot prove anonymity. Reject uncertain input before it reaches provider logs.
3. The database checks exact keys, actor and recipient names, event kinds, timestamps, dependency and evidence limits, URL forms and common leak markers. It rejects some invisible characters and caps normalized JSON at 32 KiB per event. Store only public-safe content even though reads require membership.
4. Use a separate server-side writer in an isolated project. Never accept an origin argument from a browser or agent. Only the trusted collector may assert `collector`, with `verified`, actor `github`, an ID beginning `gh-`, one evidence link, no dependencies and no recipient. The independent review path sets `reviewed` for `agent-reported` or `reconstructed`. An evidence link does not upgrade a claim. SQL cannot authenticate a GitHub event or detect a dishonest writer. Never give agents the server key.

## Integration procedure for an authorized disposable sandbox

1. Confirm the Lovable project's actual backend and Auth model. Use an isolated Supabase project with control over migrations, grants and publication settings. Keep `outcome_live_private` outside exposed schemas. Apply the [transactional migration](supabase/migrations/20261214000200_activity_v1.sql) once as the trusted migration owner. It requires Supabase Auth functions, the standard API roles and an owner able to write through RLS. Review inherited grants, including any custom roles, before exposing the API.
2. Enroll approved non-anonymous Auth UUIDs through owner-only inserts into `public.outcome_live_readers_v1(user_id)`. Remove the exact membership row to revoke access. Test signed-out, unlisted, anonymous, enrolled and revoked sessions. Never expose the membership table via Realtime. Do not rely on user-editable metadata.
3. From a dedicated backend client with no user session, call `outcome_live_append_v1` with `p_event` set to the validated event and `p_origin` derived from the trusted producer. The service role has only RPC access to this store. Keep its broader project privileges isolated from the application. The public RPC runs with caller privileges and delegates to a fixed, private definer function with an empty search path.
4. Treat `recorded` and `replayed` as successful receipts. On timeout, retry only the same immutable payload and ID. Code `23505` signals conflicting content. Stop and reconcile the source. Code `22023` rejects the event. Report only safe status codes. Append a distinct correction record for an approved correction. Update, delete and truncate are blocked. A privileged database administrator can alter controls, so this is not tamper-proof storage.
5. In Lovable use a publishable client key and the user's authenticated session. Read `event` from `outcome_live_events_v1` in ascending `at_utc,id` order. Return the event objects as the feed array. Validate the entire result, including unique IDs, against the existing feed contract. Keep pages within the project row limit. Rescan from the beginning on refresh because reconstructed records may arrive late. Never interpret an incomplete or unauthorized read as an empty successful history. Clear cached data on logout or revoked access.

### Optional Realtime

For a small audience, enable **only** `public.outcome_live_events_v1` in the existing `supabase_realtime` publication after verifying RLS. Leave other publication entries untouched. Subscribe to `postgres_changes` for `INSERT` on that exact table. Once subscribed, fetch the ordered snapshot. Treat each notification as a hint and coalesce refreshes. If a notification arrives during a read, repeat the snapshot. Refresh periodically and on reconnect even if no hints arrive. Close the channel and clear local state on sign-out. Keep the default JSON path when this integration is disabled.

Supabase [compares two change mechanisms](https://supabase.com/docs/guides/realtime/subscribing-to-database-changes). Postgres Changes is simpler for this small read-only projection. [Per-subscriber authorization and single-threaded processing](https://supabase.com/docs/guides/realtime/postgres-changes) constrain throughput. Delete events lack normal RLS checks. [Plan limits](https://supabase.com/docs/guides/realtime/limits) may disconnect subscribers. For scale, benchmark private Broadcast channels with [Realtime authorization](https://supabase.com/docs/guides/realtime/authorization) and minimal change hints. Neither mechanism is the source of history.

### Release gates and recovery

Hosted Auth, function exposure, actual Lovable integration, cross-session revocation, Realtime delivery, cold reconnect, throughput and hosted recovery remain unverified. Before promotion, demonstrate them in isolation, compare event IDs and counts with the canonical snapshot and preserve sanitized evidence. Disable the writer and channel first on failure. Revoke compromised credentials, remove publication membership for the feed only, and use the reviewed public snapshot. Restore in a fresh sandbox, reapply current reader revocations before access, then compare the full ordered history. Do not make private data public to recover access.

Primary references checked 2026-12-14 include Supabase [Data API grants](https://supabase.com/docs/guides/api/securing-your-api), [RLS](https://supabase.com/docs/guides/database/postgres/row-level-security), [function security](https://supabase.com/docs/guides/database/functions), [key isolation](https://supabase.com/docs/guides/getting-started/api-keys) and [backup scope](https://supabase.com/docs/guides/platform/backups). Existing projects may grant broad access by default. Secret keys bypass RLS. Database backups depend on plan and exclude files in Storage.
