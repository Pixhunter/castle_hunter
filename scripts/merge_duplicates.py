"""
Merge duplicate places in `sites` (the same place loaded from several sources).

Two rows are the same place when they have:
  1. the same Mérimée ID (merimee_ref), or
  2. the same Wikidata ID (wikidata_id), or
  3. the same name after cleaning (no accents/case/punctuation) and are within 300 m, or
  4. very similar names (similarity > 0.7, same numbers) and are within 100 m.
Rules 1-2 skip IDs shared by more than 4 rows (an ensemble, not one place).
Rules 3-4 only pair rows from DIFFERENT sources and skip generic names
used more than 20 times ("Château", "Église", "Immeuble"...).
Groups bigger than 4 rows are skipped (usually a chain of neighbours).
Chains are followed: if A = B and B = C, all three become one place.

Each group becomes ONE row:
  - every empty field is filled from any row of the group
  - name:    the longest one ("Château de Fresné" over "Château")
  - type:    the simplest (shortest) one, e.g. "château" over "castle:stately"
  - source:  all sources joined, e.g. "merimee / osm / wikidata" (same for source_id, source_file)
  - history: the longest text
  - status:  a specific one ("ruins", "destroyed"...) wins over "existing"
  - geom:    OSM point first (most precise), then Wikidata, then the others
The other rows of the group are deleted.

Usage:
  python scripts/merge_duplicates.py            # merge
  python scripts/merge_duplicates.py --dry-run  # only show what would be merged

Run it again after load_data.py: newly loaded rows are not merged yet.
"""
import sys

from db_operations import TABLE, connect

# Which source wins when two rows both have a value (first = best).
FIELD_PRIORITY = ["merimee", "wikidata", "osm", "paris_archeo", "cavites", "cavites_shp"]
GEOM_PRIORITY = ["osm", "wikidata", "merimee", "paris_archeo", "cavites", "cavites_shp"]

NAME_DISTANCE_M = 300
FUZZY_DISTANCE_M = 100
FUZZY_SIMILARITY = 0.7
MIN_NAME_KEY = 6         # ignore very short names like "Croix" for name matching
MAX_SHARED_ID = 4        # an ID on more rows is a group/ensemble (e.g. all Guimard metro entrances) -> skip
MAX_GROUP = 4            # bigger groups are left alone
GENERIC_NAME_COUNT = 20  # a name used more than this many times is generic ("Château") -> not matched by name

FIELDS = ["name", "type", "start_century", "start_year", "other_centuries", "end_year",
          "status_today", "history", "commune", "insee", "merimee_ref", "wikidata_id", "author"]

NAME_KEY = "regexp_replace(lower(unaccent(name)), '[^a-z0-9]', '', 'g')"


def find_pairs(conn):
    """Return a list of (id, id) pairs that are the same place."""
    pairs = []

    for col in ("merimee_ref", "wikidata_id"):
        for (ids,) in conn.execute(f"""
                SELECT array_agg(id) FROM {TABLE}
                WHERE {col} IS NOT NULL GROUP BY {col}
                HAVING count(*) BETWEEN 2 AND {MAX_SHARED_ID}"""):
            pairs += [(ids[0], i) for i in ids[1:]]
        print(f"  same {col}: {len(pairs)} pairs so far")

    # Name rules: only between DIFFERENT sources (rows of one source are different places),
    # and never for generic names used many times ("Château", "Immeuble", "Église"...).
    conn.execute(f"""
        CREATE TEMP TABLE _n AS
        SELECT id, geom, name, split_part(source, ' / ', 1) AS src, {NAME_KEY} AS k
        FROM {TABLE} WHERE name IS NOT NULL AND geom IS NOT NULL""")
    conn.execute(f"""
        DELETE FROM _n WHERE length(k) < {MIN_NAME_KEY}
           OR k IN (SELECT k FROM _n GROUP BY k HAVING count(*) > {GENERIC_NAME_COUNT})""")
    conn.execute("CREATE INDEX ON _n USING gist (geom)")
    conn.execute("CREATE INDEX ON _n (k)")
    conn.execute("ANALYZE _n")

    pairs += conn.execute(f"""
        SELECT a.id, b.id FROM _n a
        JOIN _n b ON a.k = b.k AND a.id < b.id AND a.src <> b.src
        WHERE ST_DWithin(a.geom::geography, b.geom::geography, {NAME_DISTANCE_M})""").fetchall()
    print(f"  same name within {NAME_DISTANCE_M} m: {len(pairs)} pairs so far")

    pairs += conn.execute(f"""
        SELECT a.id, b.id FROM _n a
        JOIN _n b ON a.id < b.id AND a.src <> b.src
         AND b.geom && ST_Expand(a.geom, 0.002)
         AND ST_DWithin(a.geom::geography, b.geom::geography, {FUZZY_DISTANCE_M})
        WHERE similarity(unaccent(a.name), unaccent(b.name)) > {FUZZY_SIMILARITY}
          -- "12, place Dauphine" is not "13, place Dauphine": numbers must match
          AND regexp_replace(a.name, '[^0-9]', '', 'g') = regexp_replace(b.name, '[^0-9]', '', 'g')""").fetchall()
    print(f"  similar name within {FUZZY_DISTANCE_M} m: {len(pairs)} pairs total")
    return pairs


def groups_from_pairs(pairs):
    """Union-find: join chains of pairs into groups of ids."""
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b in pairs:
        parent[find(a)] = find(b)
    groups = {}
    for x in list(parent):
        groups.setdefault(find(x), []).append(x)
    return [g for g in groups.values() if len(g) > 1]


def safe_groups(groups):
    """Skip groups that are too big: they are usually chains of neighbours, not one place."""
    ok = [g for g in groups if len(g) <= MAX_GROUP]
    skipped = len(groups) - len(ok)
    if skipped:
        print(f"  skipped {skipped} groups with more than {MAX_GROUP} rows (check them by hand)")
    return ok


def rank(source, order):
    """Position of a (possibly already merged) source in a priority list."""
    first = source.split(" / ")[0]
    return order.index(first) if first in order else len(order)


def merge_group(rows):
    """rows: list of dicts (one per row). Returns (keeper_id, merged values)."""
    rows = sorted(rows, key=lambda r: rank(r["source"], FIELD_PRIORITY))
    keeper = rows[0]
    out = {}

    for f in FIELDS:
        vals = [r[f] for r in rows if r[f] not in (None, "")]
        out[f] = vals[0] if vals else None

    types = [r["type"] for r in rows if r["type"] and r["type"].lower() != "yes"]
    out["type"] = min(types, key=len) if types else None

    names = [r["name"] for r in rows if r["name"]]
    out["name"] = max(names, key=len) if names else None

    histories = [r["history"] for r in rows if r["history"]]
    out["history"] = max(histories, key=len) if histories else None

    statuses = [r["status_today"] for r in rows if r["status_today"]]
    specific = [s for s in statuses if s != "existing"]
    out["status_today"] = specific[0] if specific else (statuses[0] if statuses else None)

    # keep year and century consistent: take both from the row that has the year
    with_year = next((r for r in rows if r["start_year"] is not None), None)
    if with_year:
        out["start_century"] = with_year["start_century"] or out["start_century"]

    def joined(field):
        seen = []
        for r in rows:
            for part in (r[field] or "").split(" / "):
                if part and part not in seen:
                    seen.append(part)
        return " / ".join(seen) or None

    out["source"] = joined("source")
    out["source_id"] = joined("source_id")
    out["source_file"] = joined("source_file")

    geo_rows = sorted((r for r in rows if r["has_geom"]), key=lambda r: rank(r["source"], GEOM_PRIORITY))
    out["geom_from"] = geo_rows[0]["id"] if geo_rows else keeper["id"]
    return keeper["id"], out


def main(dry=False):
    with connect() as conn:
        conn.execute("CREATE EXTENSION IF NOT EXISTS unaccent")
        conn.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
        print("finding duplicates…")
        groups = safe_groups(groups_from_pairs(find_pairs(conn)))
        ids = [i for g in groups for i in g]
        print(f"{len(groups)} groups, {len(ids)} rows -> {len(groups)} rows")
        if not groups:
            return

        cols = ["id", "source", "source_id", "source_file"] + FIELDS
        cur = conn.execute(
            f"SELECT {', '.join(cols)}, geom IS NOT NULL AS has_geom FROM {TABLE} WHERE id = ANY(%s)", (ids,))
        names = [d.name for d in cur.description]
        by_id = {r[0]: dict(zip(names, r)) for r in cur.fetchall()}

        merged = [merge_group([by_id[i] for i in g]) for g in groups]

        if dry:
            for (kid, m), g in list(zip(merged, groups))[:20]:
                print(f"  {m['source']:<30} {m['type'] or '':<20} {m['name']}  <- ids {sorted(g)}")
            print("(dry run, nothing changed)")
            return

        set_cols = FIELDS + ["source", "source_id", "source_file"]
        # 1. merged values into a temp table
        conn.execute(f"""CREATE TEMP TABLE _merge (keeper bigint, geom_from bigint,
                         {', '.join(f'{c} text' for c in set_cols)})""")
        with conn.cursor().copy(f"COPY _merge (keeper, geom_from, {', '.join(set_cols)}) FROM STDIN") as cp:
            for kid, m in merged:
                cp.write_row([kid, m["geom_from"]] + [m[c] for c in set_cols])
        # 2. update the kept rows (text -> each column's own type)
        types = dict(conn.execute(
            "SELECT column_name, format_type(atttypid, atttypmod) FROM information_schema.columns c "
            "JOIN pg_attribute a ON a.attrelid = %s::regclass AND a.attname = c.column_name "
            "WHERE c.table_name = %s", (TABLE, TABLE)).fetchall())
        assign = ", ".join(f"{c} = m.{c}::{types[c]}" for c in set_cols)
        conn.execute(f"""
            UPDATE {TABLE} s SET {assign}, geom = g.geom
            FROM _merge m JOIN {TABLE} g ON g.id = m.geom_from
            WHERE s.id = m.keeper""")
        # 3. delete the other rows of each group
        keepers = {kid for kid, _ in merged}
        drop = [i for i in ids if i not in keepers]
        conn.execute(f"DELETE FROM {TABLE} WHERE id = ANY(%s)", (drop,))
        conn.commit()
        total = conn.execute(f"SELECT count(*) FROM {TABLE}").fetchone()[0]
        print(f"merged. {TABLE} now has {total} rows")


if __name__ == "__main__":
    main(dry="--dry-run" in sys.argv)
