"""Адаптер для двух колонок обычного седана Vesta в брошюре LADA 2025."""
import argparse
import csv
from datetime import date
from pathlib import Path
import re

import pymupdf
from .import_csv import ROOT, TEMPLATE, FIELDS, validate

URL = "https://static.lada.ru/files/brochures/models_pdf/2025/Vesta-brochures.pdf"
PAGE = 35  # Номер в просмотрщике PDF, начиная с 1.
PDF = ROOT / "data/raw/vesta_2025.pdf"
OUTPUT = ROOT / "data/processed/vesta_2025.csv"
ENGINE = re.compile(
    r"Двигатель (\d{5}(?: EVO)?),? (\d,\d) л(?:/16 кл\.|, 16-кл), "
    r"\d+ кВт \((\d+) л\.с\.\), (5МТ|5MT|АТ|AT)"
)


def require(ok, message):
    if not ok:
        raise ValueError("Неожиданная структура PDF — " + message)


def extract(lines, observed):
    # Координаты в пунктах PDF. Значения не переносим между колонками.
    def cell(x, y):
        matches = [s for cx, top, s in lines if abs(cx-x) < 4 and abs(top-y) < 3]
        require(len(matches) == 1, f"ячейка {x}, {y}")
        return matches[0]

    require(cell(391, 414) == "LADA Vesta" and cell(597, 414) == "LADA Vesta Cross",
            "заголовки моделей")
    require(cell(115, 427) == "Тип кузова/количество дверей", "строка кузовов")
    body = re.search(r", (седан) / 4$", cell(391, 427))
    require(body, "ожидался седан")
    engines = sorted((y, s) for x, y, s in lines if x < 280 and s.startswith("Двигатель "))
    require(len(engines) == 2, "число двигателей")
    marks = [(x, y) for x, y, s in lines if s == "•" and 287 < x < 494]
    require(len(marks) == 2, "число отметок Vesta")
    rows = []
    for i, (y, label) in enumerate(engines):
        require(abs(y - (488 + 13*i)) < 3, "положение строки двигателя")
        require(cell(339 + 103*i, y-3) == "•", "отметка в колонке Vesta")
        match = ENGINE.fullmatch(label)
        require(match, "формат двигателя")
        code, liters, hp, gearbox = match.groups()
        gearbox = gearbox.translate(str.maketrans("МТА", "MTA"))
        volume = liters.replace(",", ".")
        data = dict(brand="LADA", model="Vesta", body_type=body[1],
                    version_name=f"{volume} {hp} {gearbox}", engine=f"{code} · {liters} л",
                    power_hp=hp, transmission=gearbox, url=URL, observed_on=observed.isoformat(),
                    note=f"Брошюра LADA 2025, PDF стр. {PAGE}, колонка LADA Vesta. Автоизвлечение.")
        row = [data.get(key, "") for key in FIELDS]
        validate(row)
        rows.append(row)
    require(rows[0] != rows[1], "повтор версии")
    return rows


def parse_pdf(path, observed):
    with pymupdf.open(path) as doc:
        require(doc.is_pdf and not doc.is_repaired and len(doc) == 40, "ожидался полный PDF на 40 страниц")
        page = doc[PAGE - 1]
        require(abs(page.rect.width-1502) < 1 and abs(page.rect.height-624) < 1, "размер страницы")
        lines = []
        for block in page.get_text("dict", flags=pymupdf.TEXTFLAGS_TEXT)["blocks"]:
            for line in block["lines"]:
                left, top, right, _ = line["bbox"]
                text = "".join(span["text"] for span in line["spans"])
                lines.append(((left+right)/2, top, " ".join(text.split())))
        return extract(lines, observed)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("pdf", nargs="?", type=Path, default=PDF)
    cli.add_argument("--output", type=Path, default=OUTPUT)
    cli.add_argument("--observed", type=date.fromisoformat, default=date.today())
    args = cli.parse_args()
    try:
        rows = parse_pdf(args.pdf, args.observed)
        with TEMPLATE.open(encoding="utf-8-sig", newline="") as f:
            header = next(csv.reader(f), [])
        require(len(header) == len(FIELDS) == 22, "шаблон CSV")
        with args.output.open("x", encoding="utf-8-sig", newline="") as f:
            csv.writer(f).writerows([header, *rows])
        print(f"Страница {PAGE}, строк {len(rows)} — {args.output}")
    except FileExistsError:
        cli.exit(1, "Файл уже существует. Задайте другой путь через --output.\n")
    except (OSError, ValueError, RuntimeError) as exc:
        cli.exit(1, f"Извлечение остановлено — {exc}\n")


if __name__ == "__main__":
    main()
