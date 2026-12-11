from contextlib import contextmanager
from dataclasses import dataclass, field

from .catalog import Catalog
from .db import connect
from .scope import Scope


@dataclass
class ToolContext:
    conn: object
    catalog: Catalog
    scope: Scope = field(default_factory=Scope.local)

    @classmethod
    def open(cls, url: str | None = None, scope: Scope | None = None) -> "ToolContext":
        conn = connect(url)
        return cls(conn, Catalog.from_connection(conn), scope or Scope.local())

    @contextmanager
    def session(self):
        """For a user scope, tell Postgres who is asking for the length of one transaction.

        Row-level security on the per-user tables reads this setting, so a query that forgets its
        user filter still cannot see another user's rows.
        """
        if self.scope.user_id is None:
            yield
            return
        with self.conn.transaction():
            self.conn.execute("select set_config('app.user_id', %s, true)", (self.scope.user_id,))
            yield
