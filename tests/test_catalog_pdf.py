import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from src.autoit.catalog_pdf import SOURCES, build
from src.autoit.import_csv import read_rows


class CatalogTests(unittest.TestCase):
    def test_failure_preserves_output(self):
        with TemporaryDirectory() as folder:
            out = Path(folder) / "old.csv"
            out.write_bytes(b"keep")
            path = Path(folder) / "missing.pdf"
            source = replace(SOURCES["jolion"], path=path)
            for invalid in (None, b"changed"):
                if invalid:
                    path.write_bytes(invalid)
                with self.assertRaises(ValueError):
                    build({"jolion": source}, out)
                self.assertEqual(out.read_bytes(), b"keep")

    @unittest.skipUnless(all(s.path.exists() for s in SOURCES.values()), "Нужны локальные PDF")
    def test_tables(self):
        with TemporaryDirectory() as folder:
            out = Path(folder) / "test.csv"
            build(SOURCES, out)
            rows = read_rows(out)
        self.assertEqual(len(rows), 10)
        h = [r for r in rows if r["brand"] == "HAVAL"]
        self.assertEqual([(r["power_hp"], r["displacement_cc"], r["transmission"],
                           r["drivetrain"], r["trim_level"]) for r in h], [
            (143, 1497, "MT", "Передний", "Комфорт"),
            (143, 1497, "7DCT", "Передний", "Оптимум"),
            (143, 1497, "7DCT", "Передний", "Премиум"),
            (150, 1499, "7DCT", "Полный", "Оптимум"),
            (150, 1499, "7DCT", "Полный", "Премиум"),
            (150, 1499, "7DCT", "Полный", "Техно +")])
        self.assertTrue(all(r["model_year_from"] == 2026 and r["body_type"] is None for r in h))
        g = [r for r in rows if r["brand"] == "Geely"]
        self.assertEqual([r["trim_level"] for r in g], ["Спорт", "Эксклюзив"])
        for r in g:
            self.assertEqual((r["power_hp"], r["displacement_cc"], r["transmission"],
                              r["model_year_from"]), (147, 1499, "7DCT", None))
        self.assertFalse(any(r["model"] == "Iskra" for r in rows))
