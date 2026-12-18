create or replace function public.is_atelier_owner_admin()
returns boolean
language sql
stable
security invoker
set search_path = ''
as $function$
  select (select auth.uid()) = '9edafb88-2507-4a83-847e-9bae0b027dc6'::uuid;
$function$;

revoke all on function public.is_atelier_owner_admin() from public;
grant execute on function public.is_atelier_owner_admin() to authenticated;

do $block$
declare
  p record;
  old_expr text := '(((( SELECT auth.jwt() AS jwt) -> ''app_metadata''::text) ->> ''role''::text) = ''admin''::text)';
  new_qual text;
  new_check text;
  stmt text;
begin
  for p in
    select schemaname, tablename, policyname, qual, with_check
    from pg_policies
    where coalesce(qual, '') like '%app_metadata%'
       or coalesce(with_check, '') like '%app_metadata%'
  loop
    new_qual := case when p.qual is null then null else replace(p.qual, old_expr, '(public.is_atelier_owner_admin())') end;
    new_check := case when p.with_check is null then null else replace(p.with_check, old_expr, '(public.is_atelier_owner_admin())') end;
    stmt := format('alter policy %I on %I.%I', p.policyname, p.schemaname, p.tablename);
    if new_qual is not null then stmt := stmt || format(' using (%s)', new_qual); end if;
    if new_check is not null then stmt := stmt || format(' with check (%s)', new_check); end if;
    execute stmt;
  end loop;
end;
$block$;

create or replace function public.protect_profile_admin_fields()
returns trigger
language plpgsql
security definer
set search_path = 'public'
as $function$
begin
  if auth.uid() is not null and not public.is_atelier_owner_admin() then
    new.is_admin := old.is_admin;
  end if;
  return new;
end;
$function$;
