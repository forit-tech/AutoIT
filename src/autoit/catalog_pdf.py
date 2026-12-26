"""Пакетный запуск проверенных адаптеров PDF."""
import argparse
import csv
import hashlib
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Callable
from tempfile import NamedTemporaryFile
from urllib.request import urlopen
from urllib.robotparser import RobotFileParser

from . import vesta_pdf
from .foreign_pdf import jolion, coolray
from .import_csv import ROOT, TEMPLATE, read_rows, validate

OUTPUT = ROOT / "data/processed/catalog_pdf.csv"


@dataclass(frozen=True)
class Source:
    name: str
    url: str
    path: Path
    adapter: Callable
    digest: str
    observed: str = "2026-12-23"  # Когда сверили именно эту редакцию документа.


def vesta(source):
    return vesta_pdf.parse_pdf(source.path, date.fromisoformat(source.observed))


SOURCES = {
    "vesta": Source("LADA Vesta", vesta_pdf.URL, vesta_pdf.PDF, vesta,
                    "47dbede89553fc1ab2cea299a250aa49b7725dc34a9c92ff77d976ff5af1b4d7"),
    "jolion": Source("HAVAL Jolion", "https://cdn.perxis.ru/originals/dch8tofvbdlg009u39h0/original",
                     ROOT / "data/raw/jolion.pdf", jolion,
                     "74a09d748d55c5441df0344bea36aeab0d89c5fde431bf7733316116970437b3"),
    "coolray": Source("Geely Coolray", "https://cdn.perxis.ru/originals/dc6lotvvbdlg00bpdth0/original",
                     ROOT / "data/raw/coolray.pdf", coolray,
                     "dca811207c9b8064f7f2d9f9b216328a3920f2b17f377eb3ae1e11a7d83ea1d2"),
}


def verify(source, data):
    if hashlib.sha256(data).hexdigest() != source.digest:
        raise ValueError("редакция PDF изменилась или файл повреждён. Нужна сверка таблицы")


def download(source):
    if source.path.exists():
        return
    rules = RobotFileParser("https://cdn.perxis.ru/robots.txt")
    rules.read()
    if not rules.can_fetch("*", source.url):
        raise ValueError("автозагрузка отключена, требуется локальный PDF")
    with urlopen(source.url, timeout=25) as response:
        data = response.read(20_000_000)
    verify(source, data)
    with source.path.open("xb") as f:
        f.write(data)


def build(sources, output, fetch=None):
    rows, errors = [], 0
    for key, source in sources.items():
        try:
            if key == fetch:
                download(source)
            verify(source, source.path.read_bytes())
            batch = source.adapter(source)
            if not batch or len({tuple(r[:19]) for r in batch}) != len(batch):
                raise ValueError("пустая таблица или повтор версии")
            for record in batch:
                validate(record)
            rows.extend(batch)
            print(f"{source.name} — {len(batch)}")
        except (OSError, ValueError, RuntimeError) as exc:
            print(f"{source.name} — ошибка: {exc}")
            errors += 1
    if errors:
        raise ValueError(f"Ошибок: {errors}. Итоговый CSV не обновлён")
    with TEMPLATE.open(encoding="utf-8-sig", newline="") as f:
        header = next(csv.reader(f))
    output.parent.mkdir(exist_ok=True, parents=True)
    with NamedTemporaryFile(dir=output.parent, delete=False) as f:
        temp = Path(f.name)
    try:
        with temp.open("w", encoding="utf-8-sig", newline="") as f:
            csv.writer(f).writerows([header, *rows])
        read_rows(temp)
        temp.replace(output)
    finally:
        temp.unlink(missing_ok=True)
    print(f"Всего строк — {len(rows)}. {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", choices=["jolion", "coolray"],
                        help="получить один отсутствующий файл перед сборкой")
    args = parser.parse_args()
    try:
        build(SOURCES, OUTPUT, args.download)
    except (OSError, ValueError, csv.Error) as exc:
        parser.exit(1, f"{exc}\n")
