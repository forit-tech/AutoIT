"""Импорт каталога AutoIT из шаблона UTF-8."""
import argparse
import csv
import getpass
import sys

from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = ROOT / "docs/modifications_template.csv"
SAMPLE = ROOT / "data/raw/iskra.csv"
FIELDS = (
    "brand origin_country model generation_code start_year end_year "
    "version_name market_region engine fuel_type displacement_cc power_hp "
    "transmission drivetrain steering_side body_type model_year_from model_year_to "
    "trim_level url observed_on note"
).split()


def validate(row):
    if len(row) != len(FIELDS):
        raise ValueError("ожидается 22 поля")
    data = dict(zip(FIELDS, (cell.strip() or None for cell in row)))
    for key in ("brand", "model", "version_name", "url", "observed_on"):
        if not data[key]:
            raise ValueError(f"нет значения {key}")
    for key in ("power_hp", "displacement_cc"):
        if data[key] is not None:
            data[key] = int(data[key])
            if not 0 < data[key] <= 2147483647:
                raise ValueError(key)
    for first, last in (("start_year", "end_year"), ("model_year_from", "model_year_to")):
        for key in (first, last):
            if data[key] is not None:
                data[key] = int(data[key])
                if not 1800 <= data[key] <= 9999:
                    raise ValueError(key)
        if data[first] and data[last] and data[first] > data[last]:
            raise ValueError(f"{first} позже {last}")
    if data["steering_side"] not in (None, "left", "right", "center"):
        raise ValueError("руль должен быть left, right или center")
    url = urlsplit(data["url"])
    if url.scheme not in ("http", "https") or not url.hostname or any(c.isspace() for c in data["url"]):
        raise ValueError("некорректный URL")
    data["observed_on"] = date.fromisoformat(data["observed_on"])
    return data


def read_rows(path):
    with TEMPLATE.open(encoding="utf-8-sig", newline="") as f:
        header = next(csv.reader(f))
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f, strict=True)
        if next(reader, None) != header:
            raise ValueError("заголовки отличаются от шаблона")
        rows = []
        for row in reader:
            if not row:
                continue
            try:
                rows.append(validate(row))
            except ValueError as exc:
                raise ValueError(f"строка {reader.line_num} — {exc}") from exc
        if not rows:
            raise ValueError("нет строк данных")
        return rows


def find_or_add(db, table, pk, keys, **extra):
    # Имена берутся из кода, значения CSV передаются отдельно.
    target = sql.Identifier("public", table)
    fields = keys | extra
    where = sql.SQL(" AND ").join(
        sql.SQL("{} IS NULL" if value is None else "{} = %s").format(sql.Identifier(k))
        for k, value in keys.items()
    )
    query = sql.SQL("SELECT {} FROM {} WHERE {} LIMIT 2").format(sql.Identifier(pk), target, where)
    found = db.execute(query, tuple(v for v in keys.values() if v is not None)).fetchall()
    if len(found) > 1:
        raise ValueError(f"неоднозначное совпадение в {table}")
    if found:
        return found[0][0], False
    query = sql.SQL("INSERT INTO {} ({}) VALUES ({}) RETURNING {}").format(
        target, sql.SQL(", ").join(map(sql.Identifier, fields)),
        sql.SQL(", ").join(sql.Placeholder() for _ in fields), sql.Identifier(pk)
    )
    return db.execute(query, tuple(fields.values())).fetchone()[0], True


def load(db, rows, *, return_id=False):
    if return_id and len(rows) != 1:
        raise ValueError("ожидается одна модификация")
    # Один импорт за раз, блокировка снимается в конце транзакции.
    db.execute("SELECT pg_advisory_xact_lock(73104601)")
    versions = sources = 0
    for row in rows:
        brand, _ = find_or_add(db, "brands", "brand_id", {"name": row["brand"]},
                               origin_country=row["origin_country"])
        model, _ = find_or_add(db, "models", "model_id", {"brand_id": brand, "name": row["model"]})
        generation, _ = find_or_add(db, "generations", "generation_id", {
            "model_id": model, **{k: row[k] for k in FIELDS[3:6]}
        })
        version, added = find_or_add(db, "modifications", "modification_id", {
            "generation_id": generation, **{k: row[k] for k in FIELDS[6:19]}
        })
        versions += added
        _, added = find_or_add(db, "modification_sources", "source_id", {
            "modification_id": version, "url": row["url"], "observed_on": row["observed_on"]
        }, note=row["note"])
        sources += added
    if return_id:
        return versions, sources, version
    return versions, sources


def ask_password():
    if sys.platform == "win32":
        import tkinter as tk
        from tkinter import simpledialog

        root = tk.Tk()
        root.withdraw()
        try:
            password = simpledialog.askstring(
                "AutoIT — PostgreSQL", "Пароль autoit_import для autoit_dev",
                show="*", parent=root
            )
        finally:
            root.destroy()
    else:
        password = getpass.getpass("Пароль autoit_import: ")
    if not password:
        raise ValueError("ввод отменён или пароль пуст")
    return password


def connect(port, password):
    try:
        return psycopg.connect(
            host="127.0.0.1", hostaddr="127.0.0.1", port=port,
            dbname="autoit_dev", user="autoit_import", password=password,
            client_encoding="UTF8", connect_timeout=5, options="-c search_path=pg_catalog"
        )
    except psycopg.OperationalError as exc:
        # До завершения входа libpq может вернуть сообщение в кодировке Windows.
        raw = exc.pgconn.error_message if exc.pgconn is not None else b""
        try:
            detail = raw.decode("utf-8") if raw else str(exc)
        except UnicodeDecodeError:
            detail = raw.decode("cp1251", errors="replace")
        if "autoit_import" in detail or exc.sqlstate == "28P01":
            detail = "Сервер не принял вход autoit_import. Проверь роль, пароль и раскладку."
        elif "�" in detail:
            detail = "Проверь доступность сервера, имя базы и параметры входа."
        raise ValueError(f"127.0.0.1:{port}/autoit_dev — {detail.strip()}") from None


def check_access(db):
    db.execute("SET TRANSACTION READ ONLY")
    user, name, port = db.execute(
        "SELECT current_user, current_database(), inet_server_port()"
    ).fetchone()
    print(f"Вход выполнен — {user}, {name}, порт {port}")
    if not db.execute("SELECT has_schema_privilege('public', 'USAGE')").fetchone()[0]:
        raise ValueError("нет USAGE для public")
    for table in ("brands", "models", "generations", "modifications", "modification_sources"):
        for privilege in ("SELECT", "INSERT"):
            if not db.execute("SELECT has_table_privilege(%s, %s)",
                              ("public." + table, privilege)).fetchone()[0]:
                raise ValueError(f"нет права {privilege} для {table}")
    print("Права SELECT и INSERT на 5 таблиц подтверждены. Данные не изменены.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path, nargs="?", default=SAMPLE)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check-db", action="store_true", help="проверить вход и права без записи")
    mode.add_argument("--check", action="store_true", help="только проверить CSV")
    parser.add_argument("--port", type=int, default=5432)
    parser.add_argument("--no-prompt", action="store_true", help="использовать авторизацию libpq")
    args = parser.parse_args()
    try:
        if not args.check_db:
            rows = read_rows(args.csv)
            print(f"Проверено строк — {len(rows)}")
            if args.check:
                return
        password = None if args.no_prompt else ask_password()
        with connect(args.port, password) as db:
            if args.check_db:
                check_access(db)
                return
            versions, sources = load(db, rows)
        print(f"Добавлено модификаций — {versions}, источников — {sources}")
    except (OSError, ValueError, csv.Error, psycopg.Error) as exc:
        parser.exit(1, f"Ошибка импорта — {exc}\n")


if __name__ == "__main__":
    main()

