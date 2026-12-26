import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch, MagicMock
from urllib.error import HTTPError

from src.autoit.autodata import canada as ca, normalize


def fixture(i):
    return {"_id": i, "Model year": 2024, "Make": "Test", "Model": "Fixture AWD",
            "Fuel type": "Z", "Transmission": "AS8", "Vehicle class": "Test",
            "Engine size (L)": "2.0", "Cylinders": 4}


class CanadaTests(unittest.TestCase):
    def test_precision(self):
        item = ca.convert(fixture(1), "2026-01-01")
        row = normalize(item.fields)
        self.assertIsNone(row["displacement_cc"])
        self.assertIsNone(row["power_hp"])
        self.assertEqual(row["transmission"], "8AT")
        self.assertEqual(row["drivetrain"], "Полный")
        self.assertEqual(row["market_region"], "CA")
        other = normalize(item.fields | dict(engine="2gr-fe", generation_code="ii facelift",
                            body_type="Sedan", fuel_type="phev", brand="тойота"))
        self.assertEqual([other[k] for k in ("engine","generation_code","body_type","fuel_type","brand")],
                         ["2GR-FE","II FL","седан","PHEV","Toyota"])

    def test_resume_cache(self):
        with TemporaryDirectory() as folder, patch.object(ca, "request") as fetch:
            fetch.side_effect = [{"total":101,"records":[fixture(i) for i in range(101,1,-1)]},
                                 {"total":101,"records":[fixture(1)]}]
            for _ in range(2):
                pages = list(ca.batches(2, 99, Path(folder)))
                self.assertEqual([p.items[0].raw["record"]["_id"] for p in pages], [2,1])
            self.assertEqual(fetch.call_count, 2)

    def test_retry(self):
        with patch.object(ca.time, "sleep") as sleep, patch.object(ca, "urlopen") as get:
            reply = MagicMock()
            reply.__enter__.return_value.read.return_value = b'{"success":true,"result":123}'
            get.side_effect = [HTTPError("test",429,"",{"Retry-After":"9"},None), reply]
            self.assertEqual(ca.request(0),123)
            sleep.assert_any_call(9)
            get.side_effect = HTTPError("test",403,"",{},None)
            with self.assertRaises(HTTPError):
                ca.request(0)
            self.assertEqual(get.call_count,3)

    def test_pdf_metadata(self):
        for key in ca.SOURCES:
            if ca.SOURCES[key].path.exists():
                item = ca.pdf(key).items[0]
                self.assertGreater(item.raw["page"],0)
                self.assertEqual(item.raw["sha256"],ca.SOURCES[key].digest)

