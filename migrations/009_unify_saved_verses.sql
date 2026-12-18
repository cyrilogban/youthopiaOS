-- Migration: 009_unify_saved_verses.sql
-- Description: Canonical saved verses for Theo (bot + Mini App), keyed by
-- users.id (UUID) instead of mixing Telegram IDs and user UUIDs across two tables.
--
-- - Rekeys Mini App rows in saved_verses from telegram_id (BIGINT) to users.id (UUID).
-- - Merges legacy bot rows from user_saved_verses (bot_name='theo') into saved_verses.
-- - Keeps the legacy user_saved_verses table in place (no data destroyed) but freezes it:
--   application code now reads/writes only saved_verses.
--
-- Run inside Supabase SQL editor or psql. Take a backup first.

begin;

-- 1. Add the canonical UUID user column (nullable during backfill).
alter table public.saved_verses
    add column if not exists user_uuid uuid references public.users(id) on delete cascade;

-- 2. Backfill old Mini App rows (previous user_id column stored telegram_id).
update public.saved_verses s
set user_uuid = ta.user_id
from public.telegram_accounts ta
where ta.telegram_id = s.user_id
  and s.user_uuid is null;

-- 3. Merge bot-saved rows from legacy user_saved_verses (Theo-only rows).
do $$
begin
    if to_regclass('public.user_saved_verses') is not null then
        insert into public.saved_verses (user_uuid, verse_reference, verse_text, translation, saved_at)
        select usv.user_id, usv.reference, '', 'KJV', usv.saved_at
        from public.user_saved_verses usv
        where usv.bot_name = 'theo'
          and not exists (
              select 1
              from public.saved_verses s
              where s.user_uuid = usv.user_id
                and lower(s.verse_reference) = lower(usv.reference)
          );
    end if;
end $$;

-- 4. Abort rather than silently losing rows that cannot be mapped.
do $$
begin
    if exists (select 1 from public.saved_verses where user_uuid is null) then
        raise exception 'saved_verses contains rows without a matching users.id; resolve them before migrating';
    end if;
end $$;

-- 5. De-duplicate per (user_uuid, case-insensitive verse_reference), preferring
--    rows that have verse text, then the most recent save.
delete from public.saved_verses s
using (
    select id,
           row_number() over (
               partition by user_uuid, lower(verse_reference)
               order by (coalesce(verse_text, '') <> '') desc, saved_at desc nulls last, id
           ) as rn
    from public.saved_verses
) ranked
where s.id = ranked.id
  and ranked.rn > 1;

-- 6. Replace the old BIGINT user_id column with the canonical UUID column.
alter table public.saved_verses drop constraint if exists saved_verses_user_id_fkey;
alter table public.saved_verses drop column user_id;
alter table public.saved_verses rename column user_uuid to user_id;
alter table public.saved_verses alter column user_id set not null;

-- 7. Uniqueness required for idempotent upserts from bot + Mini App.
alter table public.saved_verses drop constraint if exists saved_verses_user_reference_key;
alter table public.saved_verses
    add constraint saved_verses_user_reference_key unique (user_id, verse_reference);

commit;
