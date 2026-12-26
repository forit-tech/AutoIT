"""One-shot or foreground periodic collection. Only approved local PDFs and OGL exports."""
import argparse
import csv
import hashlib
import io
import json
import logging
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import urlopen

from psycopg.types.json import Jsonb
from . import ingest, Observation, normalize
from .canada import Batch, convert, SOURCES, pdf
from ..import_csv import ROOT, connect, ask_password

RAW = ROOT / "data/raw"
BASE = "https://open.canada.ca/data/dataset/98f1a129-f628-4ce4-b24d-6f16bf24dd64/resource/"
FILES = {
 "1995":"42495676-28b7-40f3-b0e0-3d7fe005ca56/download/my1995-2014-fuel-consumption-ratings-5-cycle.csv",
 "2015":"c98b9dc8-b23f-4cd8-8b19-e892da1e4688/download/my2015-2024-fuel-consumption-ratings.csv",
 "2025":"d589f2bc-9a85-4f65-be2f-20f17debfcb1/download/my2025-fuel-consumption-ratings.csv",
 "2026":"9df1b18d-d036-4783-a61c-99f1f75b3ac5/download/my2026-fuel-consumption-ratings.csv"}
JOBS = [*SOURCES, *FILES, "wikidata"]
WIKI = ("https://www.wikidata.org/w/api.php?action=wbgetentities&ids=Q2470440%7CQ18363921"
        "&props=labels%7Cdescriptions&languages=ru%7Cen&format=json")


def references(refresh):
    import subprocess
    path = RAW / "wikidata-models.json"
    if refresh or not path.exists():
        data = subprocess.check_output(["curl.exe","-fsS","--max-time","25","-A",
            "AutoIT/0.3 (local reference catalogue)",WIKI])
        obj = json.loads(data)
        if not obj.get("success") or len(obj["entities"]) != 2:
            raise ValueError("Wikidata response")
        for item in obj["entities"].values():
            if not item.get("labels") or not item.get("id"):
                raise ValueError("Wikidata entity")
        path.write_bytes(data)
    data = path.read_bytes()
    return hashlib.sha256(data).hexdigest(), list(json.loads(data)["entities"].values()), None


def read_csv(data):
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252")
    reader = csv.DictReader(io.StringIO(text), strict=True)
    if not reader.fieldnames or reader.fieldnames[:8] != [
        "Model year","Make","Model","Vehicle class","Engine size (L)","Cylinders","Transmission","Fuel type"]:
        raise ValueError("NRCan schema")
    rows = list(reader)
    if not rows or any(None in r or not r.get("Combined (L/100 km)") for r in rows):
        raise ValueError("NRCan incomplete")
    return rows


def signature(row):
    return tuple(str(row[k]).strip().casefold() for k in (
        "Model year","Make","Model","Vehicle class","Engine size (L)","Cylinders","Transmission","Fuel type"))


def source(key, refresh):
    if key=="wikidata":
        return references(refresh)
    if key in SOURCES:
        return SOURCES[key].digest, pdf(key).items, None
    path = RAW / (key + ".csv")
    url = BASE + FILES[key]
    if refresh or not path.exists():
        time.sleep(2)
        with urlopen(url, timeout=60) as response:
            data = response.read(32_000_001)
        if len(data)>32_000_000:
            raise ValueError("size")
        read_csv(data)
        if not path.exists() or path.read_bytes()!=data:
            if path.exists():
                old = path.read_bytes()
                (RAW / (hashlib.sha256(old).hexdigest()+".csv")).write_bytes(old)
            tmp = path.with_suffix(".part")
            tmp.write_bytes(data)
            tmp.replace(path)
    data = path.read_bytes()
    stamp = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()
    return hashlib.sha256(data).hexdigest(), read_csv(data), (stamp,url)


def prepare(key, rows, meta, revision, start):
    frequencies = Counter(map(signature,rows)) if meta else {}
    for offset in range(start,len(rows),250):
        items, rejected = [], []
        for n,r in enumerate(rows[offset:offset+250], offset+2):
            if not meta:
                items.append(r)
                continue
            stamp,url = meta
            raw = dict(record=r,sha256=revision,line=n,url=url)
            if frequencies[signature(r)]>1:
                rejected.append((n,"ambiguous",raw))
                continue
            try:
                fields = convert(dict(r,_id=n),stamp).fields
                fields["url"] = url
                if not 1995 <= int(r["Model year"]) <= 2026:
                    raise ValueError("year")
                for name in ("City (L/100 km)","Highway (L/100 km)","Combined (L/100 km)","CO2 emissions (g/km)"):
                    if not 0 < float(r[name]) < 10000:
                        raise ValueError(name)
                normalize(fields)
                items.append(Observation(raw,fields))
            except (TypeError,KeyError,ValueError):
                rejected.append((n,"invalid",raw))
        yield items,rejected


def run(db,key,refresh=False,resume=False):
    lock = (73104603,JOBS.index(key))
    if db and not db.execute("SELECT pg_try_advisory_lock(%s,%s)",lock).fetchone()[0]:
        raise RuntimeError("loader busy")
    run_id = None
    counts = Counter(received=0,added=0,updated=0,rejected=0,duplicates=0,conflicts=0)
    try:
        if db:
            db.execute("UPDATE public.collection_runs SET status='interrupted',finished_at=now() WHERE provider=%s AND status='running'",(key,))
            run_id = db.execute("INSERT INTO public.collection_runs(provider,revision,status) VALUES(%s,'pending','running') RETURNING run_id",(key,)).fetchone()[0]
        revision,rows,meta = source(key,refresh)
        start = 0
        if db:
            if resume:
                previous = db.execute("""SELECT cursor_pos FROM public.collection_runs WHERE provider=%s AND revision=%s
                    AND status IN ('failed','interrupted') ORDER BY run_id DESC LIMIT 1""",(key,revision)).fetchone()
                start = previous[0] if previous else 0
            db.execute("UPDATE public.collection_runs SET revision=%s,cursor_pos=%s WHERE run_id=%s",(revision,start,run_id))
        if key=="wikidata":
            for item in rows[start:]:
                counts["received"] += 1
                if db:
                    known = db.execute("SELECT 1 FROM public.model_references WHERE provider=%s AND entity_id=%s LIMIT 1",(key,item["id"])).fetchone()
                    result = db.execute("""INSERT INTO public.model_references(provider,entity_id,revision,url,raw)
                        VALUES(%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
                        (key,item["id"],revision,"https://www.wikidata.org/wiki/"+item["id"],Jsonb(item)))
                    counts[("updated" if known else "references_added") if result.rowcount else "duplicates"] += 1
            if db:
                db.execute("UPDATE public.collection_runs SET counts=%s,cursor_pos=%s WHERE run_id=%s",(Jsonb(dict(counts)),len(rows),run_id))
            rows = []
        for items,rejected in prepare(key,rows,meta,revision,start):
            from contextlib import nullcontext
            with db.transaction() if db else nullcontext():
                res = ingest(Batch("nrcan" if meta else "pdf."+key,items),db) if items else Counter()
                counts.update(received=len(items)+len(rejected),added=res["versions"],rejected=len(rejected),
                              duplicates=res["duplicates"],conflicts=res["conflicts"],
                              observations=len(items)-res["duplicates"])
                if db:
                    for n,reason,raw in rejected:
                        db.execute("INSERT INTO public.collection_review VALUES(%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                                   (key,revision,n,reason,Jsonb(raw)))
                    db.execute("UPDATE public.collection_runs SET cursor_pos=%s,counts=%s WHERE run_id=%s",
                               (start+counts["received"],Jsonb(dict(counts)),run_id))
        if db:
            db.execute("UPDATE public.collection_runs SET status='done',finished_at=now() WHERE run_id=%s",(run_id,))
        logging.info("%s %s %s",key,revision,dict(counts))
        return counts
    except Exception as exc:
        if run_id:
            db.execute("UPDATE public.collection_runs SET status='failed',finished_at=now(),error=%s WHERE run_id=%s",
                       (type(exc).__name__,run_id))
        raise
    finally:
        if db:
            db.execute("SELECT pg_advisory_unlock(%s,%s)",lock)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source",choices=JOBS+["all"])
    for name in ("dry-run","refresh","resume","no-prompt"):
        parser.add_argument("--"+name,action="store_true")
    parser.add_argument("--hours",type=int)
    args = parser.parse_args()
    if args.hours is not None and args.hours<1:
        parser.error("--hours >= 1")
    logging.basicConfig(level=logging.INFO)
    password = None if args.dry_run or args.no_prompt else ask_password()
    while True:
        failed = False
        for key in JOBS if args.source=="all" else [args.source]:
            try:
                if args.dry_run:
                    run(None,key,args.refresh)
                else:
                    with connect(5432,password) as db:
                        db.autocommit = True
                        run(db,key,args.refresh,args.resume)
            except Exception:
                logging.exception("Ошибка %s",key)
                failed = True
        if not args.hours:
            raise SystemExit(int(failed))
        time.sleep(args.hours*3600)


if __name__=="__main__":
    main()


