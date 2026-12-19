from route_planner.airroute import Roads, best_path, update_graph, resolve, compare, roads
from route_planner.planner import app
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


def test_cleanest_route_avoids_high_aqi_even_when_the_detour_is_longer():
    graph = Roads.__new__(Roads)
    graph.ends = [(0, 1), (1, 4), (1, 2), (2, 4), (4, 5), (1, 4)]
    graph.length = [1, 10, 40, 40, 1, 90]
    graph.adj = {0: [(1, 0)], 1: [(4, 1), (2, 2), (4, 5)], 2: [(4, 3)], 4: [(5, 4)]}
    snapshot = ("test", float("inf"), None, [5, 120, 10, 10, 5, 10], 250, 1, 0)

    chosen, shortest = graph.paths({0: 0}, {4: 1}, snapshot, weight=1)
    assert [edge for edge, _, _ in chosen] == [0, 2, 3, 4]
    assert [edge for edge, _, _ in shortest] == [0, 1, 4]
    distance_only, _ = graph.paths({0: 0}, {4: 1}, snapshot, weight=0)
    assert distance_only == shortest


@pytest.mark.parametrize("mode,scale", [("visibility_and_haze", 1), ("cpcb_aqi", 100)])
def test_live_route_balances_distance_and_penalty(mode, scale):
    graph = Roads.__new__(Roads)
    graph.ends = [(0, 1), (1, 4), (1, 2), (2, 4), (4, 5)]
    graph.length = [1, 10, 15, 15, 1]
    graph.adj = {0: [(1, 0)], 1: [(4, 1), (2, 2)], 2: [(4, 3)], 4: [(5, 4)]}
    penalties = [0, 4 * scale, 0.1 * scale, 0.1 * scale, 0]
    snapshot = (mode, float("inf"), None, penalties, scale, 1, 0)

    chosen, shortest = graph.paths({0: 0}, {4: 1}, snapshot, weight=1)
    assert [edge for edge, _, _ in chosen] == [0, 2, 3, 4]
    assert [edge for edge, _, _ in shortest] == [0, 1, 4]

    penalties[1] = scale
    chosen, _ = graph.paths({0: 0}, {4: 1}, snapshot, weight=1)
    assert chosen == shortest


def test_bad_address():
    for address in ["92 Shyama Prasad Mukherjee Road", "unknown", "nan,88"]:
        with pytest.raises(ValueError):
            resolve(address)


def test_same_edge():
    from route_planner.airroute import gps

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
    from route_planner import air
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


def test_visibility_penalty_prioritizes_low_visibility_over_particle_concentration():
    import numpy as np
    from route_planner.air import project
    from route_planner.visibility import VisibilityPenalty

    clear = (22.55, 88.35)
    foggy = (22.60, 88.35)
    sources = {
        "visibility": [(*clear, 10000), (*foggy, 150)],
        "precipitation": [(*clear, 0), (*foggy, 5)],
        "pm25": [(*clear, 150), (*foggy, 20)],
        "pm10": [(*clear, 220), (*foggy, 35)],
    }
    model = VisibilityPenalty(sources)
    coordinates = np.array([project(lon, lat) for lat, lon in (clear, foggy)])
    penalties = model.predict(coordinates)
    assert penalties[1] > penalties[0]
    assert model.weather.predict(coordinates) == pytest.approx([10000, 150])


def test_weather_reads_visibility_and_precipitation_in_provider_units(monkeypatch):
    from route_planner import visibility

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return [{
                "latitude": 22.6, "longitude": 88.4,
                "hourly_units": {"visibility": "m", "precipitation": "mm"},
                "hourly": {"time": [18000], "visibility": [1200], "precipitation": [3.5]},
            }]

    monkeypatch.setattr(visibility.requests, "get", lambda *args, **kwargs: Response())
    assert visibility.latest_weather() == {
        "visibility": [(22.6, 88.4, 1200, 18000)],
        "precipitation": [(22.6, 88.4, 3.5, 18000)],
    }


def test_cpcb_interpolates_breakpoints_and_requires_monitoring_coverage():
    from route_planner.aqi import station_aqi, subindex

    assert subindex("pm25", 45) == pytest.approx(75)
    assert subindex("pm10", 100) == pytest.approx(100)
    assert subindex("pm25", 500) == 500

    now = 30 * 3600
    history = {
        "pm25": [(now - i * 3600, 45) for i in range(16)],
        "pm10": [(now - i * 3600, 100) for i in range(16)],
        "no2": [(now - i * 3600, 80) for i in range(15)],
        "co": [(now - i * 3600, 2) for i in range(7)],
    }
    assert station_aqi(history, now) == (100, False, now)
    history["no2"].append((now - 15 * 3600, 80))
    assert station_aqi(history, now) == (100, True, now)
