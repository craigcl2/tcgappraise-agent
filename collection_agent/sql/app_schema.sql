-- Per-user tables for the website. Not for your local `tcg` database: run on the site's database.
-- Needs the tcgplayer catalog schema to exist first. Safe to re-run.

create schema if not exists app;

create table if not exists app.holdings (
    user_id   uuid    not null,
    card_key  text    not null,
    variant   text    not null,
    quantity  integer not null check (quantity > 0),
    primary key (user_id, card_key, variant)
);

create table if not exists app.card_matches (
    user_id      uuid not null,
    card_key     text not null,
    variant      text not null,
    product_id   bigint,
    printing_id  smallint,
    confidence   text not null,
    primary key (user_id, card_key, variant)
);

-- Second lock behind the code's own user filter: a row is visible only to the user named in app.user_id.
-- With no user set, no rows are visible.
alter table app.holdings     enable row level security;
alter table app.card_matches enable row level security;

drop policy if exists own_rows on app.holdings;
create policy own_rows on app.holdings for select
    using (user_id = nullif(current_setting('app.user_id', true), '')::uuid);
drop policy if exists own_rows on app.card_matches;
create policy own_rows on app.card_matches for select
    using (user_id = nullif(current_setting('app.user_id', true), '')::uuid);

-- Role the chat tools use: read-only, and NOT allowed to bypass row-level security.
-- On deploy, give it a login and password.
do $$ begin
    create role app_reader nologin nobypassrls;
exception when duplicate_object then null;
end $$;
grant usage on schema app, tcgplayer to app_reader;
grant select on all tables in schema app, tcgplayer to app_reader;
alter role app_reader set default_transaction_read_only = on;
