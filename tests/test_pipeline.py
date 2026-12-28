import json
import tempfile
import unittest
from pathlib import Path

from src.autoit.autodata.pipeline import run
from src.autoit.import_csv import TEMPLATE


class PipelineTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.raw = Path(tmp.name) / "raw"
        self.out = self.raw.parent / "result"
        (self.raw / "drom").mkdir(parents=True)
        self.page = self.raw / "drom/17.html"
        self.page.write_text('''<meta charset="utf-8"><h1>Toyota Camry Base</h1>
            <meta property="og:url" content="https://www.drom.ru/catalog/toyota/camry/17/">
            <table class="b-table"><tr><td>Название комплектации</td><td>Base</td></tr>
            <tr><td>Тип трансмиссии</td><td>АКПП 8</td></tr></table>''', encoding="utf-8")

    def test_isolation_and_repeat(self):
        (self.raw / "2015.csv").write_bytes(b"bad")
        (self.raw / "drom/copy.html").write_bytes(self.page.read_bytes())
        for _ in range(2):
            report = run(self.raw, self.out, ["drom", "nrcan"])
            self.assertEqual(report["nrcan"]["errors"], 1)
            self.assertEqual(report["drom"]["review"], 1)
            self.assertEqual(report["drom"]["accepted"], 1)
            car = json.loads((self.out / "vehicles.jsonl").read_bytes())
            self.assertEqual(car["fields"]["transmission"], "8AT")
            self.assertIsNone(car["fields"]["market_region"])
            self.assertEqual(len((self.out / "review.jsonl").read_bytes().splitlines()), 2)

    def test_filters(self):
        for name in ("тОйОта", "TOYOTA"):
            result = run(self.raw, self.out, ["drom"], brand=name)
            self.assertEqual(result["drom"]["accepted"], 1)
        for filters in (dict(brand="BMW"), dict(brand="Toyota", market="RU")):
            result = run(self.raw, self.out, ["drom"], **filters)
            self.assertEqual(result["drom"]["filtered"], 1)
            self.assertEqual(result["drom"]["accepted"], 0)

    def test_bad_metadata(self):
        self.page.with_suffix(".json").write_text('{"source_id":"45"}')
        self.assertEqual(run(self.raw, self.out, ["drom"])["drom"]["errors"], 1)

    def test_incomplete_file(self):
        record = "LADA,,Iskra,,,,Base,,,,,,,,,,,,,https://example.org,2026-01-01,"
        self.assertEqual(len(record.split(",")), 22)
        (self.raw / "iskra.csv").write_bytes(TEMPLATE.read_bytes().rstrip() +
                                             f"\n{record}\ninvalid,row".encode())
        report = run(self.raw, self.out, ["autoit"])
        self.assertEqual(report["autoit"]["errors"], 1)
        self.assertEqual((self.out / "vehicles.jsonl").stat().st_size, 0)

    def test_missing_source_and_output_guard(self):
        self.assertEqual(run(self.raw, self.out, ["autoit"])["autoit"]["errors"], 1)
        with self.assertRaises(ValueError):
            run(self.raw, self.raw / "out")
