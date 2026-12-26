import argparse
import csv
import logging
from pathlib import Path

import psycopg

from . import CSVLoader, ingest
from ..import_csv import ask_password, connect


def main():
    parser = argparse.ArgumentParser(description="AutoData CSV")
    from .canada import batches, pdf, SOURCES, CACHE
    from .manage import report
    import json
    from contextlib import nullcontext
    parser.add_argument("file", type=Path, nargs="?")
    parser.add_argument("--provider")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--nrcan", action="store_true")
    mode.add_argument("--pdf", choices=SOURCES)
    mode.add_argument("--quality", action="store_true")
    mode.add_argument("--conflicts", action="store_true")
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--cache", type=Path, default=CACHE)

    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--no-prompt", action="store_true")
    parser.add_argument("--port", type=int, default=5432)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    if args.limit < 1 or args.offset < 0:
        parser.error("limit > 0, offset >= 0")
    if args.dry_run and (args.quality or args.conflicts):
        parser.error("отчёт требует подключения")
    try:
        if args.nrcan:
            jobs = batches(args.limit, args.offset, args.cache)
        elif args.pdf:
            jobs = [pdf(args.pdf, args.fetch)]
        elif args.quality or args.conflicts:
            jobs = []
        elif args.provider and args.file:
            jobs = [CSVLoader(args.provider, args.file)]
        else:
            parser.error("укажите источник или отчёт")
        with (nullcontext() if args.dry_run else connect(args.port, None if args.no_prompt else ask_password())) as db:
            if db is not None:
                db.autocommit = True
            if args.quality:
                print(json.dumps(report(db), ensure_ascii=False, indent=2))
            if args.conflicts:
                for record in db.execute("""SELECT provider, received_at, url, conflicts
                    FROM public.autodata_observations WHERE modification_id IS NULL
                    ORDER BY received_at DESC LIMIT %s OFFSET %s""", (args.limit,args.offset)):
                    print(json.dumps(record, default=str, ensure_ascii=False))
            offset = args.offset
            for loader in jobs:
                result = ingest(loader, db)
                offset += result["records"]
                logging.info("%s dry_run=%s %s next_offset=%d", loader.provider, args.dry_run, result, offset)
    except (KeyError, RuntimeError, OSError, ValueError, csv.Error, psycopg.Error) as exc:
        logging.error("Импорт прерван (%s) %s", type(exc).__name__,
                      str(exc) if isinstance(exc, ValueError) else getattr(exc, "sqlstate", ""))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

