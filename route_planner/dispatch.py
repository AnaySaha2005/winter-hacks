"""Freeze one air snapshot per matching job, including inventory retries."""

import os
from dataclasses import dataclass
from route_planner.airroute import roads
from backend.road_distance import NoRoadRoute, RoadDistances
from route_planner.saved_routes import pack_plan


@dataclass(frozen=True)
class Estimate:
    meters: int
    score: float
    mode: str
    plan: str | None = None


def estimate_plan(plan):
    return Estimate(round(plan["distance_m"]), plan["score"], plan["mode"], pack_plan(plan))


def measurement(region):
    if os.getenv("ROUTE_ENGINE", "kolkata") == "aws":
        engine = RoadDistances(region)
        return lambda points: estimate_plan(engine.plan(points))
    graph = roads()
    snapshot = graph.current()

    def measure(points):
        try:
            result = graph.route(
                points[0].position, points[-1].position, snapshot=snapshot
            )
        except ValueError as e:
            raise NoRoadRoute(str(e)) from e
        return estimate_plan(result)

    return measure
