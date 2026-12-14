import test from "node:test";
import assert from "node:assert/strict";
import { readFile, mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { PGlite } from "@electric-sql/pglite";
import { submitSandboxCase } from "../sandbox.mjs";

const load = path => readFile(new URL(path, import.meta.url), "utf8");
const migration = await load("../supabase/migrations/20261214000100_outcome_sandbox.sql");
const expected = JSON.parse(await load("../../../core/contracts/v0.1.0/fixtures/shipment.json"));
const alice = "00000000-0000-4000-8000-000000000001";
const bob = "00000000-0000-4000-8000-000000000002";
const forbidden = { code: "42501" };

test("Synthetic ingestion and durable recovery using PostgreSQL with simulated Auth", async t => {
  const path = await mkdtemp(join(tmpdir(), "outcome-sandbox-"));
  let db = new PGlite(path);
  t.after(async () => {
    if (!db.closed) await db.close();
    await rm(path, { recursive: true, force: true });
  });
  // Test double at the JWT verification boundary. Never install in hosted Auth.
  await db.exec(`
    create role anon;
    create role authenticated;
    create schema auth;
    create table auth.users(id uuid primary key);
    insert into auth.users values ('${alice}'), ('${bob}');
    create function auth.uid() returns uuid language sql stable as
      $$ select nullif(current_setting('fixture.uid',true), '')::uuid $$;
    create function auth.jwt() returns jsonb language sql stable as
      $$ select current_setting('fixture.jwt',true)::jsonb $$;
    grant usage on schema auth to authenticated;
    alter default privileges in schema public grant all on tables to anon, authenticated;
    alter default privileges in schema public grant all on functions to anon, authenticated;
  `);
  await db.exec(migration);
  // Minimal PostgreSQL setups need no Supabase service_role.
  await db.exec(await load("../supabase/migrations/20261214000300_intake_grants.sql"));
  const login = async (id, claims = { is_anonymous: false }) => {
    await db.exec("reset role");
    await db.query("select set_config('fixture.uid',$1,false), set_config('fixture.jwt',$2,false)",
                   [id, JSON.stringify(claims)]);
    await db.exec("set role authenticated");
  };
  const rpc = async (fixture = "invoice", channel = "web") =>
    (await db.query("select public.outcome_intake_v1($1,$2) as receipt",
                    [fixture, channel])).rows[0].receipt;
  const rows = async () => (await db.query("select * from public.outcome_intakes_v1")).rows;
  const client = {
    async rpc(name, args) {
      assert.equal(name, "outcome_intake_v1");
      return { data: await rpc(args.p_case, args.p_channel) };
    }
  };

  await t.test("denies signed-out, unlisted, self-enrolled and anonymous identities", async () => {
    await db.exec("set role anon");
    await assert.rejects(rpc(), forbidden);
    await assert.rejects(rows(), forbidden);
    await login(alice);
    await assert.rejects(rpc(), forbidden);
    await assert.rejects(db.exec("insert into public.outcome_sandbox_members_v1 values (auth.uid())"), forbidden);
    await db.exec("reset role; insert into public.outcome_sandbox_members_v1 select id from auth.users");
    for (const claims of [{}, {is_anonymous: true}, {is_anonymous: "false"}]) {
      await login(alice, claims);
      await assert.rejects(rpc(), forbidden);
    }
  });
  let first;
  await t.test("records contract fixture, handles replay and isolates conflicting input", async () => {
    await login(alice);
    first = await submitSandboxCase(client);
    assert.deepEqual(first.shipment, expected);
    assert.equal(first.result, "recorded");
    assert.deepEqual(await submitSandboxCase(client), { ...first, result: "replayed" });
    await assert.rejects(rpc("invoice", "import"), {code:"23505"});
    assert.equal((await rows()).length, 1);
    const missing = await submitSandboxCase(client, "missing", "import");
    assert.deepEqual(missing.shipment, {
      ...expected, source_channel: "import", document_refs: [], status: "blocked",
      shipment_id: "syn-shipment-002", evidence_refs: ["syn-evidence-002"]
    });
    // Check actual RPC receipts against the public customs fixture. A missing
    // intake and a packing list cannot share one piece of evidence.
    const customs = JSON.parse(await load("../../../industries/uk-customs/fixtures/rehearsal.json"));
    const refs = [...first.shipment.evidence_refs, ...missing.shipment.evidence_refs,
                  ...customs.shipment.evidence_refs];
    assert.equal(new Set(refs).size, refs.length, "cross-package evidence ID collision");
    assert.deepEqual(customs.evidence.map(record => record.evidence_id),
                     customs.shipment.evidence_refs);
  });
  await t.test("blocks forged identity, arbitrary payload, overwrites and deletion", async () => {
    await assert.rejects(rpc("unknown"), {code:"22023"});
    await assert.rejects(rpc("invoice", null), {code:"22023"});
    await assert.rejects(db.exec("insert into public.outcome_intakes_v1 (case_id,channel) values ('unknown','web')"), {code:"23514"});
    await assert.rejects(db.exec(`insert into public.outcome_intakes_v1 (case_id,channel,owner_id) values ('invoice','web','${bob}')`), forbidden);
    await assert.rejects(db.exec("update public.outcome_intakes_v1 set channel='import'"), forbidden);
    await assert.rejects(db.exec("delete from public.outcome_intakes_v1"), forbidden);
  });
  await t.test("isolates users, rolls back an aborted transaction, revokes access immediately", async () => {
    await login(bob);
    assert.deepEqual(await rows(), []);
    await db.exec("begin");
    assert.equal((await rpc()).result, "recorded");
    await db.exec("rollback");
    assert.deepEqual(await rows(), []);
    assert.equal((await rpc()).result, "recorded");
    assert.equal((await rows()).length, 1);
    await db.exec(`reset role; delete from public.outcome_sandbox_members_v1 where user_id='${bob}'`);
    await login(bob);
    assert.deepEqual(await rows(), []);
    await assert.rejects(rpc(), forbidden);
  });
  await t.test("recovers committed receipt from disk after restart", async () => {
    await db.close();
    db = new PGlite(path);
    await login(alice);
    assert.equal((await rows()).length, 2);
    assert.deepEqual(await rpc(), { ...first, result:"replayed" });
  });
  await t.test("restores a fresh database from backup without reviving revoked access", async () => {
    await db.exec("reset role");
    const snapshot = await db.dumpDataDir();
    await db.close();
    db = new PGlite({ loadDataDir: snapshot });
    await login(alice);
    assert.deepEqual(await rpc(), { ...first, result: "replayed" });
    await login(bob);
    await assert.rejects(rpc(), forbidden);
  });
});

test("client refuses unrecognized inputs before RPC and rejects uncertain responses", async () => {
  await assert.rejects(submitSandboxCase({}, "unknown"), /built-in/);
  await assert.rejects(submitSandboxCase({rpc: async () => { throw new Error("network"); }}), /unknown/);
  for (const [response, pattern] of [
    [{ data: { result:"recorded" } }, /Unexpected/],
    [{ error: { code:"23505" } }, /Conflict/],
    [{ error: { code:"42501" } }, /access/],
    [{ error: { code:"500" } }, /unknown/],
  ]) {
    await assert.rejects(submitSandboxCase({rpc: async () => response}), pattern);
  }
});

const sample = {
  result: "recorded", received_at: "2026-12-14T12:34:56.123456+00:00", shipment: expected,
};
const receive = data => submitSandboxCase({ rpc: async () => ({ data }) });

test("client checks exact receipt and shipment fields against the synthetic fixture", async () => {
  await assert.rejects(receive({
    result: "recorded", received_at: 0, shipment: {
      schema_version: "0.1.0", source_channel: "web", shipment_id: "syn-shipment-001",
      status: "intake", extra: "untrusted",
    }
  }), /Unexpected/);
  assert.deepEqual(await receive(sample), sample);
  for (const key of Object.keys(sample)) {
    const partial = { ...sample };
    delete partial[key];
    await assert.rejects(receive(partial), /Unexpected/);
  }
  await assert.rejects(receive({ ...sample, extra: true }), /Unexpected/);
  await assert.rejects(receive({ ...sample, shipment: { ...expected, extra: true } }), /Unexpected/);
  for (const [key, value] of Object.entries(expected)) {
    const partial = { ...expected };
    delete partial[key];
    await assert.rejects(receive({ ...sample, shipment: partial }), /Unexpected/);
    const invalid = Array.isArray(value) ? [...value, "unknown"] : "unknown";
    await assert.rejects(receive({ ...sample, shipment: { ...expected, [key]: invalid } }), /Unexpected/);
  }
  for (const invalid of [null, [], {}, ["wrong-id"], "syn-invoice-001"]) {
    await assert.rejects(receive({ ...sample, shipment: { ...expected, document_refs: invalid } }), /Unexpected/);
  }
});

test("client requires an ISO timestamp string with zone, valid date and time", async () => {
  for (const received_at of [
    0, null, false, "2026-12-14", "0", "2026-12-14T12:34:56", "2026-12-14T12:34:56Z\n",
    "2026-02-29T12:34:56Z", "2026-02-31T12:34:56Z", "2026-12-14T24:00:00Z",
    "2026-12-14T12:34:56+03:75", "2026-12-14T12:34:56+25:00",
  ]) {
    await assert.rejects(receive({ ...sample, received_at }), /Unexpected/);
  }
  for (const received_at of [
    "2024-02-29T12:34:56Z", "2026-12-14T12:34:56.765432-04:00", "2026-01-01T00:01:00+01:00",
  ]) {
    const receipt = { ...sample, received_at };
    assert.deepEqual(await receive(receipt), receipt);
  }
});
