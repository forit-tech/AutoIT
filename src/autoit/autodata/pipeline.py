"""Run registered parsers against saved files and publish a local JSONL snapshot."""
import argparse
import csv
import json
import re
import tempfile
from collections import Counter
from pathlib import Path

from ..import_csv import ROOT
from . import canonical, normalize
from .parsers import REGISTRY


def run(raw, output, sources=None, *, brand=None, market=None):
    if brand:
        brand = canonical({"brand": brand})["brand"].casefold()
    if market:
        market = market.strip().upper()
    if output.resolve().is_relative_to(raw.resolve()):
        raise ValueError("Каталог результатов должен быть вне исходных данных")
    output.mkdir(parents=True, exist_ok=True)
    report = {}
    with tempfile.TemporaryDirectory(dir=output) as temp:
        stage = Path(temp)
        with (stage / "vehicles.jsonl").open("w", encoding="utf-8") as accepted, \
                (stage / "review.jsonl").open("w", encoding="utf-8") as review:
            for name in dict.fromkeys(sources or REGISTRY):
                adapter = REGISTRY[name]
                paths = sorted({p for pattern in adapter.patterns for p in raw.glob(pattern) if p.is_file()})
                counts = Counter(files=len(paths), accepted=0, filtered=0, review=0, errors=0)
                report[name] = counts
                seen = set()

                def reject(origin, reason, kind):
                    counts[kind] += 1
                    review.write(json.dumps({**origin, "kind": kind, "reason": reason},
                                            ensure_ascii=False) + "\n")

                if not paths:
                    reject({"source": name}, "no_files", "errors")
                for path in paths:
                    origin = {"source": name, "file": path.relative_to(raw).as_posix()}
                    # Discard partial rows if parsing fails halfway through a file.
                    start = accepted.tell()
                    pending = set()
                    filtered = 0
                    try:
                        for entry in adapter.read(path):
                            ref = {**origin, "source_id": entry.key}
                            if entry.issue or entry.observation is None:
                                reject(ref, entry.issue or "empty", "review")
                                continue
                            if entry.key in seen or entry.key in pending:
                                reject(ref, "duplicate_id", "review")
                                continue
                            item = entry.observation
                            try:
                                fields = normalize(item.fields)
                            except ValueError as exc:
                                reject(ref, str(exc), "review")
                                continue
                            if ((brand and fields["brand"].casefold() != brand) or
                                    (market and fields["market_region"] != market)):
                                filtered += 1
                                continue
                            record = {**ref, "fields": fields, "details": item.raw}
                            accepted.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
                            pending.add(entry.key)
                    except (ValueError, KeyError, csv.Error, OSError) as exc:
                        accepted.seek(start)
                        accepted.truncate()
                        reject(origin, str(exc), "errors")
                    else:
                        seen.update(pending)
                        counts["accepted"] += len(pending)
                        counts["filtered"] += filtered
        (stage / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        for file in ("vehicles.jsonl", "review.jsonl", "report.json"):
            (stage / file).replace(output / file)
    return report


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--input", type=Path, default=ROOT / "data/raw")
    cli.add_argument("--output", type=Path, default=ROOT / "data/processed/catalog")
    cli.add_argument("--source", action="append", choices=sorted(REGISTRY))
    cli.add_argument("--brand", help="Exact brand after alias normalization")
    cli.add_argument("--market", help="Two-letter market code, e.g. CA or RU")
    args = cli.parse_args()
    target = args.output / ("-".join(sorted(set(args.source))) if args.source else "all")
    if args.brand is not None:
        if not re.fullmatch(r"[\w][\w .&+-]{0,62}", args.brand.strip()):
            cli.error("Invalid brand")
        target /= "brand-" + canonical({"brand": args.brand})["brand"].casefold()
    if args.market is not None:
        if not re.fullmatch("[a-zA-Z]{2}", args.market):
            cli.error("Expected a two-letter market code")
        target /= "market-" + args.market.upper()
    report = run(args.input, target, args.source, brand=args.brand, market=args.market)
    print(json.dumps(report, indent=2))
    print(target)
    return int(any(c["errors"] for c in report.values()))


if __name__ == "__main__":
    raise SystemExit(main())
