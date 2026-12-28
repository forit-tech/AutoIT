import tempfile
import unittest
from pathlib import Path

from src.autoit.autodata.discovery import catalog_url, discover


class DiscoveryTests(unittest.TestCase):
    def test_graph(self):
        root = "https://www.drom.ru/catalog/"
        pages = {
            "": ["toyota/", "bmw/", "https://example.com/catalog/toyota/"],
            "toyota/": ["camry/", "../", "camry/#comments"],
            "toyota/camry/": ["g_2020_12891/", "g_2020_12891/?utm_source=test"],
            "toyota/camry/g_2020_12891/": ["../332487/", "../332487/#x", "../332940/", "../test/"],
            "toyota/camry/332487/": ["../333/"],
        }
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            for i, (path, links) in enumerate(pages.items()):
                html = f'<meta property="og:url" content="{root}{path}">'
                html += ''.join(f'<a href="{link}">test</a>' for link in links)
                (folder / f"{i}.html").write_text(html, encoding="utf-8")
            result = discover(folder, root, "Toyota")
            self.assertEqual([r["kind"] for r in result],
                             ["catalog", "brand", "model", "generation", "version", "version"])
            self.assertEqual([r["url"] for r in result if not r["saved"]], [root+"toyota/camry/332940/"])
            with self.assertRaises(ValueError):
                discover(folder, root + "bmw/")

    def test_foreign_and_unrelated(self):
        for url in ["https://drom.ru.example.org/catalog/", "https://drom.ru/ads/",
                    "https://drom.ru/catalog/toyota/camry/photos/", "file:///catalog/"]:
            self.assertIsNone(catalog_url(url))
