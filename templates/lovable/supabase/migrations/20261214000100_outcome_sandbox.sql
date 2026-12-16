-- Disposable Lovable / Supabase sandbox only. Requires Supabase Auth.
-- One transactional migration. No external work, webhooks or live data.
begin;

create table public.outcome_sandbox_members_v1 (
  user_id uuid primary key references auth.users(id) on delete cascade
);

create table public.outcome_intakes_v1 (
  owner_id uuid not null default auth.uid(),
  case_id text not null check (case_id in ('invoice', 'missing')),
  channel text not null check (channel in ('web', 'import')),
  received_at timestamptz not null default statement_timestamp(),
  shipment jsonb generated always as (
    '{"schema_version":"0.1.0","customer_ref":"syn-customer-001","jurisdiction":"GB","port":"GBTIL","deadlines":[],"config_version":"0.1.0"}'::jsonb
    || case when channel = 'web' then '{"source_channel":"web"}'::jsonb
            else '{"source_channel":"import"}'::jsonb end
    || case when case_id = 'invoice' then
          '{"shipment_id":"syn-shipment-001","document_refs":["syn-invoice-001"],"status":"intake","evidence_refs":["syn-evidence-001"]}'::jsonb
       else
          '{"shipment_id":"syn-shipment-002","document_refs":[],"status":"blocked","evidence_refs":["syn-evidence-002"]}'::jsonb
       end
  ) stored,
  primary key (owner_id, case_id)
);

alter table public.outcome_sandbox_members_v1 enable row level security;
alter table public.outcome_intakes_v1 enable row level security;
revoke all on public.outcome_sandbox_members_v1, public.outcome_intakes_v1
  from public, anon, authenticated;

-- Owner enrollment only. No user-editable metadata authorizes a request.
grant select on public.outcome_sandbox_members_v1 to authenticated;
create policy own_membership on public.outcome_sandbox_members_v1 for select to authenticated
  using (user_id = (select auth.uid())
         and (select auth.jwt() -> 'is_anonymous') = 'false'::jsonb);

-- Authenticated roles can submit just the two constrained inputs. A direct
-- table insert must enforce the exact same invariant as the RPC.
grant select, insert (case_id, channel) on public.outcome_intakes_v1 to authenticated;
create policy own_receipts on public.outcome_intakes_v1 for select to authenticated
  using (owner_id = (select auth.uid())
         and exists (select 1 from public.outcome_sandbox_members_v1));
create policy own_submissions on public.outcome_intakes_v1 for insert to authenticated
  with check (owner_id = (select auth.uid())
              and exists (select 1 from public.outcome_sandbox_members_v1));

create function public.outcome_intake_v1(p_case text, p_channel text)
returns jsonb language plpgsql security invoker set search_path = '' as $$
declare
  receipt public.outcome_intakes_v1;
  created boolean;
begin
  if p_case is null or p_case not in ('invoice','missing') or
     p_channel is null or p_channel not in ('web','import') then
    raise exception 'Select a synthetic case and supported channel' using errcode = '22023';
  end if;

  insert into public.outcome_intakes_v1 (case_id, channel) values (p_case, p_channel)
  on conflict (owner_id, case_id) do nothing;
  created := found;

  select * into strict receipt from public.outcome_intakes_v1
    where owner_id = auth.uid() and case_id = p_case;
  if receipt.channel <> p_channel then
    raise exception 'Conflicting intake. Review the original receipt.' using errcode = '23505';
  end if;
  return jsonb_build_object(
    'result', case when created then 'recorded' else 'replayed' end,
    'received_at', receipt.received_at,
    'shipment', receipt.shipment
  );
end;
$$;
revoke all on function public.outcome_intake_v1(text, text) from public, anon, authenticated;
grant execute on function public.outcome_intake_v1(text, text) to authenticated;
-- Some Supabase projects grant service_role broad access on creation.
-- That role bypasses RLS. Remove its direct grants before exposing the tables.
do $$
begin
  if pg_catalog.to_regrole('service_role') is not null then
    revoke all on public.outcome_sandbox_members_v1, public.outcome_intakes_v1
      from service_role;
    revoke all on function public.outcome_intake_v1(text, text) from service_role;
  end if;
end;
$$;
commit;
