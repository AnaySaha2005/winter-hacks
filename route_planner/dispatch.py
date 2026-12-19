"""Freeze one air snapshot per matching job, including inventory retries."""

import os
from dataclasses import dataclass
from route_planner.airroute import roads
from backend.road_distance import NoRoadRoute, RoadDistances


@dataclass(frozen=True)
class Estimate:
    meters: int
    score: float
    mode: str


def measurement(region):
    if os.getenv("ROUTE_ENGINE", "kolkata") == "aws":
        return RoadDistances(region).measure
    graph = roads()
    snapshot = graph.current()

    def measure(points):
        try:
            result = graph.route(
                points[0].position, points[-1].position, snapshot=snapshot
            )
        except ValueError as e:
            raise NoRoadRoute(str(e)) from e
        return Estimate(round(result["distance_m"]), result["score"], result["mode"])

    return measure
