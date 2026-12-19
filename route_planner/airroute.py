import csv, gzip, os, time, math, logging
from collections import defaultdict
from pathlib import Path
from threading import Lock, Thread
from heapq import heappush, heappop
from itertools import chain
import numpy as np
import shapely as sh
from shapely.ops import substring
from pyproj import Geod
from route_planner.air import fit, latest, project, gps
from route_planner.aqi import AQI_MODES

DATA = Path(__file__).resolve().parent / "data"
DISTANCE_ONLY = ("distance_only", 0, None, None, 1, 0, None)


def read(name):
    with (DATA / name).open(encoding="utf8") as f:
        return list(csv.DictReader(f))


def norm(s):
    return " ".join(s.lower().replace(",", " ").split())


places = defaultdict(set)
for row in read("addresses.csv") + read("kolkata20.csv"):
    for field in ("id", "address", "place", "osm"):
        if row.get(field):
            places[norm(row[field])].add(
                (float(row["latitude"]), float(row["longitude"]))
            )


# City-qualified demo addresses identify the exact CSV location even when an
# unqualified street address has multiple matches in the road dataset.
for row in read("kolkata20.csv"):
    places[norm(row["address"] + ", Kolkata")].add(
        (float(row["latitude"]), float(row["longitude"]))
    )


def resolve(value):
    if isinstance(value, str):
        found = places.get(norm(value))
        if found:
            if len(found) > 1:
                raise ValueError("Ambiguous address. Send a latitude,longitude pin.")
            value = next(iter(found))
        else:
            value = value.split(",")
    try:
        lat, lon = map(float, value)
    except (ValueError, TypeError):
        raise ValueError("Unknown address. Send latitude,longitude.")
    if not (
        -90 <= lat <= 90
        and -180 <= lon <= 180
        and Geod(ellps="WGS84").inv(88.3639, 22.5726, lon, lat)[2] <= 20000
    ):
        raise ValueError("Outside the 20 km Kolkata service area")
    return lat, lon


class Roads:
    def __init__(self):
        self.adj = defaultdict(list)
        self.ends = []
        wkts = []
        with gzip.open(DATA / "roads.tsv.gz", "rt") as f:
            for i, line in enumerate(f):
                u, v, wkt = line.strip().split("\t")
                u, v = int(u), int(v)
                self.ends.append((u, v))
                self.adj[u].append((v, i))
                wkts.append(wkt)
        self.lines = sh.from_wkt(np.asarray(wkts, dtype=object))
        del wkts
        self.tree = sh.STRtree(self.lines)
        self.length = sh.length(self.lines).tolist()
        self.mid = sh.get_coordinates(
            sh.line_interpolate_point(self.lines, 0.5, normalized=True)
        )
        self.snapshot = None
        self.started = 0
        self.refresh_lock = Lock()
        self.update_lock = Lock()
        self.step = -1

    def update(self, rows=None):
        mode = os.getenv("AIR_MODE", "demo")
        if rows is None and mode in ("shared_demo", "shared_cpcb"):
            snapshot = self.current()
            return dict(mode=snapshot[0], stations=snapshot[5], updated=snapshot[-1])

        with self.update_lock:
            if rows is not None:
                mode = "provided_aqi"
                expiry = math.inf
            elif os.getenv("AIR_MODE", "demo") == "demo":
                self.step = (self.step + 1) % 2
                rows = [
                    (r["latitude"], r["longitude"], r[f"aqi{self.step}"])
                    for r in read("demo_air.csv")
                ]
                mode = "simulated_aqi"
                expiry = math.inf
            else:
                if os.getenv("AIR_MODE") == "dynamo":
                    from route_planner.observations import fetch, get_store

                    rows = fetch(get_store())
                else:
                    rows = latest()
                expiry = min(r[3] for r in rows) + 10800
                mode = "openaq_pm25_ug_m3"
            self.snapshot = self.fit_snapshot(rows, mode, expiry, time.time())
            return dict(mode=mode, stations=len(rows), updated=self.snapshot[-1])

    def fit_snapshot(self, rows, mode, expiry, updated_at):
        model = fit(rows)
        scale = 100 if mode.startswith("openaq") or mode in AQI_MODES else 250
        return (mode, expiry, model, model.predict(self.mid).tolist(), scale, len(rows), updated_at)

    def shared_snapshot(self, *, cpcb):
        from route_planner.observations import fetch_cpcb_snapshot, fetch_demo_snapshot, get_store

        with self.update_lock:
            fetch_snapshot = fetch_cpcb_snapshot if cpcb else fetch_demo_snapshot
            shared = fetch_snapshot(get_store())
            if shared is None:
                return DISTANCE_ONLY
            mode, published_at, expiry, rows = shared
            if (self.snapshot is None or self.snapshot[0] != mode or self.snapshot[1] != expiry
                    or self.snapshot[5] != len(rows) or self.snapshot[-1] != published_at):
                self.snapshot = self.fit_snapshot(rows, mode, expiry, published_at)
            return self.snapshot

    def current(self):
        mode = os.getenv("AIR_MODE", "demo")
        if mode in ("shared_demo", "shared_cpcb"):
            return self.shared_snapshot(cpcb=mode == "shared_cpcb")

        with self.refresh_lock:
            live = mode != "demo"
            interval = 60 if mode == "dynamo" else 3600 if live else 300
            if (
                not self.snapshot or self.snapshot[0] != "provided_aqi"
            ) and time.time() - self.started >= interval:
                self.started = time.time()
                if mode == "dynamo":
                    try:
                        self.update()
                    except Exception:
                        logging.exception("Shared air data unavailable")
                elif live:
                    Thread(target=self.refresh, daemon=True).start()
                else:
                    self.update()
            snap = self.snapshot
            if snap and time.time() < snap[1]:
                return snap
            return DISTANCE_ONLY

    def refresh(self):
        try:
            self.update()
        except Exception:
            logging.exception("Air refresh failed")
            self.started = time.time() - 3300

    def snap(self, pin):
        p = sh.Point(project(pin[1], pin[0]))
        i = int(self.tree.nearest(p))
        line = self.lines[i]
        gap = p.distance(line)
        if gap > 250:
            raise ValueError(
                "No mapped driving road within 250 m. Supply a roadside pin."
            )
        point = line.interpolate(line.project(p))
        u, v = self.ends[i]
        edges = [i] + [
            j
            for end, j in self.adj.get(v, ())
            if end == u and self.lines[j].equals(line)
        ]
        return {j: self.lines[j].project(point) for j in edges}, dict(
            pin_latlon=pin, road_latlon=gps(point.x, point.y)[::-1], gap_m=round(gap, 1)
        )

    def paths(self, a, b, snap, weight):
        # Temporary links handle pins in the middle of a directed road.
        extra = defaultdict(list)
        for i, start in a.items():
            u, v = self.ends[i]
            extra[-1].append((v, i, start, self.length[i]))
            if start < 1e-6:
                extra[-1].append((u, i, 0, 0))
            if i in b and start <= b[i]:
                extra[-1].append((-2, i, start, b[i]))
        for i, end in b.items():
            u, v = self.ends[i]
            extra[u].append((-2, i, 0, end))
            if self.length[i] - end < 1e-6:
                extra[v].append((-2, i, end, end))
        values = snap[3]

        def search(*, minimize_peak=False, air_limit=math.inf, condition_weight=0):
            queue = [(0, -1)]
            best = {-1: 0}
            prev = {}
            while queue:
                cost, u = heappop(queue)
                if cost > best[u]:
                    continue
                if u == -2:
                    break
                roads = ((v, i, 0, self.length[i]) for v, i in self.adj.get(u, ()))
                for v, i, l, r in chain(roads, extra.get(u, ())):
                    length = r - l
                    air = values[i] if values is not None and length > 0 else 0
                    if air > air_limit:
                        continue
                    new = max(cost, air) if minimize_peak else cost + length * (1 + condition_weight * air)
                    if new < best.get(v, math.inf):
                        best[v] = new
                        prev[v] = (u, i, l, r)
                        heappush(queue, (new, v))
            if -2 not in prev:
                raise ValueError("No directed path between snapped roads")
            u = -2
            parts = []
            while u != -1:
                u, i, l, r = prev[u]
                if r > l:
                    parts.append((i, l, r))
            return best[-2], parts[::-1]

        _, shortest = search()
        if weight == 0 or values is None:
            return shortest, shortest
        if snap[0] in AQI_MODES:
            _, selected = search(condition_weight=weight / snap[4])
            return selected, shortest

        # Find the lowest achievable peak first, then the shortest route
        # under that ceiling. Later segments can erase a peak-penalty tiebreak.
        peak, _ = search(minimize_peak=True)
        _, cleanest = search(air_limit=peak)
        return cleanest, shortest

    def route(self, source, destination, weight=1, snapshot=None):
        if not 0 <= weight <= 5:
            raise ValueError("Weight must be between 0 and 5")
        a, origin = self.snap(resolve(source))
        b, target = self.snap(resolve(destination))
        snap = snapshot or self.current()
        mode, expiry, model, values, scale, count, updated = snap
        chosen, baseline = self.paths(a, b, snap, weight)

        def stats(parts):
            distance = sum(r - l for i, l, r in parts)
            total = sum((r - l) * values[i] for i, l, r in parts) if model else 0
            peak = round(max(values[i] for i, _, _ in parts), 2) if model is not None and parts else None
            return dict(
                distance_m=round(distance, 2),
                mean_air=round(total / distance, 2) if peak is not None else None,
                peak_air=peak,
                score=round((distance + weight * total / scale) / 1000, 5),
            )

        def geometry(parts):
            coords = []
            for i, l, r in parts:
                segment = substring(self.lines[i], l, r)
                coords.extend(list(segment.coords)[1 if coords else 0 :])
            return coords

        coords = geometry(chosen)
        if len(coords) < 2:
            raise ValueError("Both pins resolve to the same road position")
        line = sh.LineString(coords)
        marks = [*range(0, math.ceil(line.length), 1000), line.length]
        xy = [line.interpolate(m).coords[0] for m in marks]
        air = model.predict(xy).tolist() if model is not None else [None] * len(xy)
        nearest = (
            model.kneighbors(xy, n_neighbors=1)[0].ravel()
            if model is not None
            else [None] * len(xy)
        )
        checks = [
            dict(
                nearest_station_m=round(float(dist), 1) if dist is not None else None,
                at_m=round(m, 2),
                coordinates=gps(*p),
                air=round(v, 2) if v is not None else None,
                aqi=round(v, 2) if mode == "cpcb_aqi" and v is not None else None,
                aqi_subindex=round(v, 2) if mode == "cpcb_subindex" and v is not None else None,
                aqi_penalty=round(v / scale, 4) if mode in AQI_MODES and v is not None else None,
            )
            for m, p, v, dist in zip(marks, xy, air, nearest)
        ]
        points = [
            dict(
                label=(
                    "Pickup"
                    if i == 0
                    else "Drop" if i == len(checks) - 1 else f"{i} km"
                ),
                coordinates=c["coordinates"],
            )
            for i, c in enumerate(checks)
        ]
        direct = stats(baseline)
        direct["line"] = [gps(*p) for p in geometry(baseline)]
        result = stats(chosen)
        return dict(
            detour_m=round(result["distance_m"] - direct["distance_m"], 2),
            score_saved=round(direct["score"] - result["score"], 5),
            **result,
            shortest=direct,
            mode=mode,
            stations=count,
            updated=updated,
            origin=origin,
            target=target,
            checkpoints=checks,
            route=dict(lines=[[gps(*p) for p in coords]], points=points),
        )


_lock = Lock()
_roads = None


def roads():
    global _roads
    with _lock:
        if _roads is None:
            _roads = Roads()
        return _roads


def best_path(source, destination, weight=1):
    return roads().route(source, destination, weight)


def update_graph(rows=None):
    return roads().update(rows)


def compare(sources, destinations, weight=1):
    engine = roads()
    snap = engine.current()
    results = []
    for j, d in enumerate(destinations):
        options = []
        for i, s in enumerate(sources):
            item = dict(source=i, destination=j)
            try:
                p = engine.route(s, d, weight, snap)
                item.update(
                    score=p["score"],
                    distance_m=p["distance_m"],
                    shortest_m=p["shortest"]["distance_m"],
                    mean_air=p["mean_air"],
                    mode=p["mode"],
                )
            except ValueError as e:
                item["error"] = str(e)
            options.append(item)
        options.sort(key=lambda x: x.get("score", math.inf))
        for rank, item in enumerate(options, 1):
            if "error" not in item:
                item["rank"] = rank
        results.extend(options)
    return results


if __name__ == "__main__":
    rows = read("kolkata20.csv")
    a, b = (
        [r["id"] for r in rows if r["kind"] == kind]
        for kind in ("collection", "shelter")
    )
    with (DATA / "routes.csv").open("w") as f:
        writer = csv.DictWriter(
            f,
            fieldnames="source destination distance_m shortest_m mean_air score mode rank error".split(),
        )
        writer.writeheader()
        for r in compare(a, b):
            r.update(source=a[r["source"]], destination=b[r["destination"]])
            writer.writerow(r)
