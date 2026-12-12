"""
Load and normalise all data in one go:

  1. create   create the `sites` table (if missing)
  2. load     load all files from datasets/ into `sites`
  3. cleanup  delete places we don't want (charcoal piles, memorials, plain buildings...)
  4. merge    merge the same place from several sources into one row

Usage:
  python scripts/prepare_data.py                        # all steps, all sources
  python scripts/prepare_data.py --steps load,cleanup   # only some steps
  python scripts/prepare_data.py --sources merimee,osm  # load only some sources
  python scripts/prepare_data.py --fresh                # empty the table first

Sources: merimee, cavites, cavites_shp, paris_archeo, wikidata, osm
"""
import argparse

import db_operations
import load_data
import merge_duplicates

STEPS = ["create", "load", "cleanup", "merge"]


def main():
    ap = argparse.ArgumentParser(description="Load and normalise the data in datasets/.")
    ap.add_argument("--steps", default=",".join(STEPS), help=f"comma-separated, from: {', '.join(STEPS)}")
    ap.add_argument("--sources", default="", help="comma-separated sources to load (default: all)")
    ap.add_argument("--fresh", action="store_true", help="delete all rows before loading")
    args = ap.parse_args()

    steps = [s.strip() for s in args.steps.split(",") if s.strip()]
    for s in steps:
        if s not in STEPS:
            ap.error(f"unknown step '{s}'")
    sources = [s.strip() for s in args.sources.split(",") if s.strip()] or None

    if "create" in steps:
        print("== create")
        db_operations.create_table()
    if args.fresh:
        print("== fresh: deleting all rows")
        db_operations.drop_data()
    if "load" in steps:
        print("== load")
        load_data.main(sources)
    if "cleanup" in steps:
        print("== cleanup")
        db_operations.cleanup()
    if "merge" in steps:
        print("== merge")
        merge_duplicates.main()
    print("done. Start the app: python backend/server.py")


if __name__ == "__main__":
    main()
