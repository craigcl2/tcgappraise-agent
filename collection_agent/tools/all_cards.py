"""Questions about every card in the catalog, not just the ones someone owns. Read-only.

Code cards (the slips for the online game) are in the catalog but nobody means them by "Pokemon cards",
so both tools leave them out.
"""
from .collection import generation_label
from .db import money, resolve_date
from .lookup import RELEASED, resolve_set
from .normalize import compact

NOT_A_CARD = "Code Card"


def _filters(ctx, set=None, generation=None, rarity=None, name=None):
    """(sql condition, parameters, description, error) for the filters both tools share."""
    where, args, about = ["c.rarity is distinct from %s"], [NOT_A_CARD], {}
    if set:
        ids, cands = resolve_set(ctx.catalog, set)
        if not ids:
            return None, None, None, {"error": f"Unknown set '{set}'.", "did_you_mean": cands}
        where.append("c.set_id = any(%s)")
        args.append(ids)
        about["set"] = [ctx.catalog.set_names[i] for i in ids]
    if generation is not None:
        where.append("s.generation = %s")
        args.append(generation)
        about["generation"] = generation
    if rarity:
        known = sorted({c.rarity for c in ctx.catalog.cards if c.rarity and c.rarity not in (NOT_A_CARD, "None")})
        match = [r for r in known if compact(r) == compact(rarity)]
        if not match:
            return None, None, None, {"error": f"Unknown rarity '{rarity}'.", "rarities": known}
        where.append("c.rarity = %s")
        args.append(match[0])
        about["rarity"] = match[0]
    if name:
        where.append("strpos(lower(c.name), lower(%s)) > 0")
        args.append(name.strip())
        about["name_contains"] = name.strip()
    return " and ".join(where), args, about, None


def rank_all_cards(ctx, direction: str = "highest", limit: int = 10, set: str | None = None,
                   generation: int | None = None, rarity: str | None = None, name: str | None = None) -> dict:
    """All cards ranked by current market price, each at its dearest (or cheapest) printing."""
    if direction not in ("highest", "lowest"):
        return {"error": "direction must be 'highest' or 'lowest'."}
    where, args, about, err = _filters(ctx, set, generation, rarity, name)
    if err:
        return err
    limit = min(max(int(limit), 1), 25)
    d, _ = resolve_date(ctx.conn, None)
    order = "desc" if direction == "highest" else "asc"
    rows = ctx.conn.execute(
        "select product_id, card, number, rarity, set_name, printing, price, count(price) over (), count(*) over () from ("
        "  select distinct on (c.product_id) c.product_id, c.name as card, c.number, c.rarity, s.name as set_name, "
        "         pr.name as printing, p.market_price as price "
        "  from tcgplayer.cards c join tcgplayer.sets s using (set_id) "
        "  left join tcgplayer.prices p on p.product_id = c.product_id and p.price_date = %s and p.market_price is not null "
        f"  left join tcgplayer.printings pr using (printing_id) where {where} "
        f"  order by c.product_id, p.market_price {order}) x "
        f"order by price {order} nulls last, product_id limit %s", (d, *args, limit)).fetchall()
    if not rows:
        return {"error": "No cards match those filters.", "filters": about}
    ranked = [r for r in rows if r[6] is not None]
    out = {"as_of": str(d), "direction": direction, "filters": about or "all cards",
           "cards": [{"rank": i, "product_id": r[0], "name": r[1], "number": r[2], "rarity": r[3], "set": r[4],
                      "printing": r[5], "price_usd": money(r[6])} for i, r in enumerate(ranked, 1)],
           "cards_ranked": rows[0][7], "cards_without_a_market_price": rows[0][8] - rows[0][7],
           "note": "TCGplayer market prices, which come from recent sales. Cards that rarely sell have none, so they can't be ranked."}
    if direction == "highest":
        # The 1st Edition Charizard and its like: nobody expects them to be missing, so name them.
        unranked = ctx.conn.execute(
            "select c.name, c.number, s.name, pr.name, p.low_price from tcgplayer.prices p "
            "join tcgplayer.cards c using (product_id) join tcgplayer.sets s using (set_id) "
            "join tcgplayer.printings pr using (printing_id) "
            f"where p.price_date = %s and p.market_price is null and p.low_price > %s and {where} "
            "order by p.low_price desc, c.product_id limit 3", (d, ranked[-1][6] if ranked else 0, *args)).fetchall()
        if unranked:
            out["too_rarely_sold_to_rank"] = [
                {"name": r[0], "number": r[1], "set": r[2], "printing": r[3], "cheapest_listing_usd": money(r[4])} for r in unranked]
            out["note"] += (" After the ranked cards, mention the ones in too_rarely_sold_to_rank: they may be worth more, but "
                            "cheapest_listing_usd is only what a seller is asking, not a sale.")
    return out


def count_cards(ctx, generation: int | None = None, rarity: str | None = None, name: str | None = None,
                by_generation: bool = False) -> dict:
    """How many cards, and in how many sets; with by_generation, also the cards in each generation."""
    where, args, about, err = _filters(ctx, None, generation, rarity, name)
    if err:
        return err
    cards, in_sets = ctx.conn.execute(
        "select count(*), count(distinct c.set_id) from tcgplayer.cards c join tcgplayer.sets s using (set_id) "
        f"where {where}", args).fetchone()
    out = {"filters": about or "all cards", "cards": cards}
    if by_generation and generation is None:
        rows = ctx.conn.execute("select s.generation, count(*) from tcgplayer.cards c join tcgplayer.sets s using (set_id) "
                                f"where {where} and s.generation is not null group by 1 order by 1", args).fetchall()
        out["by_generation"] = [{"generation": g, "label": generation_label(g), "cards": n} for g, n in rows]
    if name or rarity:
        out["found_in_sets"] = in_sets
    else:
        sets, upcoming = ctx.conn.execute(
            f"select count(*), count(*) filter (where not {RELEASED}) from tcgplayer.sets s "
            "where (%s::int is null or generation = %s)", (generation, generation)).fetchone()
        out.update(sets=sets - upcoming, upcoming_sets_not_counted=upcoming)
    out["note"] = ("English cards listed on TCGplayer. Versions sold separately, such as stamped promos and error cards, "
                   "count separately. Online-game code cards are left out.")
    return out
