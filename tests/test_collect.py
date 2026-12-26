import unittest
from unittest.mock import patch
from src.autoit.autodata import normalize, identity
from src.autoit.autodata.collect import prepare, read_csv, signature, run

HEADER = ("Model year,Make,Model,Vehicle class,Engine size (L),Cylinders,Transmission,Fuel type,"
          "City (L/100 km),Highway (L/100 km),Combined (L/100 km),Combined (mpg),CO2 emissions (g/km)\n")
LINE = "2024,Example,Test AWD,Compact,1.8,4,AS8,X,9,7,8,35,180\n"


class CollectionTests(unittest.TestCase):
    def setUp(self):
        self.rows = read_csv((HEADER+LINE).encode())
        self.meta = ("2026-01-01","https://example.org/csv")

    def batch(self,rows):
        return next(prepare("2015",rows,self.meta,"revision",0))

    def test_conflicting_metrics(self):
        changed = self.rows[0] | {"Combined (L/100 km)":"7.9","Model":" test AWD "}
        self.assertEqual(signature(changed),signature(self.rows[0]))
        items,review = self.batch(self.rows+[changed])
        self.assertFalse(items)
        self.assertEqual(len(review),2)

    def test_units_market_and_provenance(self):
        item = self.batch(self.rows)[0][0]
        self.assertEqual(item.raw["record"]["Combined (L/100 km)"],"8")
        self.assertEqual(item.raw["sha256"],"revision")
        row = normalize(item.fields)
        self.assertIsNone(row["displacement_cc"])
        self.assertNotEqual(identity(row),identity(row | {"market_region":"RU"}))
        self.assertNotEqual(identity(row),identity(row | {"model_year_from":2023}))

    def test_invalid_fuel(self):
        row = self.rows[0] | {"Combined (L/100 km)":"n/a"}
        self.assertEqual(self.batch([row])[1][0][1],"invalid")

    def test_encoding(self):
        encoded = (HEADER+LINE.replace("AWD","Coupé")).encode("cp1252")
        self.assertEqual(read_csv(encoded)[0]["Model"],"Test Coupé")
        with self.assertRaises(ValueError):
            read_csv(b"<html>")

    def test_reference_not_vehicle(self):
        with patch("src.autoit.autodata.collect.references",return_value=("a",[{"id":"Q1"}],None)):
            result = run(None,"wikidata")
            self.assertEqual(result["added"],0)
            self.assertEqual(result["received"],1)

