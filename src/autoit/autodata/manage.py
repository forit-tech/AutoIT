"""Safe local deployment and catalogue reporting."""
import hashlib
import json
import os
import subprocess
from collections import Counter
from datetime import datetime
from pathlib import Path

import psycopg
from ..import_csv import ROOT, FIELDS
from . import ingest
from .canada import batches, pdf, SOURCES

BIN = Path("C:/Program Files/PostgreSQL/17/bin")
TABLES = ["brands", "models", "generations", "modifications", "modification_sources"]


def stats(db):
    return {t: db.execute(f"SELECT count(*) FROM public.{t}").fetchone()[0] for t in TABLES}


def snapshot(db):
    result = {}
    for t in TABLES:
        h = hashlib.sha256()
        with db.cursor().copy(f"COPY (SELECT * FROM public.{t} ORDER BY 1) TO STDOUT") as copy:
            for chunk in copy:
                h.update(chunk)
        result[t] = h.hexdigest()
    return result


def report(db):
    result = stats(db)
    result["providers"] = dict(db.execute("""SELECT provider,count(*) FROM public.autodata_observations
        GROUP BY provider""").fetchall())
    result["conflicts"], result["unmatched"] = db.execute("""
        SELECT count(*) FILTER (WHERE conflicts <> '{}'::jsonb),
               count(*) FILTER (WHERE modification_id IS NULL)
        FROM public.autodata_observations""").fetchone()
    result["duplicates_catalog"] = db.execute("""SELECT coalesce(sum(n-1),0)::bigint FROM
        (SELECT count(*) n FROM public.modifications v GROUP BY to_jsonb(v)-'modification_id') q""").fetchone()[0]
    result["coverage_catalog_pct"] = {}
    for table, keys in zip(TABLES, (FIELDS[:2], FIELDS[2:3], FIELDS[3:6], FIELDS[6:19], FIELDS[19:])):
        names = ["name" if k in ("brand", "model") else k for k in keys]
        expressions = ",".join(f"round(100.0*count({k})/nullif(count(*),0),2)::float" for k in names)
        values = db.execute(f"SELECT {expressions} FROM public.{table}").fetchone()
        result["coverage_catalog_pct"].update(zip(keys, values))
    return result


def deploy(password, port=5432, user="postgres", directory=ROOT / "data/raw", output=ROOT / "docs/catalog_quality.json"):
    params = dict(host="127.0.0.1", port=port, user=user, dbname="autoit_dev",
                  password=password, connect_timeout=5, options="-c search_path=pg_catalog")
    with psycopg.connect(**params) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        snap = db.execute("SELECT pg_export_snapshot()").fetchone()[0]
        before = stats(db)
        original = snapshot(db)
        print("Before", before, flush=True)
        backup = directory / datetime.now().strftime("autoit_dev_%Y%m%d_%H%M%S.dump")
        env = dict(os.environ, PGPASSWORD=password)
        subprocess.run([BIN / "pg_dump.exe", "-h", params["host"], "-p", str(port), "-U", user,
                        "-w", "-Fc", "--snapshot", snap, "-f", backup, "autoit_dev"], env=env, check=True)
        subprocess.run([BIN / "pg_restore.exe", "--file=NUL", backup], check=True)
        with backup.open("rb") as stream:
            print("Backup", backup, backup.stat().st_size, hashlib.file_digest(stream, "sha256").hexdigest(), flush=True)
    with psycopg.connect(**params) as db:
        db.execute("SET LOCAL lock_timeout='5s'")
        db.execute("LOCK TABLE " + ",".join("public."+t for t in TABLES) + " IN SHARE ROW EXCLUSIVE MODE")
        if snapshot(db) != original:
            raise ValueError("таблицы изменились после копирования")
        if not db.execute("SELECT to_regclass('public.autodata_observations')").fetchone()[0]:
            sql = (ROOT / "sql/03_autodata.sql").read_text(encoding="utf-8-sig").strip()
            if not (sql.startswith("BEGIN;") and sql.endswith("COMMIT;")):
                raise ValueError("неожиданный формат 03")
            db.execute(sql[6:-7])
        db.execute((ROOT / "sql/04_autodata_indexes.sql").read_text(encoding="utf-8-sig"))
        if snapshot(db) != original:
            raise ValueError("изменились данные каталога")
        print("Migration verified", flush=True)
    total = Counter()
    with psycopg.connect(**params, autocommit=True) as db:
        db.execute("SET ROLE autoit_import")
        for key in SOURCES:
            total.update(ingest(pdf(key), db))
        for batch in batches(1500):
            total.update(ingest(batch, db))
            print(dict(total), flush=True)
        db.execute("RESET ROLE")
        expected = 1500 + sum(len(pdf(key).items) for key in SOURCES)
        data = dict(before=before, after=report(db), imported=dict(total),
                    rejected=expected - total["records"])
        if data["rejected"]:
            raise ValueError("получена неполная выборка")
        print(json.dumps(data, ensure_ascii=False))
        output.write_text(json.dumps(data, indent=2), encoding="utf8")


if __name__ == "__main__":
    from tkinter import Tk, simpledialog
    root = Tk()
    root.withdraw()
    password = simpledialog.askstring("AutoIT • autoit_dev", "Пароль postgres для резервной копии, миграции и импорта", show="*", parent=root)
    root.destroy()
    if password:
        deploy(password)
    else:
        raise SystemExit("Отменено")



