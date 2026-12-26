"""Natural Resources Canada, Fuel consumption ratings, OGL Canada."""

import json
import logging
import re
import time
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.request import urlopen
from http.client import IncompleteRead

from ..import_csv import ROOT, FIELDS
from ..catalog_pdf import SOURCES, verify, download
from . import Observation

RESOURCE = "c98b9dc8-b23f-4cd8-8b19-e892da1e4688"
URL = "https://open.canada.ca/data/api/3/action/datastore_search?resource_id=" + RESOURCE
LICENSE = "https://open.canada.ca/en/open-government-licence-canada"
NOTE = "NRCan. Contains information licensed under the Open Government Licence – Canada. " + LICENSE
CACHE = ROOT / "data/raw/nrcan"
SIZE = 100


class Batch:
    def __init__(self, provider, items):
        self.provider = provider
        self.items = items

    def records(self):
        return iter(self.items)


def pdf(key, fetch=False):
    source = SOURCES[key]
    if fetch:
        if key == "vesta":
            raise ValueError("Vesta — только локальный PDF")
        download(source)
    verify(source, source.path.read_bytes())
    items = []
    for record in source.adapter(source):
        fields = dict(zip(FIELDS, record, strict=True))
        page = int(re.search(r"стр[.] (\d+)", fields["note"])[1])
        items.append(Observation(dict(fields=fields, page=page, sha256=source.digest,
                                      url=source.url), fields))
    if len({tuple(i.fields[k] for k in FIELDS[:19]) for i in items}) != len(items):
        raise ValueError("повтор версии PDF")
    return Batch("pdf." + key, items)


def request(offset):
    url = f"{URL}&limit={SIZE}&offset={offset}&sort=_id%20desc"
    for attempt in range(4):
        time.sleep(1)
        try:
            with urlopen(url, timeout=25) as response:
                obj = json.load(response)
            if not obj["success"]:
                raise ValueError("ошибка CKAN")
            return obj["result"]
        except (URLError, TimeoutError, IncompleteRead) as exc:
            if attempt == 3:
                raise
            delay = 2 ** (attempt + 1)
            if isinstance(exc, HTTPError):
                if exc.code not in (408, 429, 500, 502, 503, 504):
                    raise
                retry = exc.headers.get("Retry-After")
                if retry:
                    if not retry.isdigit():
                        raise
                    delay = max(delay, int(retry))
            logging.warning("NRCan offset=%d retry=%ds", offset, delay)
            time.sleep(delay)


def page(offset, folder=CACHE):
    path = folder / f"{offset}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf8"))
    folder.mkdir(parents=True, exist_ok=True)
    data = request(offset)
    records = data["records"]
    if len(records) != min(SIZE, max(0, data["total"] - offset)):
        raise ValueError("неполная страница")
    obj = dict(records=records, received=datetime.now(timezone.utc).isoformat(),
               total=data["total"])
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(obj), encoding="utf8")
    temp.replace(path)
    return obj


def convert(r, received):
    model = r["Model"].strip()
    year = str(r["Model year"])
    fuel = r["Fuel type"]
    box = r["Transmission"]
    engine = f'{r["Engine size (L)"]} L / {r["Cylinders"]} cyl'
    drive = re.search(r"\b(AWD|FWD|RWD|4WD)\b", model)
    fields = dict(brand=r["Make"], model=model, market_region="CA",
                  version_name=f'{model} · {engine} · {box} · {fuel} · {r["Vehicle class"]}',
                  engine=engine, transmission=box, drivetrain=drive[1] if drive else "",
                  fuel_type={"X": "бензин X", "Z": "бензин Z", "D": "дизель",
                             "E": "E85", "B": "электричество", "N": "природный газ"}[fuel],
                  model_year_from=year, model_year_to=year, observed_on=received[:10],
                  url=URL + "&filters=%7B%22_id%22%3A" + str(int(r["_id"])) + "%7D",
                  note=NOTE)
    return Observation(dict(record=r, received=received, resource=RESOURCE), fields)


def batches(limit, start=0, folder=CACHE):
    if start < 0 or limit < 1:
        raise ValueError("проверьте offset и limit")
    previous = None
    while limit:
        offset = start // SIZE * SIZE
        data = page(offset, folder)
        rows = data["records"][start-offset:start-offset+limit]
        if not rows:
            return
        for row in rows:
            if previous is not None and row["_id"] >= previous:
                raise ValueError("изменился порядок CKAN, проверьте снимок")
            previous = row["_id"]
        yield Batch("nrcan", [convert(r, data["received"]) for r in rows])
        start += len(rows)
        limit -= len(rows)
        if start >= data["total"]:
            return


