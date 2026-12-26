import unittest
from src.autoit.import_csv import FIELDS, validate


class ValidationTests(unittest.TestCase):
    def setUp(self):
        self.row = [""] * len(FIELDS)
        self.row[0], self.row[2], self.row[6] = "Test", "Model", "Version"
        self.row[19:21] = ["https://example.org", "2026-01-01"]

    def test_null(self):
        self.assertIsNone(validate(self.row)["power_hp"])

    def test_invalid(self):
        for index, value in [(0, " "), (10, "-5"), (11, "0"), (14, "x"),
                             (19, "http://"), (20, "2026-02-30")]:
            with self.subTest(index=index), self.assertRaises(ValueError):
                row = self.row.copy()
                row[index] = value
                validate(row)

    def test_year_order(self):
        self.row[16:18] = ["2026", "2025"]
        with self.assertRaises(ValueError):
            validate(self.row)

    def test_missing_column(self):
        with self.assertRaises(ValueError):
            validate(self.row[:-1])
