-- Migration: 010_rls_hardening.sql
-- Description: Defense-in-depth for Supabase. The FastAPI gateway and Theo bot
-- connect with the server-side service_role key (which bypasses RLS), so client
-- roles should have no direct access to application tables.
--
-- - Drops permissive/legacy policies that were misleadingly named as ownership checks.
-- - Enables Row Level Security on every table in schema public.
-- - Revokes all table and sequence privileges from anon and authenticated
--   (and from future default grants in schema public).
--
-- Apply after a backup and verify the bot + Mini App still work (service_role is untouched).
-- Rollback: re-grant table privileges to anon/authenticated only if a browser client
-- is intentionally reintroduced (it is not part of the current architecture).

begin;

-- 1. Remove the permissive policies created by migrations 004, 007, 008.
do $$
declare
    pol record;
begin
    for pol in
        select schemaname, tablename, policyname
        from pg_policies
        where schemaname = 'public'
          and policyname in (
              'Anyone can read active featured verses',
              'Users can access their own saved verses',
              'Users can access likes',
              'Users can read their own saved verses',
              'Service role has full access to user_saved_verses',
              'Anyone can read rank definitions',
              'Service role has full access to rank definitions'
          )
    loop
        execute format('drop policy if exists %I on %I.%I', pol.policyname, pol.schemaname, pol.tablename);
    end loop;
end $$;

-- 2. Lock down every table in schema public.
do $$
declare
    tbl record;
begin
    for tbl in
        select tablename from pg_tables where schemaname = 'public'
    loop
        execute format('alter table public.%I enable row level security', tbl.tablename);
        execute format('revoke all on table public.%I from public, anon, authenticated', tbl.tablename);
    end loop;
end $$;

-- 3. Sequences (serial ids) and future objects should not be exposed either.
revoke all on all sequences in schema public from public, anon, authenticated;
alter default privileges in schema public revoke all on tables from public, anon, authenticated;
alter default privileges in schema public revoke all on sequences from public, anon, authenticated;

commit;
