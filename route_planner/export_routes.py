"""Export all collection/shelter pairs and their checkpoint estimates from one snapshot."""

import csv, json
from route_planner.airroute import DATA, roads, read


def export():
    graph = roads()
    snapshot = graph.current()
    rows = read("kolkata20.csv")

    def group(kind):
        values = [r for r in rows if r["kind"] == kind]
        with (DATA / (kind + "s.csv")).open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(values)
        return values

    sources = group("collection")
    targets = group("shelter")
    with (DATA / "routes.csv").open("w", newline="") as rf, (
        DATA / "checkpoints.csv"
    ).open("w", newline="") as cf:
        routes = csv.DictWriter(
            rf,
            fieldnames="source destination rank mode distance_m shortest_m detour_m mean_air shortest_mean_air score shortest_score score_saved origin_gap_m destination_gap_m error".split(),
        )
        routes.writeheader()
        checks = csv.writer(cf)
        checks.writerow(
            "source destination index at_m latitude longitude estimate aqi_penalty mode nearest_station_m".split()
        )
        for target in targets:
            options = []
            for source in sources:
                a, b = source["id"], target["id"]
                item = dict(source=a, destination=b)
                options.append(item)
                try:
                    p = graph.route(a, b, snapshot=snapshot)
                except ValueError as err:
                    item["error"] = str(err)
                    continue
                if (a, b) == ("C01", "S02"):
                    (DATA / "example.json").write_text(json.dumps(p, indent=2))
                item.update(
                    {
                        k: p[k]
                        for k in [
                            "mode",
                            "distance_m",
                            "detour_m",
                            "mean_air",
                            "score",
                            "score_saved",
                        ]
                    }
                )
                item.update(
                    shortest_m=p["shortest"]["distance_m"],
                    shortest_mean_air=p["shortest"]["mean_air"],
                    shortest_score=p["shortest"]["score"],
                    origin_gap_m=p["origin"]["gap_m"],
                    destination_gap_m=p["target"]["gap_m"],
                )
                for index, c in enumerate(p["checkpoints"]):
                    x, y = c["coordinates"]
                    checks.writerow(
                        [
                            a,
                            b,
                            index,
                            c["at_m"],
                            round(y, 7),
                            round(x, 7),
                            c["air"],
                            c["aqi_penalty"],
                            p["mode"],
                            c["nearest_station_m"],
                        ]
                    )
            for rank, item in enumerate(
                sorted(options, key=lambda v: v.get("score", float("inf"))), 1
            ):
                if "error" not in item:
                    item["rank"] = rank
                routes.writerow(item)


if __name__ == "__main__":
    export()
