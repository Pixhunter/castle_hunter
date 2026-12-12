"""
Load all files from datasets/ into the `sites` table.

Creates the table first if needed. Rows already in the table
(same source + source_id) are skipped, so it is safe to re-run.

Usage:
  python scripts/load_data.py              # all sources
  python scripts/load_data.py merimee osm  # only some
"""
import csv
import glob
import json
import re
import sys
import unicodedata
from pathlib import Path

import shapefile  # pyshp

from db_operations import TABLE, connect, create_table

DATA = Path(__file__).resolve().parent.parent / "datasets"
csv.field_size_limit(10**9)

COLS = ["source", "source_id", "name", "type", "start_century", "start_year",
        "other_centuries", "end_year", "status_today", "history", "commune", "insee",
        "merimee_ref", "wikidata_id", "author", "source_file"]


# ---------- helpers ----------

def key(name):
    """'Nature de l'opération' -> 'nature_de_l_operation'"""
    n = unicodedata.normalize("NFKD", name.strip().lstrip("﻿")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", n.lower()).strip("_")


def read_csv(path, delimiter):
    with open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f, delimiter=delimiter):
            yield {key(k): (v.strip() or None) for k, v in row.items() if k and v is not None}


def files(pattern):
    return [Path(p) for p in sorted(glob.glob(str(DATA / pattern)))]


def year_of(t):
    """'1761;1855' -> 1761, '-1289-01-01T..' -> -1289, '~1200' -> 1200"""
    m = re.match(r"^~?(-?\d{1,4})(\D|$)", (t or "").strip())
    return int(m.group(1)) if m else None


def century_from_year(y):
    if y is None:
        return None
    return (y - 1) // 100 + 1 if y > 0 else -((-y - 1) // 100 + 1)


def century_of(t):
    """'C16' -> 16, '13e s.;15e s.' -> 13, '1604' -> 17, 'Préhistoire' -> -50 (approx.)"""
    if not t:
        return None
    if m := re.match(r"^[Cc](\d+)", t):
        return int(m.group(1))
    if m := re.search(r"(\d+)e s", t):
        return int(m.group(1))
    if re.search(r"pr[ée]histoire", t, re.I):
        return -50
    return century_from_year(year_of(t))


def point(x, y, srid=4326):
    """EWKT point, or None if coordinates are missing / not numbers."""
    try:
        return f"SRID={srid};POINT({float(x)} {float(y)})"
    except (TypeError, ValueError):
        return None


def latlon(text):
    """'48.39,4.52' -> point(lon=4.52, lat=48.39)"""
    if not text or "," not in text:
        return None
    lat, lon = text.split(",", 1)
    return point(lon, lat)


def join(*parts, sep="\n\n"):
    return sep.join(p for p in parts if p) or None


# ---------- one reader per source: yields (row dict, EWKT geometry) ----------

def read_merimee():
    for f in files("merimee.csv"):
        for r in read_csv(f, "|"):
            if not r.get("reference"):
                continue
            yield dict(
                source_id=r["reference"], name=r.get("titre_editorial_de_la_notice"),
                type=r.get("denomination_de_l_edifice"),
                start_century=century_of(r.get("format_abrege_du_siecle_de_construction")),
                start_year=year_of(r.get("datation_de_l_edifice")),
                other_centuries=r.get("siecle_de_campagne_secondaire_de_construction"),
                status_today=r.get("etat_de_conservation") or "existing",
                history=join(r.get("historique"), r.get("description_de_l_edifice")),
                commune=r.get("commune_forme_index"), insee=r.get("cog_insee_lors_de_la_protection"),
                merimee_ref=r["reference"], author=r.get("nom_du_redacteur"), source_file=f.name,
            ), latlon(r.get("coordonnees_au_format_wgs84"))


def read_cavites():
    for f in files("cavite_*.csv"):
        for r in read_csv(f, ";"):
            if not r.get("numcavite"):
                continue
            yield dict(
                source_id=r["numcavite"], name=r.get("nomcavite"),
                type=join(r.get("typecavite"), r.get("naturecavite"), sep=" / "),
                status_today=r.get("statut"), history=r.get("commentaires"),
                insee=r.get("numinsee"), author=r.get("auteurdescription"), source_file=f.name,
            ), point(r.get("xouvl2e"), r.get("youvl2e"), 27572)  # Lambert II étendu


def read_cavites_shp():
    for f in files("GEORISQUE_CAVITES_SOUTERRAINES/*.shp"):
        sf = shapefile.Reader(str(f), encoding="utf-8")
        names = [key(fl[0]) for fl in sf.fields[1:]]
        for rec in sf.iterShapeRecords():
            r = {n: (str(v).strip() or None) if v not in (None, "") else None for n, v in zip(names, rec.record)}
            sid = r.get("identifian") or r.get("objectid")
            pts = rec.shape.points
            yield dict(
                source_id=sid, name=r.get("nom_cavite"), type=r.get("type_cavit"),
                status_today=r.get("statut_cav"), history=r.get("commentair"),
                commune=r.get("commune_ac"), insee=r.get("code_insee"),
                author=r.get("auteur_des"), source_file=f.name,
            ), point(*pts[0], 2154) if pts else None  # Lambert-93


PARIS_PERIODS = [("prehistoire", -50), ("protohistoire", -8), ("antiquite", 1),
                 ("moyen_age", 5), ("temps_modernes", 16), ("epoque_contemporaine", 19)]


def read_paris_archeo():
    for f in files("referentiel-archeologique-de-paris.csv"):
        for r in read_csv(f, ";"):
            # earliest period marked 'Oui' -> approximate start century
            cent = next((c for p, c in PARIS_PERIODS if r.get(p) == "Oui"), None)
            yield dict(
                source_id=r.get("identifiant"), name=r.get("adresse"),
                type=r.get("nature_de_l_operation"), start_century=cent,
                status_today="buried", history=r.get("synthese"), commune=r.get("commune"),
                author=r.get("responsable_de_l_operation"), source_file=f.name,
            ), latlon(r.get("geo_point_2d"))


def read_wikidata():
    # the query returns one row per (item, type) -> merge per item
    items = {}
    for f in files("wikipedia_query.csv"):
        for r in read_csv(f, ","):
            item = (r.get("item") or "").replace("http://www.wikidata.org/entity/", "")
            if not item.startswith("Q"):
                continue
            it = items.setdefault(item, {"types": [], "r": r, "f": f.name})
            if r.get("typelabel") and r["typelabel"] not in it["types"]:
                it["types"].append(r["typelabel"])
    for qid, it in items.items():
        r = it["r"]
        inc = r.get("inception") if not (r.get("inception") or "").startswith("http") else None
        dis = r.get("dissolved") if not (r.get("dissolved") or "").startswith("http") else None
        coord = r.get("coord") or ""
        yield dict(
            source_id=qid, name=r.get("itemlabel"), type=", ".join(it["types"]) or None,
            start_century=century_of(inc), start_year=year_of(inc), end_year=year_of(dis),
            status_today="destroyed" if dis else None,
            merimee_ref=r.get("merimee"), wikidata_id=qid, source_file=it["f"],
        ), "SRID=4326;" + coord if coord.startswith("POINT(") else None


def read_osm():
    for f in files("overpas*.json"):
        for e in json.load(open(f, encoding="utf-8")).get("elements", []):
            t = e.get("tags", {})
            c = e.get("center", {})
            typ = ":".join(x for x in (t.get("historic"), t.get("castle_type")) if x) or \
                t.get("natural") or t.get("military") or t.get("building") or t.get("man_made")
            if t.get("historic") == "ruins" or t.get("ruins") in ("yes", "castle"):
                status = "ruins"
            elif "end_date" in t:
                status = "destroyed"
            else:
                status = "existing"
            yield dict(
                source_id=f"{e['type']}/{e['id']}", name=t.get("name"), type=typ,
                start_century=century_of(t.get("start_date")), start_year=year_of(t.get("start_date")),
                end_year=year_of(t.get("end_date")), status_today=status,
                history=join(t.get("description"), t.get("inscription")),
                commune=t.get("addr:city"), merimee_ref=t.get("ref:mhs"),
                wikidata_id=t.get("wikidata"), author=t.get("source"), source_file=f.name,
            ), point(e.get("lon", c.get("lon")), e.get("lat", c.get("lat")))


READERS = {
    "merimee": read_merimee,
    "cavites": read_cavites,
    "cavites_shp": read_cavites_shp,
    "paris_archeo": read_paris_archeo,
    "wikidata": read_wikidata,
    "osm": read_osm,
}


# ---------- load ----------

def load(conn, source):
    """COPY rows into a temporary staging table, then insert the new ones into `sites`."""
    cols = ", ".join(COLS)
    conn.execute(f"CREATE TEMP TABLE _stage (LIKE {TABLE} INCLUDING DEFAULTS, geom_ewkt text) ON COMMIT DROP")
    n = 0
    with conn.cursor().copy(f"COPY _stage ({cols}, geom_ewkt) FROM STDIN") as cp:
        for row, geom in READERS[source]():
            if not row.get("source_id"):
                continue
            row["source"] = source
            cp.write_row([row.get(c) for c in COLS] + [geom])
            n += 1
    cur = conn.execute(f"""
        INSERT INTO {TABLE} ({cols}, geom)
        SELECT DISTINCT ON (source_id) {cols},
               ST_Transform(ST_GeomFromEWKT(geom_ewkt), 4326)
        FROM _stage
        ORDER BY source_id
        ON CONFLICT (source, source_id) DO NOTHING""")
    print(f"[{source}] read {n} rows, inserted {cur.rowcount} new")
    conn.commit()


def main(sources=None):
    wanted = sources or list(READERS)
    unknown = [w for w in wanted if w not in READERS]
    if unknown:
        sys.exit(f"unknown source(s): {', '.join(unknown)}. Known: {', '.join(READERS)}")
    create_table()
    with connect() as conn:
        for source in wanted:
            load(conn, source)
        rows = conn.execute(f"SELECT source, count(*) FROM {TABLE} GROUP BY 1 ORDER BY 1").fetchall()
        print("total in table:", dict(rows))


if __name__ == "__main__":
    main(sys.argv[1:])
