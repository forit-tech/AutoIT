"""Discover catalog links in saved HTML only. No HTTP requests."""
import argparse
import json
import re
from collections import deque
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup


def catalog_url(url, brand=None):
    """Return a canonical URL and page type for a supported catalog route."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    if parts.scheme != "https" or parts.netloc.lower() not in ("www.drom.ru", "drom.ru"):
        return None
    match = re.fullmatch(r"/catalog(?:/([a-z0-9_-]+)(?:/([a-z0-9_-]+)"
                         r"(?:/(g_[0-9]+_[0-9]+|[0-9]+))?)?)?/?", parts.path)
    if not match:
        return None
    make, model, leaf = match.groups()
    if brand and make and make != brand.casefold():
        return None
    if leaf:
        kind = "generation" if leaf.startswith("g_") else "version"
    else:
        kind = "model" if model else "brand" if make else "catalog"
    return "https://www.drom.ru" + parts.path.rstrip("/") + "/", kind


def discover(folder, start, brand=None):
    root = catalog_url(start, brand)
    if not root:
        raise ValueError("Invalid catalog URL or brand mismatch")
    pages = {}
    for path in sorted(folder.glob("*.html")):
        soup = BeautifulSoup(path.read_bytes(), "html.parser")
        meta = soup.select_one('meta[property="og:url"][content]')
        page = catalog_url(meta["content"], brand) if meta else None
        if not page:
            continue
        url, kind = page
        if url in pages:
            raise ValueError(f"Multiple snapshots for {url}")
        pages[url] = []
        if kind == "version":
            continue
        for link in soup.select("a[href]"):
            href = link["href"].strip()
            if not href or href.startswith(("#", "?")):
                continue
            try:
                child = catalog_url(urljoin(url, href), brand)
            except ValueError:
                continue
            if not child or child[0] == url:
                continue
            # Version URLs are siblings of generation pages under the model.
            if kind == "generation":
                if child[1] != "version" or child[0].rsplit("/", 2)[0] != url.rsplit("/", 2)[0]:
                    continue
            elif not child[0].startswith(url):
                continue
            pages[url].append(child)
    if root[0] not in pages:
        raise ValueError("Missing HTML snapshot for start URL")
    queue = deque([root])
    visited = set()
    result = []
    while queue:
        url, kind = queue.popleft()
        if url in visited:
            continue
        visited.add(url)
        result.append(dict(url=url, kind=kind, saved=url in pages))
        queue.extend(pages.get(url, []))
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--input", type=Path, required=True)
    cli.add_argument("--start", required=True)
    cli.add_argument("--brand")
    args = cli.parse_args()
    try:
        print(json.dumps(discover(args.input, args.start, args.brand), indent=2))
    except (ValueError, OSError) as exc:
        cli.error(str(exc))
