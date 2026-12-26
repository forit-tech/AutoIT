"""Вызывается из check_postgres.py только на временном кластере."""
import json
import os
import socket
import subprocess
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, build_opener


def check_http(root, pg_port, password, expanded=False, large=False):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = dict(os.environ, AUTOIT_DB_PASSWORD=password, AUTOIT_DB_PORT=str(pg_port),
               AUTOIT_HTTP_PORT=str(port))
    server = subprocess.Popen([sys.executable, "-m", "src.autoit.api"], cwd=root, env=env)
    client = build_opener(ProxyHandler({}))
    base = f"http://127.0.0.1:{port}"

    def get(path="/api/modifications", **params):
        with client.open(base + path + "?" + urlencode(params), timeout=5) as response:
            return json.load(response)

    try:
        for _ in range(100):
            if server.poll() is not None:
                raise RuntimeError("API не запустился")
            try:
                health = get("/health")
                break
            except URLError:
                time.sleep(0.1)
        else:
            raise TimeoutError("API")
        assert health == {"status": "ok", "read_only": True}
        assert "/api/modifications" in get("/openapi.json")["paths"]
        with client.open(base + "/docs", timeout=5) as docs:
            assert b"SwaggerUIBundle" in docs.read()
        for path, marker in [("/", b"/assets/catalog.js"), ("/assets/catalog.css", b"@media"),
                             ("/assets/catalog.js", b"/api/modifications")]:
            with client.open(base + path, timeout=5) as response:
                assert marker in response.read()
        options = get("/api/filter-options")
        assert all(len(v) == len(set(v)) and all(v) for v in options.values())
        if large=="scale":
            data = get("/api/catalog/stats")
            assert data["modifications"] == get()["total"] > 20000
            assert get(market_region="CA")["total"] == data["markets"]["CA"]
            assert get(market_region="RU")["total"] == 0
            assert get("/api/catalog/runs")[0]["status"] == "done"
            assert get("/api/catalog/unmatched")
            assert isinstance(get("/api/catalog/conflicts"),list)
            print("Scale HTTP OK")
            return
        if large:
            assert get()["total"] == 1513
            assert get(brand="Toyota")["total"] > 0
            print("Large HTTP OK")
            return
        if expanded:
            from urllib.request import Request
            from test_ownership import sample
            data = sample()
            items = get()["items"]
            assert all(v["sources"] for v in items)
            for car, item in zip(data["cars"], items):
                car["modification_id"] = item["modification_id"]

            def simulate():
                req = Request(base + "/api/ownership", data=json.dumps(data).encode(),
                              headers={"Content-Type": "application/json"})
                with client.open(req, timeout=5) as reply:
                    return json.load(reply)

            for years in (1, 3, 5):
                data["years"] = years
                assert float(simulate()["results"][0]["net_cost"]) == 300000 + 80000 * years
            data["cars"][0]["repair"] = -1
            try:
                simulate()
            except HTTPError as exc:
                assert exc.code == 422
            else:
                raise AssertionError("negative repair accepted")
            print("Ownership HTTP OK")
            expected = {"5MT": 2, "6MT": 1, "AT": 2, "MT": 1, "7DCT": 7}
            assert set(options["transmission"]) == set(expected)
            assert set(options["brand"]) == {"LADA", "Geely", "HAVAL"}
            assert set(options["model"]) == {"Iskra", "Vesta", "Coolray", "Jolion"}
            assert get()["total"] == 13
            for box, count in expected.items():
                result = get(transmission=box)
                assert result["total"] == count and all(v["transmission"] == box for v in result["items"])
            print("Filter options OK", expected)
            return
        assert get(min_power=100)["total"] == 2
        assert get(transmission="AT")["total"] == 1
        assert get()["total"] == 3
        assert set(options["transmission"]) == {"5MT", "6MT", "AT"}
        assert options["fuel_type"] == options["drivetrain"] == []
        result = get(brand="lada", model="iskra", body_type="седан", min_power=106, max_power=106)
        assert result["total"] == 2
        assert all(v["fuel_type"] is None for v in result["items"])
        assert get(transmission="at")["total"] == 1
        assert get(fuel_type="unknown")["total"] == get(drivetrain="unknown")["total"] == 0
        assert get(brand="LADA' OR TRUE --")["total"] == 0
        assert [v["power_hp"] for v in get(sort="power_hp", order="desc")["items"]] == [106, 106, 90]
        assert get(sort="power_hp", page_size=1)["items"][0]["power_hp"] == 90
        assert get(page_size=1, page=2)["items"] == get()["items"][1:2]
        assert get(page=4, page_size=1)["items"] == [] and get(page=4, page_size=1)["total"] == 3
        for invalid in (dict(sort="bad"), dict(order="bad"), dict(page=0), dict(page_size=101),
                        dict(min_power=110, max_power=90), dict(min_power=-1), dict(typo="x")):
            try:
                get(**invalid)
            except HTTPError as exc:
                assert exc.code == 422
            else:
                raise AssertionError(invalid)
        print("HTTP OK — health, read-only, docs, filters, NULL, sort, pages, 422")
    finally:
        server.terminate()
        server.wait(timeout=10)


