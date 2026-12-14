-- Optional, isolated Supabase sandbox. Never ingest raw messages or provider data.
-- No Realtime publication, credentials, members or accounts are created.
begin;

create schema outcome_live_private;
revoke all on schema outcome_live_private from public, anon, authenticated, service_role;
grant usage on schema outcome_live_private to service_role;

create table public.outcome_live_readers_v1 (
  user_id uuid primary key references auth.users(id) on delete cascade
);
create table public.outcome_live_events_v1 (
  id text collate "C" primary key,
  at_utc text collate "C" not null,
  event jsonb not null,
  check (event ->> 'id' is not distinct from id and event ->> 'at' is not distinct from at_utc)
);
create index outcome_live_order_v1 on public.outcome_live_events_v1 (at_utc, id);

-- Deny direct writes including service_role, which may bypass RLS. Remove
-- implicit project grants before adding the only allowed read path.
revoke all on public.outcome_live_readers_v1, public.outcome_live_events_v1
  from public, anon, authenticated, service_role;
alter table public.outcome_live_readers_v1 enable row level security;
alter table public.outcome_live_events_v1 enable row level security;
grant select on public.outcome_live_readers_v1, public.outcome_live_events_v1
  to authenticated;
create policy read_own_membership on public.outcome_live_readers_v1
  for select to authenticated using (
    user_id = (select auth.uid()) and
    (select auth.jwt() -> 'is_anonymous') = 'false'::jsonb
  );
create policy read_activity on public.outcome_live_events_v1
  for select to authenticated using (
    exists (select 1 from public.outcome_live_readers_v1)
  );

-- Guard against accidental modification even in the migration console.
create function outcome_live_private.deny_changes() returns trigger
language plpgsql security invoker set search_path = '' as $$
begin
  raise exception 'Activity is append-only' using errcode = '42501';
end;
$$;
revoke all on function outcome_live_private.deny_changes()
  from public, anon, authenticated, service_role;
create trigger immutable_activity before update or delete or truncate
  on public.outcome_live_events_v1 for each statement
  execute function outcome_live_private.deny_changes();

-- Secondary checks on an already sanitized, approved v0.1.0 event. The
-- server sets origin from the trusted producer, never from an agent message.
create function outcome_live_private.valid_event(e jsonb, origin text)
returns boolean language plpgsql security invoker set search_path = '' as $$
declare
  actors constant text[] := array['principal','historical','lovable','adapters','exchange',
    'contracts','customs','live-ui','live-events','live-store','github','maintainer','implementation'];
  fields constant text[] := array['version','id','at','actor','kind','task','source','summary'];
  slug constant text := '^[a-zA-Z0-9][a-zA-Z0-9._-]{0,79}$';
  leak constant text := '@|https?://|www\.|[<>[:cntrl:]]|gh[pousr]_|github_pat_|sk_(test|live)_|whsec_|xox[baprs]-|AKIA[A-Z0-9]{16}|-----BEGIN|Bearer\s+|(password|api[_ -]?key|token|secret)\s*[:=]|(\+|00)[0-9][ 0-9-]{8,}[0-9]|(\m[0-9]{1,3}\.){3}[0-9]{1,3}\M';
  link constant text := '^https://github\.com/tokunboelegbe/outcome-os/((issues|pull)/[1-9][0-9]{0,18}(#issuecomment-[1-9][0-9]{0,18})?|commit/[0-9a-f]{40}|actions/runs/[1-9][0-9]{0,18}(/attempts/[1-9][0-9]{0,8})?|releases/tag/(historical-data-preparation-)?v?[0-9]{1,8}\.[0-9]{1,8}\.[0-9]{1,8}(-(alpha|beta|rc|preview)(\.?[0-9]{1,8})?)?)$';
  deps jsonb := e->'depends_on';
  refs jsonb := e->'evidence';
  item jsonb;
  field text;
begin
  if e is null or origin is null or origin not in ('collector','reviewed')
     or jsonb_typeof(e) <> 'object' or octet_length(e::text) > 32768 then
    return false;
  end if;
  if not (e ?& (fields || array['depends_on','to','evidence']))
     or (e - (fields || array['depends_on','to','evidence'])) <> '{}'::jsonb
     or jsonb_typeof(deps) <> 'array' or jsonb_typeof(refs) <> 'array' then
    return false;
  end if;
  foreach field in array fields loop
    if jsonb_typeof(e->field) <> 'string' then return false; end if;
  end loop;
  if e->>'version' <> '0.1.0' or not (e->>'actor' = any(actors))
     or (e->'to' <> 'null'::jsonb and not (e->>'to' = any(actors)))
     or e->>'kind' not in ('claim','research','execution','collaboration','handoff',
       'test','failure','correction','intervention','blocker','outcome','release')
     or e->>'source' not in ('verified','agent-reported','reconstructed')
     or (e->>'id') collate "C" !~ slug or (e->>'task') collate "C" !~ slug
     or (e->>'at') !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}T([01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9]Z$'
     or btrim(e->>'summary') = '' or char_length(e->>'summary') > 180
     or (e->>'summary') ~ U&'[\007F-\009F\00A0\2000-\200F\2028-\202F\2060-\206F\FEFF]'
     -- A complete collector commit ID can contain long runs of decimal digits.
     -- Match core.activity without extending the exception to other fields.
     or ((e->>'id') ~* leak and not (
       origin = 'collector' and e->>'source' = 'verified'
       and (e->>'id') collate "C" ~ '^gh-commit-[a-f0-9]{40}$'
     ))
     or (e->>'task') ~* leak or (e->>'summary') ~* leak then
    return false;
  end if;
  perform left(e->>'at',10)::date;
  if jsonb_array_length(deps) > 64 or jsonb_array_length(refs) > 16
     or (select count(distinct value) from jsonb_array_elements(deps)) <> jsonb_array_length(deps)
     or (select count(distinct value) from jsonb_array_elements(refs)) <> jsonb_array_length(refs)
     or (e->>'source' <> 'agent-reported' and jsonb_array_length(refs) = 0) then
    return false;
  end if;
  for item in select value from jsonb_array_elements(deps) loop
    if jsonb_typeof(item) <> 'string' or (item #>> '{}') collate "C" !~ slug
       or (item #>> '{}') ~* leak or item = e->'task' then return false; end if;
  end loop;
  for item in select value from jsonb_array_elements(refs) loop
    if jsonb_typeof(item) <> 'string' or (item #>> '{}') collate "C" !~ link then
      return false;
    end if;
  end loop;
  if e->>'source' = 'verified' then
    return origin = 'collector' and e->>'actor' = 'github' and e->>'id' like 'gh-%'
       and e->'to' = 'null'::jsonb and deps = '[]'::jsonb and jsonb_array_length(refs) = 1;
  end if;
  return origin = 'reviewed' and e->>'id' not like 'gh-%';
exception when invalid_datetime_format or datetime_field_overflow then
  return false;
end;
$$;
revoke all on function outcome_live_private.valid_event(jsonb, text)
  from public, anon, authenticated, service_role;

-- Only this function runs as the isolated migration owner. No dynamic SQL.
create function outcome_live_private.append_event(e jsonb, origin text)
returns text language plpgsql security definer set search_path = '' as $$
begin
  if outcome_live_private.valid_event(e, origin) is not true then
    raise exception 'Rejected activity' using errcode = '22023';
  end if;
  insert into public.outcome_live_events_v1 (id, at_utc, event)
    values (e->>'id', e->>'at', e)
    on conflict (id) do nothing;
  if found then return 'recorded'; end if;
  if exists (select 1 from public.outcome_live_events_v1 where id=e->>'id' and event=e) then
    return 'replayed';
  end if;
  raise exception 'Conflicting activity ID' using errcode = '23505';
end;
$$;
revoke all on function outcome_live_private.append_event(jsonb, text)
  from public, anon, authenticated, service_role;
grant execute on function outcome_live_private.append_event(jsonb, text) to service_role;

create function public.outcome_live_append_v1(p_event jsonb, p_origin text)
returns text language sql security invoker set search_path = '' as $$
  select outcome_live_private.append_event(p_event, p_origin);
$$;
revoke all on function public.outcome_live_append_v1(jsonb, text)
  from public, anon, authenticated, service_role;
grant execute on function public.outcome_live_append_v1(jsonb, text) to service_role;
commit;
