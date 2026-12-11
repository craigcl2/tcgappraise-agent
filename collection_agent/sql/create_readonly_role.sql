-- Run once in pgAdmin (Query Tool, connected to database "tcg") as a superuser.
-- Change the password first. Grants read-only access; nothing here modifies data.
create role tcg_agent login password 'CHANGE_ME'
  nosuperuser nocreatedb nocreaterole noinherit;

grant connect on database tcg to tcg_agent;
grant usage on schema tcgplayer, collection to tcg_agent;
grant select on all tables in schema tcgplayer, collection to tcg_agent;
grant execute on all functions in schema collection to tcg_agent;
alter default privileges in schema tcgplayer, collection grant select on tables to tcg_agent;

-- Defense in depth: every session from this role is read-only.
alter role tcg_agent set default_transaction_read_only = on;
-- Trigram search for search_cards (needs a one-time superuser step):
create extension if not exists pg_trgm;

-- NOTE: the tables have row level security enabled with no policies. Table owners and
-- superusers bypass it, but tcg_agent does not, so it would see zero rows. Fix:
alter role tcg_agent bypassrls;   -- needs superuser; still cannot write (no INSERT/UPDATE grants)
