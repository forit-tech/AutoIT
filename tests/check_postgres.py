"""Локальный тест на одноразовом PostgreSQL 17 для Windows."""
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parents[1]
BIN = Path(r"C:\Program Files\PostgreSQL\17\bin")


def run():
    with tempfile.TemporaryDirectory(prefix="autoit_test_") as folder:
        base = Path(folder)
        cluster = base / "pg"
        password = secrets.token_hex(24)
        pwfile = base / "init.txt"
        pwfile.write_text(password, encoding="ascii")
        subprocess.run([BIN / "initdb.exe", "-D", cluster, "-U", "tester", "-A", "scram-sha-256",
                        "--locale=C", "-E", "UTF8", "--no-sync", f"--pwfile={pwfile}"],
                       check=True, stdout=subprocess.DEVNULL)
        pwfile.unlink()
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        control = [BIN / "pg_ctl.exe", "-D", cluster, "-w"]
        subprocess.run(control + ["-l", base / "server.log", "-o", f"-h 127.0.0.1 -p {port}", "start"],
                       check=True)
        try:
            params = dict(host="127.0.0.1", hostaddr="127.0.0.1", port=port, user="tester",
                          password=password, autocommit=True)
            with psycopg.connect(dbname="postgres", **params) as admin:
                admin.execute("CREATE DATABASE autoit_dev")
                role_password = password + " Ж'\\@:$!;= "
                admin.execute(sql.SQL("CREATE ROLE autoit_import LOGIN PASSWORD {}").format(
                    sql.Literal(role_password)))
            with psycopg.connect(dbname="autoit_dev", **params) as db:
                manifest = os.environ.get("AUTOIT_RESTORE_TEST")
                if manifest:
                    import json
                    sys.path.insert(0,str(ROOT))
                    from src.autoit.autodata.scale import migrate,expand
                    from src.autoit.autodata.manage import snapshot
                    from src.autoit.autodata.collect import run as collect
                    from check_http import check_http
                    info = json.loads(Path(manifest).read_text())
                    subprocess.run([BIN / "pg_restore.exe","-h","127.0.0.1","-p",str(port),"-U","tester",
                                    "-d","autoit_dev","--no-owner","--exit-on-error",info["archive"]],
                                   env=dict(os.environ,PGPASSWORD=password),check=True)
                    assert snapshot(db)==info["hashes"]
                    print("Restore verified",flush=True)
                    migrate(db)
                    if os.environ.get("AUTOIT_SCALE_TEST")=="1":
                        expand(db,ROOT/"docs/scale_restore.json","restored backup, temporary PostgreSQL 17")
                        assert collect(db,"2026")["duplicates"]==613
                        db.execute(sql.SQL("ALTER ROLE autoit_import PASSWORD {}").format(sql.Literal(password)))
                        check_http(ROOT,port,password,large="scale")
                    return
                for filename in ("01_schema.sql", "02_import_grants.sql", "03_autodata.sql", "04_autodata_indexes.sql"):
                    db.execute((ROOT / "sql" / filename).read_text(encoding="utf-8-sig"))
                cli = [sys.executable, "-X", "utf8", "src/autoit/import_csv.py", "--port", str(port), "--no-prompt"]
                # Локальный диалог заполняется одноразовым тестовым значением.
                import runpy
                from tkinter import simpledialog
                from unittest.mock import patch

                original = simpledialog._QueryString.body

                def fill(dialog, master):
                    entry = original(dialog, master)
                    assert entry.cget("show") == "*"
                    entry.insert(0, role_password)
                    dialog.after(150, dialog.ok)
                    return entry

                with patch.object(simpledialog._QueryString, "body", fill), patch.object(
                    sys, "argv", cli[3:-1] + ["--check-db"]
                ):
                    runpy.run_path(str(ROOT / cli[3]), run_name="__main__")
                # ASCII для libpq через переменную среды Windows в дочерних процессах.
                db.execute(sql.SQL("ALTER ROLE autoit_import PASSWORD {}").format(sql.Literal(password)))
                options = dict(cwd=ROOT, timeout=20, stdin=subprocess.DEVNULL,
                               env=dict(os.environ, PGPASSWORD=password))
                bash = r"C:\Program Files\Git\bin\bash.exe"
                command = ("source .venv/Scripts/activate && python -X utf8 src/autoit/import_csv.py "
                           f"--port {port} --no-prompt --check-db")
                wrong = subprocess.run([bash, "-c", command], cwd=ROOT, timeout=20,
                                       env=dict(os.environ, PGPASSWORD=secrets.token_hex(20)),
                                       stderr=subprocess.PIPE)
                assert wrong.returncode and "Сервер не принял вход" in wrong.stderr.decode("utf8")
                subprocess.run([bash, "-c", command], **options, check=True)
                # Ограничение только в тестовой базе. Ошибка на второй строке.
                db.execute("ALTER TABLE modifications ADD CONSTRAINT test_limit CHECK (power_hp < 100)")
                failed = subprocess.run(cli, **options, stderr=subprocess.PIPE)
                assert failed.returncode and b"test_limit" in failed.stderr, failed.stderr
                tables = ["brands", "models", "generations", "modifications", "modification_sources"]

                def counts():
                    return [db.execute(sql.SQL("SELECT count(*) FROM {}").format(
                        sql.Identifier(table))).fetchone()[0] for table in tables]

                assert counts() == [0] * 5
                print("Rollback OK")
                db.execute("ALTER TABLE modifications DROP CONSTRAINT test_limit")
                for _ in range(2):
                    subprocess.run(cli, **options, check=True)
                    assert counts() == [1, 1, 1, 3, 3]
                assert db.execute("""SELECT count(*) FROM brands JOIN models USING (brand_id)
                    JOIN generations USING (model_id) JOIN modifications USING (generation_id)
                    JOIN modification_sources USING (modification_id)
                    WHERE displacement_cc IS NULL AND trim_level IS NULL""").fetchone() == (3,)
                sys.path.insert(0, str(ROOT))
                from src.autoit.autodata import CSVLoader, ingest, Observation
                from src.autoit.import_csv import connect, SAMPLE
                loader = CSVLoader("local-test", SAMPLE)
                with connect(port, password) as client:
                    assert ingest(loader, client)["versions"] == 0
                    assert ingest(loader, client)["duplicates"] == 3

                    class Fixture:
                        provider = "test-other"

                        def records(self):
                            first = next(loader.records())
                            yield Observation({"test": 99}, first.fields | {"power_hp": "99"})

                    with client.transaction(force_rollback=True):
                        assert ingest(Fixture(), client)["conflicts"] == 1
                        assert client.execute("SELECT count(*) FROM public.autodata_observations WHERE modification_id IS NULL").fetchone() == (1,)
                assert db.execute("SELECT count(*) FROM autodata_observations WHERE modification_id IS NULL").fetchone() == (0,)
                assert counts() == [1, 1, 1, 3, 3]
                print("AutoData OK")
                from check_http import check_http
                check_http(ROOT, port, password)
                assert counts() == [1, 1, 1, 3, 3]
                print("OK", counts())
                sample = ROOT / "data/processed/vesta_2025.csv"
                if sample.exists():
                    before = db.execute("SELECT * FROM modifications ORDER BY modification_id").fetchall()
                    for _ in range(2):
                        subprocess.run([*cli, str(sample)], **options, check=True)
                        assert counts() == [1, 2, 2, 5, 5]
                    assert db.execute("SELECT * FROM modifications ORDER BY modification_id LIMIT 3").fetchall() == before
                    assert db.execute("""SELECT power_hp, transmission FROM modifications
                        JOIN generations USING (generation_id) JOIN models USING (model_id)
                        WHERE name='Vesta' AND displacement_cc IS NULL ORDER BY power_hp""").fetchall() == [
                            (106, "5MT"), (122, "AT")]
                    print("Vesta OK", counts())
                    batch = ROOT / "data/processed/catalog_pdf.csv"
                    if batch.exists():
                        query = "SELECT * FROM modifications ORDER BY modification_id LIMIT 5"
                        original = db.execute(query).fetchall()
                        for _ in range(2):
                            subprocess.run([*cli, str(batch)], **options, check=True)
                            assert counts() == [3, 4, 4, 13, 13]
                            assert db.execute(query).fetchall() == original
                        check_http(ROOT, port, password, expanded=True)
                        print("Catalog OK", counts())
                from src.autoit.autodata.manage import deploy
                from src.autoit.autodata.canada import batches, CACHE
                if all((CACHE / f"{n}.json").exists() for n in range(0,1500,100)):
                    deploy(password, port, "tester", base, base / "quality.json")
                    if os.environ.get("AUTOIT_SAMPLE_REPORT") == "1":
                        import json
                        result = json.loads((base / "quality.json").read_text())
                        result["scope"] = "Temporary PostgreSQL 17, local PDF and Iskra plus NRCan, not main database"
                        (ROOT / "docs/catalog_sample.json").write_text(json.dumps(result, indent=2), encoding="utf8")
                    with connect(port, password) as client:
                        assert ingest(next(batches(100)), client)["duplicates"] == 100
                        with client.transaction(force_rollback=True):
                            from src.autoit.autodata.canada import Batch, convert
                            item = next(batches(1)).items[0]
                            later = convert(item.raw["record"], "2030-01-02T00:00:00Z")
                            repeat = ingest(Batch("nrcan", [later]), client)
                            assert repeat["versions"] == repeat["duplicates"] == 0
                            assert client.execute("SELECT count(*) FROM public.autodata_observations WHERE provider='nrcan'").fetchone() == (1501,)
                    assert counts()[-2:] == [1513,1513]
                    check_http(ROOT, port, password, large=True)
                    if os.environ.get("AUTOIT_SCALE_TEST") == "1":
                        from src.autoit.autodata.scale import expand,migrate
                        from src.autoit.autodata.collect import run as collect
                        migrate(db)
                        with db.transaction(force_rollback=True):
                            db.execute("INSERT INTO vehicles DEFAULT VALUES")
                            db.execute("INSERT INTO listings(provider,external_id,url,vehicle_id,first_seen,last_seen) VALUES ('test','a','https://example.org',1,now(),now()),('other','b','https://example.org',1,now(),now())")
                            db.execute("INSERT INTO listing_snapshots(listing_id,observed_at,source_url,status,amount,currency) VALUES(1,now(),'https://example.org','removed',900,'RUB')")
                            db.execute("INSERT INTO price_history VALUES (1,1,now(),'initial')")
                            assert db.execute("SELECT amount FROM listing_prices").fetchone()[0]==900
                        expand(db,ROOT/"docs/scale_test.json","temporary PostgreSQL 17")
                        assert collect(db,"2026")["duplicates"]==613
                        check_http(ROOT,port,password,large="scale")
        finally:
            subprocess.run(control + ["-m", "fast", "stop"], check=True)


if __name__ == "__main__":
    run()








