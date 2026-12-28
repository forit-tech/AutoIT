"""Разбор локальных снимков Дрома без сетевых запросов."""
import argparse
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

from bs4 import BeautifulSoup


ROOT = Path(__file__).resolve().parents[3]
FIELDS = {
    "Объем двигателя, куб.см": "displacement_cc",
    "Число мест": "seats",
    "Расход топлива в городском цикле, л/100 км": "city_l_100km",
    "Расход топлива за городом, л/100 км": "highway_l_100km",
    "Расход топлива в смешанном цикле, л/100 км": "combined_l_100km",
    "Время разгона 0-100 км/ч, с": "acceleration_0_100_s",
    "Клиренс (высота дорожного просвета), мм": "clearance_mm",
}


def clean(tag):
    return " ".join(tag.get_text(" ", strip=True).split())


def extract(cell, key):
    icons = [u.get("xlink:href") or u.get("href") for u in cell.select("svg use")]
    if key in {"Передние колеса", "Задние колеса"}:
        for link in cell.select("a"):
            if "/shina/" in link.get("href", "") or "/wheel/tire/" in link.get("href", ""):
                link.decompose()
    value = clean(cell)
    if value:
        return value
    return True if icons == ["#yes"] else None


def numeric_fields(specs):
    result = {}
    for label, name in FIELDS.items():
        value = specs.get(label)
        if isinstance(value, str) and re.fullmatch(r"[0-9]+(?:[.,][0-9]+)?", value):
            result[name] = float(value.replace(",", ".")) if not value.isdigit() else int(value)
    power = specs.get("Максимальная мощность, л.с. (кВт) при об./мин.")
    if isinstance(power, str):
        match = re.fullmatch(r"(\d+)\s*\((\d+)\)\s*/\s*(\d+)", power)
        if match:
            result.update(zip(("power_hp", "power_kw", "power_rpm"), map(int, match.groups())))
    return result


def parse(html):
    soup = BeautifulSoup(html, "html.parser")
    title = soup.find("h1")
    meta = soup.select_one('meta[property="og:url"]')
    url = meta.get("content", "") if meta else ""
    parts = urlsplit(url)
    match = re.fullmatch(r"/catalog/[^/]+/[^/]+/([0-9]+)/?", parts.path)
    if not match or parts.hostname not in {"www.drom.ru", "drom.ru"} or not title or not clean(title):
        raise ValueError("Не удалось определить карточку Дрома")
    table = next((t for t in soup.select("table.b-table")
                  if any(clean(td) == "Название комплектации" for td in t.select("td"))), None)
    if table is None:
        raise ValueError("Нет таблицы характеристик")
    specs, duplicates = {}, []
    section = None
    for row in table.select("tr"):
        cells = row.find_all("td", recursive=False)
        if len(cells) == 1:
            section = clean(cells[0])
        elif len(cells) == 2:
            key = clean(cells[0])
            value = extract(cells[1], key)
            if key in specs:
                duplicates.append({"section": section, "key": key, "value": value})
            else:
                specs[key] = value
    if not specs.get("Название комплектации") or len(specs) < 2:
        raise ValueError("Неполная карточка")
    return dict(source="drom", source_id=match[1], url=url, car_name=clean(title),
                html_sha256=hashlib.sha256(html).hexdigest(), specifications=specs,
                duplicates=duplicates, normalized=numeric_fields(specs))


def process(folder, output):
    paths = sorted(folder.glob("*.html"))
    if not paths:
        raise ValueError(f"Нет HTML в {folder}")
    errors = 0
    for path in paths:
        try:
            data = parse(path.read_bytes())
            if path.stem.isdigit() and path.stem != data["source_id"]:
                raise ValueError("ID в имени файла и в карточке различаются")
            output.mkdir(exist_ok=True, parents=True)
            target = output / f"{data['source_id']}-{data['html_sha256']}.json"
            temp = target.with_suffix(".tmp")
            temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            temp.replace(target)
            print(path.name, len(data["specifications"]), "полей,", len(data["duplicates"]), "повторов")
        except (ValueError, OSError) as exc:
            errors += 1
            print(path.name, exc)
    return errors


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--input", type=Path, default=ROOT / "data/raw/drom")
    cli.add_argument("--output", type=Path, default=ROOT / "data/processed/drom")
    args = cli.parse_args()
    try:
        raise SystemExit(int(process(args.input, args.output) > 0))
    except ValueError as exc:
        cli.error(str(exc))
