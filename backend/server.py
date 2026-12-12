"""
Small server between the UI and the database.

  GET  /api/sites?bbox=minLon,minLat,maxLon,maxLat[&types=castles,caves][&limit=5000]
       -> GeoJSON points from `sites` inside the area, optionally only some types
  GET  /api/categories  -> type groups (id, label, color, count)
  POST /api/sql {"query": "..."} -> runs any SQL, returns first 100 rows
  GET  /                -> the UI (ui/index.html)

Run:
  python backend/server.py
Then open http://localhost:8000
Env: DATABASE_URL (default postgresql://castle:castle@localhost:5432/castle_hunter)

Note: /api/sql runs ANY statement (DELETE, DROP...). The server listens on
127.0.0.1 only, so only your own computer can reach it.
"""
import datetime
import decimal
import os
import re
import time
from contextlib import asynccontextmanager
from pathlib import Path

import psycopg
import uvicorn
from fastapi import FastAPI, HTTPException, Query
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

DB_URL = os.getenv("DATABASE_URL", "postgresql://castle:castle@localhost:5432/castle_hunter")
UI_DIR = Path(__file__).resolve().parent.parent / "ui"
SQL_ROW_LIMIT = 100

# Type groups: first matching pattern wins (checked against `type`, case-insensitive).
CATEGORIES = [
    ("aqueducts", "Aqueducts", "#FF99CC", r"aqueduc"),
    ("castles", "Castles & manors", "#FF6600", r"castle|ch[aâ]teau|manoir|manor|donjon|motte"),
    ("caves", "Caves & underground", "#660066",
     r"cave|grotte|cavit|carri|catiche|souterrain|orifice|galerie|cray[eè]re|marni[eè]re|champignon|troglo|tunnel|quarry"),
    ("churches", "Churches & abbeys", "#0066FF",
     r"[eé]glise|church|chapel|abbaye|abbey|prieur|couvent|cath[eé]drale|basilique|monast|temple"),
    ("houses", "Houses & mansions", "#669999", r"maison|house|h[oô]tel|immeuble|ferme|apartment|villa|logis|demeure"),
    ("bridges", "Bridges", "#66CCFF", r"pont|bridge|viaduc"),
    ("forts", "Fortifications & walls", "#CC0000",
     r"fort|rempart|enceinte|city_?wall|city_?gate|porte de ville|bunker|tour|tower|bastion"),
    ("megaliths", "Megaliths", "#8C6D3F", r"dolmen|menhir|megalith|m[eé]galith|cromlech|all[eé]e couverte|tumulus"),
    ("ruins", "Ruins", "#666699", r"ruin|vestige"),
    ("archaeo", "Archaeological sites", "#3F7D3A", r"arch[aeé]+olog|fouille|d[eé]couverte|diagnostic|op[eé]ration"),
]
OTHER = ("other", "Other", "#FFFF99")

CATEGORY_SQL = "CASE " + " ".join(
    f"WHEN coalesce(type, '') ~* '{pattern}' THEN '{cid}'" for cid, _, _, pattern in CATEGORIES
) + f" ELSE '{OTHER[0]}' END"

# Birthday as a year range: the exact start_year if known, else the whole century
# (14th c. = 1301..1400, 8th c. BC = -800..-701). Used by the birthday filter:
# a place matches when its range overlaps [year_from, year_to].
BIRTH_FROM_SQL = """coalesce(start_year, CASE WHEN start_century > 0 THEN (start_century - 1) * 100 + 1
                                           ELSE start_century * 100 END)"""
BIRTH_TO_SQL = """coalesce(start_year, CASE WHEN start_century > 0 THEN start_century * 100
                                         ELSE start_century * 100 + 99 END)"""

_category_counts = None


def refresh_categories(conn, all_rows=False):
    """Store each place's type group in sites.category, so map requests don't re-run
    the patterns on every row (much faster). all_rows=True recomputes everything
    (done at server start, in case the patterns above changed)."""
    conn.execute("ALTER TABLE sites ADD COLUMN IF NOT EXISTS category text")
    conn.execute(f"UPDATE sites SET category = {CATEGORY_SQL}"
                 + ("" if all_rows else " WHERE category IS NULL"))
    conn.execute("CREATE INDEX IF NOT EXISTS sites_category_idx ON sites (category)")
    conn.commit()


@asynccontextmanager
async def lifespan(app):
    with db() as conn:
        refresh_categories(conn, all_rows=True)
    yield


app = FastAPI(title="castle_hunter", lifespan=lifespan)


def db():
    return psycopg.connect(DB_URL)


@app.get("/api/categories")
def categories():
    global _category_counts
    if _category_counts is None:
        with db() as conn:
            refresh_categories(conn)  # rows added since start (load_data.py)
            _category_counts = dict(conn.execute(
                "SELECT category, count(*) FROM sites GROUP BY 1").fetchall())
    return [{"id": cid, "label": label, "color": color, "count": _category_counts.get(cid, 0)}
            for cid, label, color, *_ in CATEGORIES + [OTHER]]


@app.get("/api/sites")
def sites(bbox: str = Query(..., description="minLon,minLat,maxLon,maxLat"),
          types: str = Query("", description="comma-separated category ids; empty = all"),
          year_from: int | None = Query(None, description="birthday from this year (included)"),
          year_to: int | None = Query(None, description="birthday until this year (included)"),
          limit: int = Query(5000, le=20000)):
    """GeoJSON points for the visible area (at most `limit`)."""
    try:
        min_lon, min_lat, max_lon, max_lat = map(float, bbox.split(","))
    except ValueError:
        raise HTTPException(400, "bbox must be minLon,minLat,maxLon,maxLat")
    wanted = [t for t in types.split(",") if t]

    filtered = f"""
        SELECT * FROM (
            SELECT id, source, source_id, name, type, start_century, start_year, end_year,
                   status_today, commune, wikidata_id, geom, coalesce(category, 'other') AS category,
                   {BIRTH_FROM_SQL} AS birth_from, {BIRTH_TO_SQL} AS birth_to
            FROM sites
            WHERE geom && ST_MakeEnvelope(%(w)s, %(s)s, %(e)s, %(n)s, 4326)
        ) s
        WHERE (cardinality(%(types)s::text[]) = 0 OR category = ANY(%(types)s::text[]))
          AND (%(yf)s::int IS NULL OR birth_to >= %(yf)s::int)
          AND (%(yt)s::int IS NULL OR birth_from <= %(yt)s::int)
    """
    params = {"w": min_lon, "s": min_lat, "e": max_lon, "n": max_lat,
              "types": wanted, "yf": year_from, "yt": year_to, "limit": limit + 1}
    point_cols = """id, source, source_id, name, type, start_century, start_year, end_year,
                    status_today, commune, wikidata_id, coalesce(category, 'other') AS category, ST_X(geom) AS lon, ST_Y(geom) AS lat"""

    with db() as conn:
        cur = conn.execute(f"SELECT {point_cols} FROM ({filtered}) f LIMIT %(limit)s", params)
        cols = [d.name for d in cur.description]
        singles = [dict(zip(cols, r)) for r in cur.fetchall()]
    truncated = len(singles) > limit
    singles = singles[:limit]
    features = []
    total = len(singles)

    features += [{
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": [r.pop("lon"), r.pop("lat")]},
        "properties": r,
    } for r in singles]
    return {"type": "FeatureCollection", "features": features, "total": total, "truncated": truncated}


@app.get("/api/sites/{site_id}")
def site(site_id: int):
    with db() as conn:
        row = conn.execute(
            "SELECT row_to_json(s) FROM (SELECT *, ST_AsGeoJSON(geom)::json AS geometry FROM sites WHERE id = %s) s",
            (site_id,)).fetchone()
    if not row:
        raise HTTPException(404, "not found")
    data = row[0]
    data.pop("geom", None)
    return data


class SqlIn(BaseModel):
    query: str


def _json_value(v):
    if v is None or isinstance(v, (str, int, float, bool)):
        return v
    if isinstance(v, decimal.Decimal):
        return float(v)
    if isinstance(v, (datetime.date, datetime.datetime, datetime.time)):
        return v.isoformat()
    if isinstance(v, (dict, list)):
        return v
    return str(v)


HEX_GEOM = re.compile(r"^0[01][0-9A-Fa-f]{16,}$")


def row_coords(conn, columns, rows):
    """[lon, lat] for each result row (or None), so the UI can fly to it.
    Uses, in order: a geometry column, lon/lat columns, or an `id` column (looked up in sites)."""
    low = [c.lower() for c in columns]
    coords = [None] * len(rows)

    # 1. geometry column (hex EWKB) -> point on surface in WGS84
    for ci in range(len(columns)):
        vals = [r[ci] for r in rows]
        if any(isinstance(v, str) and HEX_GEOM.match(v) for v in vals):
            hexes = [v if isinstance(v, str) and HEX_GEOM.match(v) else None for v in vals]
            try:
                pts = conn.execute("""
                    SELECT ST_X(p), ST_Y(p) FROM (
                      SELECT CASE WHEN h IS NULL THEN NULL ELSE ST_Transform(
                          ST_PointOnSurface(ST_SetSRID(h::geometry,
                              coalesce(nullif(ST_SRID(h::geometry), 0), 4326))), 4326) END AS p, n
                      FROM unnest(%s::text[]) WITH ORDINALITY AS t(h, n)) s
                    ORDER BY n""", (hexes,)).fetchall()
                coords = [[x, y] if x is not None else None for x, y in pts]
                if any(coords):
                    return coords
            except psycopg.Error:
                conn.rollback()
            break

    # 2. lon / lat columns
    lon_i = next((low.index(c) for c in ("lon", "lng", "longitude", "x") if c in low), None)
    lat_i = next((low.index(c) for c in ("lat", "latitude", "y") if c in low), None)
    if lon_i is not None and lat_i is not None:
        out = []
        for r in rows:
            try:
                out.append([float(r[lon_i]), float(r[lat_i])])
            except (TypeError, ValueError):
                out.append(None)
        if any(out):
            return out

    # 3. id column -> sites.geom
    if "id" in low:
        ids = []
        for r in rows:
            try:
                ids.append(int(r[low.index("id")]))
            except (TypeError, ValueError):
                ids.append(None)
        found = dict((i, [x, y]) for i, x, y in conn.execute(
            "SELECT id, ST_X(geom), ST_Y(geom) FROM sites WHERE id = ANY(%s) AND geom IS NOT NULL",
            ([i for i in ids if i is not None],)).fetchall())
        return [found.get(i) for i in ids]

    return coords


@app.post("/api/sql")
def run_sql(body: SqlIn):
    """Run any SQL. SELECT -> first 100 rows; other statements -> affected row count."""
    global _category_counts
    t0 = time.perf_counter()
    try:
        with db() as conn:
            conn.execute("SET statement_timeout = '60s'")
            cur = conn.execute(body.query)
            while cur.nextset():  # several statements: show the last one's result
                pass
            if cur.description:  # returns rows
                columns = [d.name for d in cur.description]
                rows = [[_json_value(v) for v in r] for r in cur.fetchmany(SQL_ROW_LIMIT + 1)]
                more = len(rows) > SQL_ROW_LIMIT
                rows = rows[:SQL_ROW_LIMIT]
                result = {"columns": columns, "rows": rows, "more": more}
            else:
                result = {"columns": [], "rows": [], "more": False,
                          "message": cur.statusmessage + (f" ({cur.rowcount} rows)" if cur.rowcount >= 0 else "")}
            conn.commit()  # save the user's changes first
            if result["columns"]:
                try:
                    result["coords"] = row_coords(conn, result["columns"], result["rows"])
                except psycopg.Error:
                    conn.rollback()
                    result["coords"] = [None] * len(result["rows"])
    except psycopg.Error as e:
        raise HTTPException(400, str(e).strip())
    _category_counts = None  # data may have changed
    try:
        with db() as conn:
            # after a change (INSERT/UPDATE...) recompute all groups; after a SELECT only new rows
            refresh_categories(conn, all_rows=not result["columns"])
    except psycopg.Error:
        pass  # e.g. the sites table was dropped
    result["ms"] = round((time.perf_counter() - t0) * 1000)
    return result


# Serve the UI from the same server (no CORS issues).
app.mount("/", StaticFiles(directory=UI_DIR, html=True), name="ui")

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=int(os.getenv("PORT", 8000)))
