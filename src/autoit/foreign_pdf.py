"""Таблицы двух конкретных редакций прайс-листов. Координаты в пунктах PDF."""
import re

import pymupdf

from .import_csv import FIELDS
from .vesta_pdf import require


def table(path, title):
    with pymupdf.open(path) as doc:
        require(doc.is_pdf and not doc.is_repaired and len(doc) == 2, "ожидались две страницы")
        require(title in doc[1].get_text(), "модель")
        page = doc[0]
        text = page.get_text()
        lines = []
        for block in page.get_text("dict", flags=pymupdf.TEXTFLAGS_TEXT)["blocks"]:
            for line in block["lines"]:
                left, top, right, _ = line["bbox"]
                value = "".join(s["text"] for s in line["spans"]).strip()
                if value:
                    lines.append(((left + right) / 2, top, value))

    def cell(x, y, pattern=r".+"):
        found = [v for cx, top, v in lines if abs(x-cx) < 3 and abs(y-top) < 2]
        require(len(found) == 1 and re.fullmatch(pattern, found[0]), f"ячейка {x}, {y}")
        return found[0]

    return text, cell


def row(source, **values):
    values.update(url=source.url, observed_on=source.observed,
                  note=f"{source.name}, PDF стр. 1. Автоизвлечение по комплектациям.")
    return [values.get(field, "") for field in FIELDS]


def jolion(source):
    text, cell = table(source.path, "HAVAL JOLION")
    year = re.search(r"(\d{4}) модельного года", text)
    require(year and "Рабочий объем" in text and "Максимальная мощность" in text, "метки Jolion")
    fuel = cell(386, 356, "бензиновый, с турбонаддувом")
    cell(227, 399, "Механическая")
    gears = cell(417, 395, r"\d-ступенчатая, роботизированная,")[0]
    cell(417, 403, "с двойным сцеплением мокрого типа")
    # Два объединённых столбца характеристик на шесть комплектаций.
    specs = {}
    for x in (291, 481):
        drive, key = cell(x, 413, "(Передний|Полный) [24]WD").split()
        cc = cell(x, 367, r"\d{4}")
        hp = cell(x, 377, r"\d+ \(\d+\) / .+").split()[0]
        specs[key] = (drive, cc, hp)
    rows = []
    for i in range(6):
        x = 226 + 64*i
        trim = cell(x, 256, r"[А-ЯЁ +]+").capitalize()
        motor, key = cell(x, 263, r"\d\.\dT [24]WD").split()
        require(key in specs and key == ("2WD" if i < 3 else "4WD"), "привод Jolion")
        drive, cc, hp = specs[key]
        box = cell(x, 270, "MT" if i == 0 else "DCT")
        if box == "DCT":
            box = gears + box
        rows.append(row(source, brand="HAVAL", model="Jolion", version_name=f"{motor} {key} {box}",
                        engine=motor, fuel_type=fuel.split(",")[0], displacement_cc=cc,
                        power_hp=hp, transmission=box, drivetrain=drive, trim_level=trim,
                        model_year_from=year[1], model_year_to=year[1]))
    return rows


def coolray(source):
    text, cell = table(source.path, "Geely Coolray")
    require("Рабочий объём двигателя" in text and "Максимальная мощность" in text, "метки Coolray")
    body = cell(459, 265, "Кроссовер").lower()
    cc = cell(459, 408, r"\d{4}")
    hp = cell(459, 434, r"\d+ \(\d+\)").split()[0]
    motor = cell(460, 418) + " " + cell(459, 425)
    drive = cell(459, 474, "Передний привод").split()[0]
    gears = cell(460, 454, r"\dАКП - .+")[0]
    cell(459, 462, "передач с двойным сцеплением")
    box = gears + "DCT"
    return [row(source, brand="Geely", model="Coolray", version_name=f"{cc} см³ {hp} {box}",
                engine=motor, fuel_type=motor.split(",")[0].lower(), displacement_cc=cc,
                power_hp=hp, transmission=box, drivetrain=drive, body_type=body,
                trim_level=cell(x, 276, r".+ / .+").split(" / ")[0]) for x in (408, 510)]
