import { test } from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { readFile } from "node:fs/promises";

// Reuse the pinned test-only dependency of the Lovable sandbox.
const { PGlite } = createRequire(new URL("../../lovable/package.json", import.meta.url))("@electric-sql/pglite");
const migration = await readFile(new URL("../supabase/migrations/20261214000200_activity_v1.sql",
                                        import.meta.url), "utf8");
const forbidden = { code: "42501" };
const invalid = { code: "22023" };
const alice = "00000000-0000-4000-8000-000000000001";
const bob = "00000000-0000-4000-8000-000000000002";
const base = "https://github.com/tokunboelegbe/outcome-os/";
const sample = {
  version: "0.1.0", id: "synthetic-1", at: "2026-12-14T00:00:00Z",
  actor: "live-store", kind: "test", task: "B09", depends_on: ["B03"],
  to: "implementation", source: "agent-reported",
  summary: "Synthetic validation fixture.", evidence: [],
};
const collector = {
  ...sample, id: "gh-synthetic", actor: "github", source: "verified",
  evidence: [base + "issues/1#issuecomment-123"], to: null, depends_on: [],
};

test("Optional Supabase activity store with simulated Auth", async t => {
  let db = new PGlite();
  t.after(async () => { if (!db.closed) await db.close(); });
  // Test only. Model legacy broad grants and a service role bypassing RLS.
  await db.exec(`
    create role authenticated;
    create role anon;
    create role service_role bypassrls;
    create schema auth;
    create table auth.users(id uuid primary key);
    insert into auth.users values ('${alice}'), ('${bob}');
    create function auth.uid() returns uuid language sql stable as
      $$ select nullif(current_setting('fixture.uid',true),'')::uuid $$;
    create function auth.jwt() returns jsonb language sql stable as
      $$ select current_setting('fixture.jwt',true)::jsonb $$;
    grant usage on schema auth to authenticated;
    alter default privileges in schema public grant all on tables to anon, authenticated, service_role;
    alter default privileges in schema public grant all on functions to anon, authenticated, service_role;
  `);
  await db.exec(migration);
  const role = async name => db.exec("reset role; set role " + name);
  const login = async (user, claims = { is_anonymous: false }) => {
    await db.exec("reset role");
    await db.query("select set_config('fixture.uid',$1,false), set_config('fixture.jwt',$2,false)",
                   [user, JSON.stringify(claims)]);
    await role("authenticated");
  };
  const append = async (event = sample, origin = "reviewed") => (
    await db.query("select public.outcome_live_append_v1($1::jsonb, $2) as result",
                   [JSON.stringify(event), origin])
  ).rows[0].result;
  const read = async () => (await db.query(
    "select event from public.outcome_live_events_v1 order by at_utc,id"
  )).rows.map(row => row.event);

  await t.test("only the service can append via RPC, including with legacy grants", async () => {
    for (const name of ["anon", "authenticated", "service_role"]) {
      await role(name);
      if (name !== "authenticated") await assert.rejects(read(), forbidden);
      for (const sql of [
        "insert into public.outcome_live_events_v1 default values",
        "update public.outcome_live_events_v1 set id='other'",
        "delete from public.outcome_live_events_v1",
        "truncate public.outcome_live_events_v1",
        "insert into public.outcome_live_readers_v1 default values",
        "delete from public.outcome_live_readers_v1",
      ]) await assert.rejects(db.exec(sql), forbidden);
      if (name !== "service_role") {
        await assert.rejects(append(), forbidden);
        await assert.rejects(db.exec("select outcome_live_private.append_event('{}','reviewed')"),
                             forbidden);
      }
    }
    assert.equal(await append(), "recorded");
    assert.equal(await append(), "replayed");
    await assert.rejects(append({ ...sample, summary: "Synthetic conflict" }), {code: "23505"});
    assert.equal(await append(collector, "collector"), "recorded");
  });

  await t.test("rejects hidden fields, malformed types, sensitive text and forged verification", async () => {
    await role("service_role");
    for (const key of Object.keys(sample)) {
      const partial = { ...sample };
      delete partial[key];
      await assert.rejects(append(partial), invalid);
      if (key !== "to") await assert.rejects(append({ ...sample, [key]: null }), invalid);
    }
    for (const patch of [
      { unexpected: 1 }, { version: "0.2.0" }, { id: "gh-synthetic" }, { actor: "other" },
      { to: "unknown" }, { task: 11 }, { kind: "send" }, { source: "verified" },
      { source: "reconstructed" }, { depends_on: [sample.task] }, { depends_on: [4] },
      { depends_on: ["a", "a"] }, { depends_on: ["example.net/"] }, { depends_on: ["github_pat_"] },
      { evidence: [base + "issues/0"] }, { evidence: [base + "issues/1?extra=1"] },
      { evidence: ["https://example.org/"] }, { evidence: [false] },
      { evidence: [base + "pull/2", base + "pull/2"] },
      { at: "2026-01-01T24:00:00Z" }, { at: "2026-02-29T00:00:00Z" },
      { summary: " " }, { summary: "x".repeat(181) }, { summary: "a\nb" },
      { summary: "dummy@example.org" }, { summary: "https://example.org/" },
      { summary: "secret: placeholder" }, { summary: "<tag>" }, { summary: "a\u202eb" },
      { summary: "192.0.2.1" }, { summary: "+0000000000000" },
    ]) await assert.rejects(append({ ...sample, ...patch }), invalid);
    for (const origin of [null, "unknown", "collector"]) {
      await assert.rejects(append(sample, origin), invalid);
    }
    await assert.rejects(append(collector, "reviewed"), invalid);
    for (const patch of [
      { id: "synthetic" }, { actor: "implementation" }, { to: "adapters" },
      { depends_on: ["B01"] }, { evidence: [] },
      { evidence: [base + "pull/2", base + "issues/3"] },
    ]) await assert.rejects(append({ ...collector, ...patch }, "collector"), invalid);
  });

  await t.test("only a verified full commit ID may contain a phone-like digit run", async () => {
    await role("service_role");
    const sha = "f".repeat(14) + "0".repeat(12) + "d".repeat(14);
    const id = "gh-commit-" + sha;
    const commit = { ...collector, id, kind: "execution", evidence: [base + "commit/" + sha] };
    for (const badId of [
      id.slice(0, -1), id + "a", id.slice(0, -1) + "g", id.slice(0, -1) + "D",
      "gh-action-" + sha, "gh-other-" + id, id + "\n",
    ]) await assert.rejects(append({ ...commit, id: badId }, "collector"), invalid);
    await assert.rejects(append(commit, "reviewed"), invalid);
    for (const patch of [
      { actor: "implementation" }, { source: "agent-reported" }, { source: "reconstructed" },
      { summary: id }, { task: id }, { summary: "secret: placeholder" },
    ]) await assert.rejects(append({ ...commit, ...patch }, "collector"), invalid);
    for (const patch of [{ id }, { id: "local-" + sha }, { depends_on: [id] }]) {
      await assert.rejects(append({ ...sample, ...patch }), invalid);
    }
    await db.exec("begin");
    try {
      assert.equal(await append(commit, "collector"), "recorded");
      assert.equal(await append(commit, "collector"), "replayed");
    } finally {
      await db.exec("rollback");
    }
  });

  await t.test("denies unlisted, anonymous, unauthenticated and revoked readers", async () => {
    await login(alice);
    assert.deepEqual(await read(), []);
    await db.exec("reset role; insert into public.outcome_live_readers_v1 select id from auth.users");
    await login(alice);
    assert.deepEqual(await read(), [collector, sample]);
    assert.deepEqual((await db.query("select user_id from public.outcome_live_readers_v1")).rows,
                     [{user_id: alice}]);
    await assert.rejects(append(), forbidden);
    for (const claims of [{}, { is_anonymous: true }, { is_anonymous: "false" }]) {
      await login(alice, claims);
      assert.deepEqual(await read(), []);
    }
    await login("");
    assert.deepEqual(await read(), []);
    await db.exec("reset role");
    await db.query("delete from public.outcome_live_readers_v1 where user_id=$1", [bob]);
    await login(bob);
    assert.deepEqual(await read(), []);
  });

  await t.test("orders late events, rolls back failures and denies owner mutation", async () => {
    const late = { ...sample, id: "synthetic-late", at: "2026-12-13T23:59:59Z",
                   source: "reconstructed", actor: "implementation",
                   evidence: [base + "actions/runs/1/attempts/2"] };
    await role("service_role");
    await db.exec("begin");
    assert.equal(await append(late), "recorded");
    await db.exec("rollback");
    assert.equal(await append(late), "recorded");
    await db.exec("reset role");
    for (const sql of ["delete from", "truncate", "update"]) {
      await assert.rejects(db.exec(sql + " public.outcome_live_events_v1"
        + (sql === "update" ? " set id='x'" : "")), forbidden);
    }
    await login(alice);
    assert.deepEqual(await read(), [late, collector, sample]);
  });

  await t.test("restores durable history, deduplication and reader revocation", async () => {
    await db.exec("reset role");
    const snapshot = await db.dumpDataDir();
    await db.close();
    db = new PGlite({ loadDataDir: snapshot });
    await role("service_role");
    assert.equal(await append(), "replayed");
    await login(alice);
    assert.equal((await read()).length, 3);
    await login(bob);
    assert.deepEqual(await read(), []);
  });
});
