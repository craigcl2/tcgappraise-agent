from dataclasses import dataclass

from .catalog import Catalog
from .db import connect


@dataclass
class ToolContext:
    conn: object
    catalog: Catalog

    @classmethod
    def open(cls, url: str | None = None) -> "ToolContext":
        conn = connect(url)
        return cls(conn, Catalog.from_connection(conn))
