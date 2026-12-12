<h1>
  <img src="assets/logo.svg" alt="Castle Hunter" height="56">
</h1>

Interactive map of historical places — built from open data.

Features: filter by region (or a drawn area), type and birthday (year range), run SQL
against the data, and jump from a query result to the place on the map.

## Quick start

```
# 0. once: Python environment
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 1. put the data files in datasets/ (ask the author), then start the database
sudo docker-compose up -d

# 2. load and normalise the data
python scripts/prepare_data.py

# 3. start the app -> http://localhost:8000
python backend/server.py
```

Details for each step are below.

## Data

The data files are **not in this repository**. Ask the author for them and put them in
`datasets/` (file names must stay as they are). Sources and the queries used to download
them: [datasets/README.md](datasets/README.md).

## Run

### 0. Python setup (once)

```
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 1. Start the database

```
sudo docker-compose up -d
```

PostgreSQL + PostGIS on `postgresql://castle:castle@localhost:5432/castle_hunter`
(change in `.env`, see `.env.example`).

### 2. Load and normalise the data

```
python scripts/prepare_data.py
```

Runs all steps:

| Step | What it does |
|---|---|
| `create` | creates the `sites` table (schema: [`db/sites_schema.yaml`](db/sites_schema.yaml)) |
| `load` | loads every file from `datasets/` into `sites` (rows already loaded are skipped) |
| `cleanup` | removes charcoal piles, memorials, apartments, plain houses/hôtels/buildings and rows with no info |
| `merge` | merges the same place from several sources into one row (source becomes e.g. `merimee / osm`) |

Only some steps or sources:

```
python scripts/prepare_data.py --steps load,cleanup     # only these steps
python scripts/prepare_data.py --sources merimee,osm    # load only these sources
python scripts/prepare_data.py --fresh                  # empty the table first, then all steps
```

Sources: `merimee`, `cavites`, `cavites_shp`, `paris_archeo`, `wikidata`, `osm`.

The steps also run on their own:

```
python scripts/db_operations.py                  # create the table
python scripts/load_data.py merimee osm          # load (all sources if none given)
python scripts/merge_duplicates.py --dry-run     # preview merges
python scripts/merge_duplicates.py               # merge
```

### 3. Start the app

```
python backend/server.py
```

Open http://localhost:8000

If port 8000 is busy: `lsof -ti :8000 | xargs kill`, or `PORT=8001 python backend/server.py`.

## Project layout

```
docker-compose.yml        PostgreSQL + PostGIS
db/sites_schema.yaml      columns of the `sites` table
scripts/
  prepare_data.py         all data steps in one go
  db_operations.py        create table, cleanup, drop data / table
  load_data.py            datasets/ -> sites
  merge_duplicates.py     merge duplicates
backend/server.py         API + serves the UI
ui/                       map page (MapLibre)
```

## API

- `GET /api/sites?bbox=minLon,minLat,maxLon,maxLat&types=castles,caves&year_from=1200&year_to=1500`
- `GET /api/sites/{id}`
- `GET /api/categories`
- `POST /api/sql` `{"query": "..."}` — runs **any** SQL (including DELETE/DROP), returns the first 100 rows.
  The server listens on `127.0.0.1` only.
