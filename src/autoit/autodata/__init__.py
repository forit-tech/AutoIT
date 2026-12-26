"""Локальные наблюдения AutoData. Один пакет обрабатывается в одной транзакции."""
import csv
import hashlib
import json
import re
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Iterable, Protocol
from urllib.parse import urlsplit

from psycopg.types.json import Jsonb
from ..import_csv import FIELDS, TEMPLATE, load, validate


@dataclass(frozen=True)
class Observation:
    raw: dict
    fields: dict[str, str]


class Loader(Protocol):
    provider: str

    def records(self) -> Iterable[Observation]: ...


@dataclass
class CSVLoader:
    provider: str
    path: Path

    def records(self):
        with TEMPLATE.open(encoding="utf-8-sig", newline="") as stream:
            header = next(csv.reader(stream))
        with self.path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.reader(stream, strict=True)
            if next(reader, None) != header:
                raise ValueError("заголовки отличаются от шаблона")
            for row in reader:
                if row:
                    if len(row) != len(FIELDS):
                        raise ValueError(f"строка {reader.line_num} — неверное число полей")
                    yield Observation(dict(zip(header, row)), dict(zip(FIELDS, row)))


ALIASES = {
    "brand": {"лада": "LADA", "lada": "LADA", "geely": "Geely", "haval": "HAVAL"},
    "model": {"искра": "Iskra", "веста": "Vesta", "iskra": "Iskra", "vesta": "Vesta",
              "jolion": "Jolion", "coolray": "Coolray"},
    "drivetrain": {"fwd": "Передний", "rwd": "Задний", "awd": "Полный", "4wd": "Полный",
                   "передний": "Передний", "задний": "Задний", "полный": "Полный"},
    "transmission": {"мкпп": "MT", "акпп": "AT", "вариатор": "CVT"},
}
for brand, names in {
    "Toyota": "тойота", "Nissan": "ниссан", "Honda": "хонда", "Mazda": "мазда",
    "Mitsubishi": "митсубиси митсубиши", "Hyundai": "хендай хёндай", "Kia": "киа",
    "Volkswagen": "фольксваген vw", "Skoda": "škoda шкода", "BMW": "бмв",
    "Mercedes-Benz": "мерседес mercedes", "Audi": "ауди", "Renault": "рено",
    "Ford": "форд", "Chevrolet": "шевроле", "Chery": "чери", "Changan": "чанган",
    "Geely": "джили", "HAVAL": "хавал",
}.items():
    ALIASES["brand"].update(dict.fromkeys([brand.casefold(), *names.split()], brand))
ALIASES["model"].update({"камри": "Camry", "королла": "Corolla", "рио": "Rio",
                         "солярис": "Solaris", "гранта": "Granta"})
ALIASES.update(
    body_type={"sedan": "седан", "hatchback": "хэтчбек", "wagon": "универсал",
               "coupe": "купе", "crossover": "кроссовер"},
    market_region={"canada": "CA", "канада": "CA", "россия": "RU", "russia": "RU",
                   "usa": "US", "сша": "US"},
    fuel_type={"diesel": "дизель", "petrol": "бензин", "gasoline": "бензин",
               "electric": "электричество", "bev": "электричество", "hybrid": "HEV",
               "гибрид": "HEV", "phev": "PHEV", "mhev": "MHEV", "hev": "HEV"})
ALIASES["transmission"].update({"automatic": "AT", "manual": "MT", "робот": "AMT"})
UNITS = {
    "displacement_cc": {"": 1, "cc": 1, "см³": 1, "см3": 1, "л": 1000, "l": 1000},
    "power_hp": {"": 1, "лс": 1, "ps": 1, "квт": Decimal("1.3596216173"),
                 "kw": Decimal("1.3596216173")},
}


def canonical(fields):
    data = {k: " ".join(str(fields[k]).split()) if fields.get(k) is not None else "" for k in FIELDS}
    for key, aliases in ALIASES.items():
        data[key] = aliases.get(data[key].casefold(), data[key])
    data["generation_code"] = data["generation_code"].upper()
    data["generation_code"] = re.sub(r"\b(РЕСТАЙЛИНГ|FACELIFT)\b", "FL", data["generation_code"])
    if re.fullmatch(r"(?=.*[A-Za-z])(?=.*\d)[A-Za-z0-9-]{4,16}", data["engine"]):
        data["engine"] = data["engine"].upper()
    box = data["transmission"].upper()
    coded = re.fullmatch(r"(AS|A|AM|AV|M|АТ|МТ|МКПП|АКПП)[- ]?(10|[1-9])?", box)
    if coded and data["market_region"] == "CA" and coded[1] in ("AS","A","AM","AV","M"):
        data["transmission"] = (coded[2] or "") + {"AS":"AT","A":"AT","AM":"AMT","AV":"CVT","M":"MT"}[coded[1]]
    elif coded and coded[1] in ("АТ","МТ","МКПП","АКПП"):
        data["transmission"] = (coded[2] or "") + ("MT" if coded[1].startswith("М") else "AT")
    if re.fullmatch(r"[0-9]* *(MT|AT|CVT|DCT|AMT)", box):
        data["transmission"] = box.replace(" ", "")
    engine = re.fullmatch(r"([0-9]+(?:[.,][0-9]+)?) *[лl]", data["engine"], re.I)
    if engine:
        data["engine"] = engine[1].replace(",", ".") + " л"
    for key, units in UNITS.items():
        if not data[key]:
            continue
        match = re.fullmatch(r"([0-9]{1,10}(?:[.,][0-9]{1,9})?) *([а-яa-z³3. ]*)",
                             data[key].lower())
        unit = match[2].replace(".", "").replace(" ", "") if match else None
        if unit not in units:
            raise ValueError(f"неверная величина {key}")
        value = Decimal(match[1].replace(",", ".")) * units[unit]
        rounded = value.to_integral_value(rounding=ROUND_HALF_UP)
        if value != rounded and unit not in ("kw", "квт"):
            raise ValueError(f"дробное значение {key}")
        data[key] = str(int(rounded))
    return data


def normalize(fields):
    data = canonical(fields)
    if urlsplit(data["url"]).username is not None:
        raise ValueError("учётные данные в URL")
    return validate([data[k] for k in FIELDS])


IDENTITY = "brand model generation_code version_name market_region body_type model_year_from trim_level".split()


def comparable(value):
    return value.casefold() if isinstance(value, str) else value


def identity(row):
    return tuple(comparable(row[k]) for k in IDENTITY)


CATALOG = """
SELECT modification_id, b.name, b.origin_country, m.name, generation_code, start_year,
 end_year, version_name, market_region, engine, fuel_type, displacement_cc, power_hp,
 transmission, drivetrain, steering_side, body_type, model_year_from, model_year_to, trim_level
FROM public.brands b JOIN public.models m USING (brand_id)
JOIN public.generations USING (model_id) JOIN public.modifications USING (generation_id)
WHERE lower(version_name) = lower(%s) AND model_year_from IS NOT DISTINCT FROM %s::smallint
AND lower(b.name) = lower(%s) AND lower(m.name) = lower(%s)
LIMIT 101
"""


def ingest(loader: Loader, db=None):
    if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{0,63}", loader.provider):
        raise ValueError("неверный идентификатор источника")
    if db is None:
        return process(loader, None)
    with db.transaction():
        db.execute("SELECT pg_advisory_xact_lock(73104601)")
        return process(loader, db)


def process(loader, db):
    index = defaultdict(list)
    seen = set()
    counts = dict(records=0, duplicates=0, conflicts=0, versions=0, sources=0)
    for number, item in enumerate(loader.records(), 1):
        counts["records"] += 1
        try:
            row = normalize(item.fields)
        except ValueError as exc:
            raise ValueError(f"запись {number} — {exc}") from exc
        payload = json.dumps(item.raw, sort_keys=True, ensure_ascii=False, allow_nan=False)
        digest = hashlib.sha256(payload.encode()).hexdigest()
        if digest in seen or (db is not None and db.execute(
            "SELECT 1 FROM public.autodata_observations WHERE provider=%s AND fingerprint=%s",
            (loader.provider, digest)).fetchone()):
            counts["duplicates"] += 1
            continue
        if db is None:
            seen.add(digest)
        if db is not None:
            params = tuple(row[k] for k in ("version_name", "model_year_from", "brand", "model"))
            matches = db.execute(CATALOG, params).fetchall()
            if len(matches) > 100:
                raise ValueError("слишком много совпадений, уточните версию")
            candidates = []
            for candidate, *values in matches:
                stored = dict(zip(FIELDS, values))
                formatted = canonical(stored)
                old = {k: formatted[k] if isinstance(v, str) else v for k, v in stored.items()}
                if identity(old) == identity(row):
                    candidates.append((candidate, old, stored))
        else:
            candidates = index[identity(row)]
        conflicts = {}
        mid = None
        for candidate, old, original in candidates:
            differences = [k for k in FIELDS[:19] if comparable(old[k]) != comparable(row[k])]
            if not differences:
                mid = candidate
                conflicts.clear()
                break
            conflicts[str(candidate)] = {k: [old[k], row[k]] for k in differences}
        if conflicts:
            counts["conflicts"] += 1
        else:
            if db is not None:
                versions, sources, mid = load(db, [row if mid is None else row | original],
                                              return_id=True)
                counts["sources"] += sources
            else:
                versions = int(mid is None)
                mid = mid or number
            counts["versions"] += versions
            if not candidates:
                candidates.append((mid, row, {k: row[k] for k in FIELDS[:19]}))
        if db is not None:
            db.execute("""INSERT INTO public.autodata_observations
                (provider,fingerprint,url,observed_on,raw,normalized,modification_id,conflicts)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                (loader.provider, digest, row["url"], row["observed_on"], Jsonb(item.raw),
                 Jsonb(row | {"observed_on": row["observed_on"].isoformat()}), mid, Jsonb(conflicts)))
    if not counts["records"]:
        raise ValueError("нет записей")
    return counts


