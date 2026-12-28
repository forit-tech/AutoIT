"""Adapters for local snapshots. No network or database access."""
import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable
from urllib.parse import urlsplit

from . import CSVLoader, Observation
from .collect import BASE, FILES, prepare, read_csv
from .drom import parse


@dataclass(frozen=True)
class Entry:
    key: str
    observation: Observation | None
    issue: str = ""


@dataclass(frozen=True)
class Adapter:
    patterns: tuple[str, ...]
    read: Callable[[Path], Iterable[Entry]]


def modified(path):
    return datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()


def drom(path):
    car = parse(path.read_bytes())
    key = car["source_id"]
    if path.stem.isdigit() and key != path.stem:
        raise ValueError("ID в имени файла и в карточке различаются")
    if car["duplicates"]:
        yield Entry(key, None, "repeated_labels")
        return
    meta = path.with_suffix(".json")
    stamp = modified(path)
    if meta.exists():
        info = json.loads(meta.read_bytes())
        if not isinstance(info, dict) or str(info.get("source_id")) != key:
            raise ValueError("Неверные метаданные карточки")
        stamp = datetime.fromisoformat(str(info["collected_at"])).isoformat()
    _, make, model, _ = urlsplit(car["url"]).path.strip("/").split("/")
    specs = car["specifications"]
    title = car["car_name"].split(" (")[0]
    version = specs["Название комплектации"]
    # Keep the display spelling if the title agrees with the URL.
    prefix = title.removesuffix(str(version)).strip()
    brand = make.replace("_", " ").title()
    model = model.replace("_", " ").title()
    if prefix.casefold() == f"{brand} {model}".casefold():
        brand, model = prefix[:len(brand)], prefix[len(brand)+1:]
    fields = dict(brand=brand, model=model, version_name=version,
                  transmission=specs.get("Тип трансмиссии"), body_type=specs.get("Тип кузова"),
                  drivetrain=specs.get("Тип привода"), engine=specs.get("Марка двигателя"),
                  fuel_type=specs.get("Используемое топливо"),
                  steering_side="left" if specs.get("Левый руль") is True else None,
                  observed_on=stamp[:10], url=car["url"])
    for name in ("power_hp", "displacement_cc"):
        fields[name] = car["normalized"].get(name)
    car["date_source"] = "collected_at" if meta.exists() else "file_mtime"
    yield Entry(key, Observation(car, fields))


def nrcan(path):
    data = path.read_bytes()
    rows = read_csv(data)
    meta = modified(path), BASE + FILES[path.stem]
    digest = hashlib.sha256(data).hexdigest()
    for batch, rejected in prepare(path.stem, rows, meta, digest, 0):
        for item in batch:
            yield Entry(f"{path.stem}:{item.raw['line']}", item)
        for line, reason, _ in rejected:
            yield Entry(f"{path.stem}:{line}", None, reason)


def template(path):
    for i, item in enumerate(CSVLoader("autoit", path).records(), 1):
        yield Entry(f"{path.name}:{i}", item)


REGISTRY = {
    "drom": Adapter(("drom/*.html",), drom),
    "nrcan": Adapter(tuple(f"{year}.csv" for year in FILES), nrcan),
    "autoit": Adapter(("iskra.csv", "autoit/*.csv"), template),
}
