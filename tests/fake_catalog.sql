-- Made-up catalog and holdings for isolation tests. Loaded only into a throwaway database.
create schema tcgplayer;
create table tcgplayer.sets (set_id int primary key, name text, abbreviation text, generation smallint, release_date date);
create table tcgplayer.cards (product_id bigint primary key, set_id int, name text, number text, rarity text);
create table tcgplayer.printings (printing_id smallint primary key, name text);
create table tcgplayer.prices (product_id bigint, printing_id smallint, price_date date, market_price numeric(10,2),
    low_price numeric(10,2), mid_price numeric(10,2), high_price numeric(10,2), direct_low_price numeric(10,2),
    primary key (product_id, printing_id, price_date));
create table tcgplayer.import_runs (price_date date, status text);

insert into tcgplayer.sets values (1, 'Test Set A', 'TSA', 1, '2020-01-01'), (2, 'Test Set B', 'TSB', 2, '2021-01-01');
insert into tcgplayer.cards values (1, 1, 'Alphamon', '1/3', 'Rare'), (2, 1, 'Betamon', '2/3', 'Rare'),
    (3, 1, 'Gammamon', '3/3', 'Rare'), (4, 2, 'Deltamon', '1/1', 'Rare');
insert into tcgplayer.printings values (10, 'Normal');
insert into tcgplayer.prices (product_id, printing_id, price_date, market_price, low_price)
select c, 10, d, p * f, p * f from (values (1, 10), (2, 20), (3, 30), (4, 1000)) v(c, p)
cross join (values (date '2026-01-01', 0.5), (date '2026-02-01', 1.0)) t(d, f);
insert into tcgplayer.import_runs values ('2026-01-01', 'succeeded'), ('2026-02-01', 'succeeded');

-- The local single-user tables, with different data, to prove site users never see them.
create schema collection;
create table collection.holdings (card_key text, variant text, quantity int);
create table collection.card_matches (card_key text, variant text, product_id bigint, printing_id smallint, confidence text);
insert into collection.holdings values ('k1', 'Have', 5);
insert into collection.card_matches values ('k1', 'Have', 3, 10, 'high');
