-- Apply after the intake migration, including on previously installed sandboxes.
-- Repair only the two intake tables and RPC. Keep unrelated default grants intact.
begin;
revoke all on public.outcome_sandbox_members_v1, public.outcome_intakes_v1
  from public, anon, authenticated;
revoke all on function public.outcome_intake_v1(text, text)
  from public, anon, authenticated;
grant select on public.outcome_sandbox_members_v1 to authenticated;
grant select, insert (case_id, channel) on public.outcome_intakes_v1 to authenticated;
grant execute on function public.outcome_intake_v1(text, text) to authenticated;

do $$
declare
  target regclass;
begin
  if pg_catalog.to_regrole('service_role') is null then
    return;
  end if;

  revoke all on public.outcome_sandbox_members_v1, public.outcome_intakes_v1
    from service_role;
  revoke all on function public.outcome_intake_v1(text, text) from service_role;

  -- Direct revocation cannot cancel grants via other roles. Refuse the
  -- installation instead of changing project-wide memberships or defaults.
  foreach target in array array['public.outcome_sandbox_members_v1'::regclass,
                                'public.outcome_intakes_v1'::regclass] loop
    if pg_catalog.has_table_privilege('service_role', target,
         'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER')
       or pg_catalog.has_any_column_privilege('service_role', target,
         'SELECT, INSERT, UPDATE, REFERENCES') then
      raise exception 'Unexpected service_role intake table access' using errcode = '42501';
    end if;
  end loop;
  if pg_catalog.has_function_privilege('service_role', 'public.outcome_intake_v1(text,text)', 'EXECUTE') then
    raise exception 'Unexpected service_role intake RPC access' using errcode = '42501';
  end if;
end;
$$;
commit;
