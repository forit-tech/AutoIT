import unittest

from src.autoit.autodata import CSVLoader, Observation, ingest, normalize
from src.autoit.import_csv import SAMPLE


class AutoDataTests(unittest.TestCase):
    def setUp(self):
        self.fields = next(CSVLoader("sample", SAMPLE).records()).fields

    def test_units(self):
        row = normalize(self.fields | dict(brand="лада", model="Искра", power_hp="78 кВт",
                        engine="1,6 L", displacement_cc="1,598 л", transmission="5 mt",
                        drivetrain="FWD", generation_code="ii"))
        self.assertEqual([row[k] for k in "brand model power_hp engine displacement_cc transmission drivetrain generation_code".split()],
                         ["LADA", "Iskra", 106, "1.6 л", 1598, "5MT", "Передний", "II"])

    def test_unknown(self):
        self.assertIsNone(normalize(self.fields)["displacement_cc"])
        for value in ("0", "100 hp", "1.4", "-5"):
            with self.assertRaises(ValueError):
                normalize(self.fields | {"power_hp": value})

    def test_dry(self):
        fields = self.fields

        class Local:
            provider = "fixture"

            def records(self):
                for power in ("90", "90", "91"):
                    yield Observation({"power": power}, fields | {"power_hp": power})

        self.assertEqual(ingest(Local()), dict(records=3, duplicates=1, conflicts=1,
                                               versions=1, sources=0))
