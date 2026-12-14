import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { PGlite } from "@electric-sql/pglite";

const sql = path => readFile(new URL(path, import.meta.url), "utf8");
const base = "../supabase/migrations/20261214000100_outcome_sandbox.sql";
const patch = "../supabase/migrations/20261214000300_intake_grants.sql";
const tables = ["outcome_sandbox_members_v1", "outcome_intakes_v1"];

async function checkGrants(db) {
  const privileges = await db.query(`
    select r as role, t as target, p as privilege
    from unnest(array['anon', 'authenticated', 'service_role']) as r
    cross join unnest(array['public.outcome_sandbox_members_v1',
                            'public.outcome_intakes_v1']) as t
    cross join unnest(array['SELECT','INSERT','UPDATE','DELETE','TRUNCATE',
                            'REFERENCES','TRIGGER']) as p
    where has_table_privilege(r, t, p)
    order by 1,2,3`);
  assert.deepEqual(privileges.rows, [...tables].sort().map(name => ({
    role: "authenticated", target: "public." + name, privilege: "SELECT"
  })));
  const columns = await db.query(`
    select r as role, c.relname as target, a.attname as col, p as privilege
    from pg_catalog.pg_class c
    join pg_catalog.pg_attribute a on a.attrelid=c.oid and a.attnum>0 and not a.attisdropped
    cross join unnest(array['anon','authenticated','service_role']) as r
    cross join unnest(array['INSERT','UPDATE','REFERENCES','SELECT']) as p
    where c.oid in ('public.outcome_sandbox_members_v1'::regclass, 'public.outcome_intakes_v1'::regclass)
      and has_column_privilege(r, c.oid, a.attnum, p)
      and not (r='authenticated' and p='SELECT')
    order by 1,2,3,4`);
  assert.deepEqual(columns.rows, ["case_id", "channel"].map(col => ({
    role: "authenticated", target: "outcome_intakes_v1", col, privilege: "INSERT"
  })));
  const execute = await db.query(`
    select r as role from unnest(array['anon','authenticated','service_role']) as r
    where has_function_privilege(r, 'public.outcome_intake_v1(text,text)', 'EXECUTE')`);
  assert.deepEqual(execute.rows, [{role: "authenticated"}]);
  await db.exec("set role service_role");
  try {
    for (const name of tables) {
      await assert.rejects(db.exec("select * from public." + name), {code:"42501"});
      await assert.rejects(db.exec("truncate public." + name), {code:"42501"});
    }
    await assert.rejects(db.exec("select public.outcome_intake_v1('invoice','web')"), {code:"42501"});
  } finally {
    await db.exec("reset role");
  }
}

test("intake privileges stay scoped despite broad Supabase defaults", async t => {
  const db = new PGlite();
  t.after(() => db.close());
  await db.exec(`
    create role anon;
    create role authenticated;
    create role service_role bypassrls;
    create schema auth;
    create table auth.users(id uuid primary key);
    create function auth.uid() returns uuid language sql stable as
      $$ select '00000000-0000-4000-8000-000000000001'::uuid $$;
    create function auth.jwt() returns jsonb language sql stable as
      $$ select '{"is_anonymous":false}'::jsonb $$;
    grant usage on schema auth to authenticated;
    alter default privileges in schema public grant all on tables to anon, authenticated, service_role;
    alter default privileges in schema public grant all on functions to anon, authenticated, service_role;
  `);
  await db.exec(await sql(base));
  await checkGrants(db);
  await db.exec(`
    insert into auth.users values (auth.uid());
    insert into public.outcome_sandbox_members_v1 values (auth.uid());
    set role authenticated;
    select public.outcome_intake_v1('invoice','web');
    reset role;
    -- Simulate an older install with stale table, column and function grants.
    grant all on public.outcome_sandbox_members_v1, public.outcome_intakes_v1 to service_role;
    grant update (channel) on public.outcome_intakes_v1 to service_role, authenticated;
    grant select (user_id) on public.outcome_sandbox_members_v1 to public;
    grant truncate on public.outcome_intakes_v1 to anon;
    grant execute on function public.outcome_intake_v1(text,text) to service_role, public;
  `);
  const repair = await sql(patch);
  await db.exec(repair);
  await checkGrants(db);
  await db.exec(repair);
  await checkGrants(db);
  await db.exec("set role authenticated");
  const replay = await db.query("select public.outcome_intake_v1('invoice','web')->>'result' as status");
  assert.deepEqual(replay.rows, [{status: "replayed"}]);
  await db.exec(`
    reset role;
    create role unrelated_grant;
    grant select (channel) on public.outcome_intakes_v1 to unrelated_grant;
    grant unrelated_grant to service_role;
  `);
  await assert.rejects(db.exec(repair), {code: "42501"});
  await db.exec("rollback");
  await db.exec(`
    revoke select (channel) on public.outcome_intakes_v1 from unrelated_grant;
    grant execute on function public.outcome_intake_v1(text,text) to unrelated_grant;
  `);
  await assert.rejects(db.exec(repair), {code: "42501"});
  await db.exec("rollback");
});
