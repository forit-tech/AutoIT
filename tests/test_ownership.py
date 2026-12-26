import unittest
from decimal import Decimal

from pydantic import ValidationError
from src.autoit.ownership import Scenario, calculate


def sample():
    return dict(years=1, annual_km=10000, cars=[
        dict(modification_id=i, purchase=1000000, consumption=8, fuel_price=60,
             maintenance=10000, insurance=15000, tax=2000, repair=4000, other=1000,
             resale=700000) for i in (1, 2)])


class OwnershipTests(unittest.TestCase):
    def test_horizons(self):
        for years in (1, 3, 5):
            data = sample()
            data["years"] = years
            data["cars"][1]["resale"] += 100
            first, second = calculate(Scenario(**data))["results"]
            self.assertEqual(first["components"]["fuel"], 48000 * years)
            self.assertEqual(first["total_outflow"], 1000000 + 80000 * years)
            self.assertEqual(first["net_cost"], 300000 + 80000 * years)
            self.assertEqual(first["per_year"], 300000 // years + 80000)
            self.assertEqual(second["difference"], -100)
        self.assertEqual(first["per_month"], Decimal("11666.67"))
        self.assertEqual(first["per_km"], 14)

    def test_zero(self):
        data = sample()
        data["annual_km"] = 0
        data["cars"][0]["repair"] = 0
        r = calculate(Scenario(**data))["results"][0]
        self.assertIsNone(r["per_km"])
        self.assertEqual(r["net_cost"], 328000)

    def test_missing(self):
        data = sample()
        del data["cars"][0]["resale"]
        del data["cars"][1]["tax"]
        a, b = calculate(Scenario(**data))["results"]
        self.assertEqual(a["total_outflow"], 1080000)
        self.assertIsNone(a["net_cost"])
        self.assertIsNone(b["total_outflow"])
        self.assertEqual(b["known_outflow"], 1078000)
        self.assertIsNone(b["difference"])

    def test_bad_values(self):
        for value in (-1, "NaN", "Infinity", "1.001", "oops", True):
            d = sample()
            d["cars"][0]["tax"] = value
            with self.subTest(value=value), self.assertRaises(ValidationError):
                Scenario(**d)
        for change in (dict(years=2), dict(annual_km=-1), dict(cars=[]),
                       dict(cars=[sample()["cars"][0]]*2)):
            with self.assertRaises(ValidationError):
                Scenario(**(sample() | change))
