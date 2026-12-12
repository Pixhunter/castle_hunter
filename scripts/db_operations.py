"""
Database operations for the `sites` table (schema: db/sites_schema.yaml).

  create_table()  create `sites` if it does not exist (+ needed extensions)
  cleanup()       delete places we don't want (charcoal piles, memorials, plain buildings...)
  drop_data()     delete all rows from `sites`
  drop_table()    drop `sites` completely

Running this file only creates the table:
  python scripts/db_operations.py

Env: DATABASE_URL (default postgresql://castle:castle@localhost:5432/castle_hunter)
"""
import os
from pathlib import Path

import psycopg
import yaml

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = yaml.safe_load(open(ROOT / "db" / "sites_schema.yaml", encoding="utf-8"))
TABLE = SCHEMA["table"]
DB_URL = os.getenv("DATABASE_URL", "postgresql://castle:castle@localhost:5432/castle_hunter")


def connect():
    return psycopg.connect(DB_URL)


def create_table():
    cols = ",\n  ".join(f'"{c["name"]}" {c["type"]}' for c in SCHEMA["columns"])
    with connect() as conn:
        conn.execute("CREATE EXTENSION IF NOT EXISTS postgis")
        conn.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")   # fuzzy name matching
        conn.execute("CREATE EXTENSION IF NOT EXISTS unaccent")  # "Château" = "chateau"
        conn.execute(f"CREATE TABLE IF NOT EXISTS {TABLE} (\n  {cols}\n)")
        conn.execute(f"CREATE UNIQUE INDEX IF NOT EXISTS {TABLE}_source_uid ON {TABLE} (source, source_id)")
        conn.execute(f"CREATE INDEX IF NOT EXISTS {TABLE}_geom_idx ON {TABLE} USING gist (geom)")
        conn.execute(f"CREATE INDEX IF NOT EXISTS {TABLE}_century_idx ON {TABLE} (start_century)")
        conn.execute(f"CREATE INDEX IF NOT EXISTS {TABLE}_merimee_idx ON {TABLE} (merimee_ref)")
        conn.execute(f"CREATE INDEX IF NOT EXISTS {TABLE}_wikidata_idx ON {TABLE} (wikidata_id)")
    print(f"table {TABLE} ready")


# Types matched by other groups on the map; memorials matching these are kept.
_OTHER_GROUPS = (
    "castle|ch[aâ]teau|manoir|manor|donjon|motte|cave|grotte|cavit|carri|catiche|souterrain|orifice|galerie|"
    "cray[eè]re|marni[eè]re|champignon|troglo|tunnel|quarry|[eé]glise|church|chapel|abbaye|abbey|prieur|couvent|"
    "cath[eé]drale|basilique|monast|temple|maison|house|h[oô]tel|immeuble|ferme|apartment|villa|logis|demeure|"
    "pont|bridge|aqueduc|aqueduct|viaduc|fort|rempart|enceinte|city_?wall|city_?gate|porte de ville|bunker|tour|"
    "tower|bastion|dolmen|menhir|megalith|m[eé]galith|cromlech|all[eé]e couverte|tumulus|ruin|vestige|"
    "arch[aeé]+olog|fouille|d[eé]couverte|diagnostic|op[eé]ration"
)

CLEANUP_STEPS = [
    ("charcoal piles", "type = 'charcoal_pile'"),
    ("memorials & crosses",
     "coalesce(type,'') ~* 'memorial|monument|croix|cross|calvaire|tomb|st[eè]le|wayside' "
     f"AND coalesce(type,'') !~* '{_OTHER_GROUPS}'"),
    ("apartments", "type = 'apartments'"),
    ("plain houses (maison)", "type = 'maison'"),
    ("rows with no info",
     "name IS NULL AND (type IS NULL OR type IN ('yes', '')) AND history IS NULL "
     "AND start_century IS NULL AND start_year IS NULL"),
    ("plain hôtels", "lower(type) IN ('hôtel', 'hotel', 'hotels')"),
    ("plain buildings",
     "lower(type) IN ('immeuble', 'building', 'buildings', 'yes', 'house', 'residential', "
     "'commercial', 'industrial', 'retail', 'office', 'detached', 'terrace')"),
]


def cleanup():
    """Delete places we don't want. Run after loading, before merging duplicates."""
    with connect() as conn:
        for label, where in CLEANUP_STEPS:
            n = conn.execute(f"DELETE FROM {TABLE} WHERE {where}").rowcount
            print(f"  removed {n:>6}  {label}")
        left = conn.execute(f"SELECT count(*) FROM {TABLE}").fetchone()[0]
    print(f"cleanup done, {left} rows left")


def drop_data():
    with connect() as conn:
        conn.execute(f"TRUNCATE {TABLE} RESTART IDENTITY")
    print(f"all rows deleted from {TABLE}")


def drop_table():
    with connect() as conn:
        conn.execute(f"DROP TABLE IF EXISTS {TABLE}")
    print(f"table {TABLE} dropped")


if __name__ == "__main__":
    create_table()
