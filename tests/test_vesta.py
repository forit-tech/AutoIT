import unittest
from datetime import date
from src.autoit.vesta_pdf import PDF, extract, parse_pdf


class VestaTests(unittest.TestCase):
    def setUp(self):
        # Синтетические строки проверяют разбор значений независимо от реального каталога.
        self.lines = [(391,414,"LADA Vesta"), (597,414,"LADA Vesta Cross"),
                      (115,427,"Тип кузова/количество дверей"), (391,427,"тест, седан / 4"),
                      (140,488,"Двигатель 11111 1,3 л/16 кл., 70 кВт (95 л.с.), 5МТ"),
                      (140,501,"Двигатель 22222 EVO, 1,9 л, 16-кл, 95 кВт (129 л.с.), AT"),
                      (339,485,"•"), (442,498,"•"), (545,485,"•")]

    def test_values_from_text(self):
        rows = extract(self.lines, date.today())
        self.assertEqual([r[11:13] for r in rows], [["95","5MT"], ["129","AT"]])
        self.assertTrue(all(len(r) == 22 and not r[10] for r in rows))

    def test_reject_changed_layout(self):
        for i in range(8):
            with self.subTest(i=i), self.assertRaises(ValueError):
                extract(self.lines[:i] + self.lines[i+1:], date.today())

    @unittest.skipUnless(PDF.exists(), "Локальная брошюра отсутствует")
    def test_real_table(self):
        rows = parse_pdf(PDF, date.today())
        self.assertEqual([(r[8], r[11], r[12], r[15]) for r in rows],
                         [("21129 · 1,6 л", "106", "5MT", "седан"),
                          ("21179 EVO · 1,8 л", "122", "AT", "седан")])
