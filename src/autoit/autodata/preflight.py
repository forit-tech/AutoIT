"""Read-only audit and snapshot of the local development database."""
import hashlib
import json
import os
import subprocess
from datetime import datetime
import psycopg
from .manage import BIN, ROOT, report, snapshot


def credentials():
    import tkinter as tk
    from tkinter import simpledialog
    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    secret = simpledialog.askstring("AutoIT • autoit_dev", "Пароль postgres", show="*", parent=root)
    root.destroy()
    if not secret:
        raise SystemExit("Отменено")
    return dict(host="127.0.0.1", port=5432, dbname="autoit_dev", user="postgres",
                password=secret, connect_timeout=5)


def audit(params):
    path = ROOT / "data/raw" / datetime.now().strftime("before05_%Y%m%d_%H%M%S.dump")
    with psycopg.connect(**params) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        snap = db.execute("SELECT pg_export_snapshot()").fetchone()[0]
        info = dict(before=report(db), hashes=snapshot(db), archive=str(path))
        info["markets"] = db.execute("SELECT market_region,count(*) FROM modifications GROUP BY 1").fetchall()
        info["years"] = db.execute("SELECT model_year_from,count(*) FROM modifications GROUP BY 1").fetchall()
        info["raw"] = db.execute("""SELECT count(*),count(distinct (raw->'record'->>'Make',raw->'record'->>'Model')),
            count(*) filter(where raw->'record'->>'Model' <> normalized->>'model'),
            count(*) filter(where raw->'record'->>'Model year' <> normalized->>'model_year_from')
            FROM autodata_observations WHERE provider='nrcan'""").fetchone()
        subprocess.run([BIN / "pg_dump.exe", "-h","127.0.0.1","-p","5432","-U","postgres","-w",
                        "-Fc","--snapshot",snap,"-f",path,"autoit_dev"],
                       env=dict(os.environ, PGPASSWORD=params["password"]), check=True)
    subprocess.run([BIN / "pg_restore.exe","--file=NUL",path],check=True)
    with path.open("rb") as f:
        info["sha256"] = hashlib.file_digest(f,"sha256").hexdigest()
    path.with_suffix(".json").write_text(json.dumps(info,indent=2),encoding="utf8")
    print(path,info["markets"],info["years"],info["raw"],info["sha256"])


if __name__ == "__main__":
    audit(credentials())

