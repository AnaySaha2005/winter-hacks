from backend.airroute import best_path, update_graph, resolve, compare, roads
from backend.planner import app
from fastapi.testclient import TestClient
import pytest


def test_free_pins():
    c = TestClient(app)
    t = dict(source=[22.5726, 88.3639], destination=[22.5003, 88.3719])
    r = c.post("/path", json=t)
    print(r.text[:230])
    assert r.status_code == 200
    p = r.json()
    assert p["distance_m"] >= p["shortest"]["distance_m"] > 0
    assert [x["at_m"] for x in p["checkpoints"][:-1]] == list(
        range(0, int(p["distance_m"]), 1000)
    )
    assert c.post("/path", json=dict(t, source=[20, 80])).status_code == 422
    assert c.post("/path", json=dict(t, weight=-1)).status_code == 422


def test_demo():
    a = best_path("14 Sudder Street", "2 Duff Street")
    update_graph()
    b = best_path("C01", "S02")
    print(a["distance_m"], b["distance_m"])
    assert a["route"] != b["route"]
    assert a["shortest"]["distance_m"] == b["shortest"]["distance_m"]
    assert len(compare(["C01", "C02"], ["S01", "S02", "S03"])) == 6
    assert best_path("C01", "S02", 0)["distance_m"] == a["shortest"]["distance_m"]


def test_bad_address():
    for address in ["92 Shyama Prasad Mukherjee Road", "unknown", "nan,88"]:
        with pytest.raises(ValueError):
            resolve(address)


def test_same_edge():
    from backend.airroute import gps

    g = roads()
    for i, line in enumerate(g.lines):
        if line.length > 100:

            def pin(f):
                return gps(*line.interpolate(f, normalized=True).coords[0])[::-1]

            assert (
                abs(best_path(pin(0.2), pin(0.8), 0)["distance_m"] - line.length * 0.6)
                < 0.1
            )
            break


def test_live(monkeypatch):
    from backend import air
    from datetime import datetime, timezone

    class Result:
        def __init__(self, x):
            self.x = x

        def raise_for_status(self):
            pass

        def json(self):
            return dict(results=self.x)

    def get(url, **kw):
        if url.endswith("/latest"):
            return Result(
                [
                    dict(
                        sensorsId=4,
                        value=32,
                        datetime=dict(utc=datetime.now(timezone.utc).isoformat()),
                    )
                ]
            )
        return Result(
            [
                dict(
                    id=1,
                    coordinates=dict(latitude=22.55, longitude=88.35),
                    sensors=[dict(id=4, parameter=dict(name="pm25", units="µg/m³"))],
                )
            ]
        )

    monkeypatch.setenv("OPENAQ_API_KEY", "fixture")
    monkeypatch.setattr(air.requests, "get", get)
    assert air.latest()[0][:3] == (22.55, 88.35, 32)
