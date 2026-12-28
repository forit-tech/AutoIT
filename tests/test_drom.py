import json
import tempfile
import unittest
from pathlib import Path

from src.autoit.autodata.drom import parse, process


def fixture(number, rows):
    cells = "".join(f"<tr><td>{key}</td><td>{value}</td></tr>" for key, value in rows)
    return f"""<meta charset="utf-8"><meta property="og:url"
        content="https://www.drom.ru/catalog/test/car/{number}/">
        <h1>Test</h1><table class="b-table">
        <tr><td>Название комплектации</td><td>Base</td></tr>{cells}</table>""".encode()


class DromTests(unittest.TestCase):
    def test_equipment(self):
        data = parse(fixture(1, [('A', '<svg><use xlink:href="#yes"></use></svg>'),
                                 ('B', ''), ('C', '—'), ('D', 'опция'),
                                 ('E', '<svg><use href="#unknown"></use></svg>')]))
        specs = data['specifications']
        self.assertIs(specs['A'], True)
        self.assertIsNone(specs['B'])
        self.assertEqual(specs['C'], '—')
        self.assertEqual(specs['D'], 'опция')
        self.assertIsNone(specs['E'])

    def test_values(self):
        data = parse(fixture(2, [('Расход топлива в смешанном цикле, л/100 км', '6,8'),
                                 ('Передние колеса', '215/55 R17 <a href="/shina/test/">Отзывы</a>'),
                                 ('Максимальная мощность, л.с. (кВт) при об./мин.', '200 (147) / 6600')]))
        self.assertEqual(data['specifications']['Передние колеса'], '215/55 R17')
        self.assertEqual(data['normalized'], dict(combined_l_100km=6.8, power_hp=200,
                                                  power_kw=147, power_rpm=6600))

    def test_repeated_key(self):
        data = parse(fixture(3, [('A', '1'), ('A', '2')]))
        self.assertEqual(data['specifications']['A'], '1')
        self.assertEqual(data['duplicates'][0]['value'], '2')

    def test_batch(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            out = path / 'out'
            (path / '0.html').write_bytes(b'<h1>Not a car</h1>')
            for number in [1, 2]:
                (path / f'{number}.html').write_bytes(fixture(number, [('A', 'B')]))
            for _ in range(2):
                self.assertEqual(process(path, out), 1)
            self.assertEqual(sorted(json.loads(f.read_bytes())['source_id']
                                    for f in out.glob('*.json')), ['1', '2'])
