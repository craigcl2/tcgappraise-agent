"""Whose holdings a tool reads.

Local mode reads the original single-user tables written by the downloader. Site mode reads the per-user
`app` tables for exactly one user. The user id is validated as a UUID and comes from the login session,
never from the model or from tool arguments.

`public` marks a website visitor: they get the topic check and the public chat's rules (see loop.py).
`current_only` withholds price history. It is on for website visitors unless the website asks for history, which
needs the past prices in its database, and off for the local collection.
"""
import uuid
from dataclasses import dataclass


@dataclass(frozen=True)
class Scope:
    holdings: str = "collection.holdings"
    matches: str = "collection.card_matches"
    user_id: str | None = None
    current_only: bool = False
    public: bool = False

    @classmethod
    def local(cls) -> "Scope":
        return cls()

    @classmethod
    def for_user(cls, user_id, history: bool = False) -> "Scope":
        uid = str(uuid.UUID(str(user_id)))                      # ValueError if not a UUID
        return cls("app.holdings", "app.card_matches", uid, current_only=not history, public=True)

    def owned_sql(self) -> str:
        """Subquery with one row per holdings row: card_key, variant, quantity, product_id, printing_id, confidence."""
        join_user = " and m.user_id = h.user_id" if self.user_id else ""
        where = f" where h.user_id = '{self.user_id}'::uuid" if self.user_id else ""
        return ("(select h.card_key, h.variant, h.quantity, m.product_id, m.printing_id, m.confidence "
                f"from {self.holdings} h left join {self.matches} m "
                f"on m.card_key = h.card_key and m.variant = h.variant{join_user}{where})")
