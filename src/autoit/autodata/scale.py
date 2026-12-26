import json
import logging
from pathlib import Path
from .collect import JOBS, run
from .manage import ROOT, report, snapshot
from .preflight import credentials
import psycopg


def quality(db):
    result = report(db)
    for name,col in [("markets","market_region"),("years","model_year_from")]:
        result[name] = dict(db.execute(f"SELECT coalesce({col}::text,'unknown'),count(*) FROM public.modifications GROUP BY 1 ORDER BY 1").fetchall())
    result["review"] = dict(db.execute("SELECT reason,count(*) FROM public.collection_review GROUP BY 1").fetchall())
    result["sourced"] = db.execute("""SELECT count(*) FROM public.modifications m WHERE EXISTS
        (SELECT FROM public.modification_sources s WHERE s.modification_id=m.modification_id)""").fetchone()[0]
    result["model_labels_with_variant_tokens"] = db.execute(
        r"SELECT count(*) FROM public.models WHERE name ~* '\m(AWD|FWD|RWD|4WD|Coupe|Sedan|Hybrid|Cabriolet|Hatchback|Wagon)\M'").fetchone()[0]
    result["fuel_samples"] = db.execute("SELECT count(distinct modification_id) FROM public.fuel_observations WHERE combined_l_100km>0").fetchone()[0]
    return result


def migrate(db):
    with db.transaction():
        db.execute("SET LOCAL lock_timeout='5s'")
        for filename in ("05_collection.sql","06_listings.sql"):
            db.execute((ROOT/"sql"/filename).read_text(encoding="utf-8-sig"))


def expand(db,output,scope):
    before = quality(db)
    runs = {}
    db.execute("SET ROLE autoit_import")
    try:
        for key in JOBS:
            runs[key] = dict(run(db,key))
            print(key,runs[key],flush=True)
    finally:
        db.execute("RESET ROLE")
    after = quality(db)
    output.write_text(json.dumps(dict(scope=scope,before=before,after=after,runs=runs),indent=2),encoding="utf8")
    print(after,flush=True)


if __name__=="__main__":
    import hashlib
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("manifest",type=Path)
    args = parser.parse_args()
    info = json.loads(args.manifest.read_text())
    with Path(info["archive"]).open("rb") as f:
        if hashlib.file_digest(f,"sha256").hexdigest()!=info["sha256"]:
            raise ValueError("backup checksum")
    with psycopg.connect(**credentials(),autocommit=True) as db:
        with db.transaction():
            db.execute("SET LOCAL lock_timeout='5s'")
            db.execute("LOCK TABLE brands,models,generations,modifications,modification_sources,autodata_observations IN SHARE ROW EXCLUSIVE MODE")
            if snapshot(db)!=info["hashes"] or report(db)!=info["before"]:
                raise ValueError("catalog changed since backup")
            migrate(db)
        expand(db,ROOT/"docs/catalog_quality.json","autoit_dev")

