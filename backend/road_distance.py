import re

import boto3
from botocore.config import Config

from backend.models import RoutePoint


class NoRoadRoute(ValueError):
    """An address could not be located or the provider found no driving route."""


class RoadDistances:
    def __init__(self, region: str):
        config = Config(connect_timeout=3, read_timeout=10, retries={"mode": "standard", "total_max_attempts": 2})
        self.places = boto3.client("geo-places", region_name=region, config=config)
        self.routes = boto3.client("geo-routes", region_name=region, config=config)
        self.positions: dict[str, list[float] | None] = {}

    def position(self, value: str) -> list[float]:
        if value not in self.positions:
            coordinates = re.fullmatch(r"([+-]?(?:\d+(?:\.\d+)?|\.\d+))\s*,\s*([+-]?(?:\d+(?:\.\d+)?|\.\d+))", value)
            if coordinates:
                latitude, longitude = map(float, coordinates.groups())
                position = [longitude, latitude] if abs(latitude) <= 90 and abs(longitude) <= 180 else None
            else:
                results = self.places.geocode(QueryText=value, MaxResults=1).get("ResultItems", [])
                position = results[0].get("Position") if results else None
            self.positions[value] = position
        position = self.positions[value]
        if position is None:
            raise NoRoadRoute("A route point could not be located.")
        return position

    def calculate(self, points: list[RoutePoint], *, geometry: bool):
        if len(points) < 2:
            raise NoRoadRoute("A route needs a source and a destination.")
        positions = [self.position(point.position) for point in points]
        options = {
            "Origin": positions[0], "Destination": positions[-1], "TravelMode": "Car",
            "OptimizeRoutingFor": "ShortestRoute", "LegAdditionalFeatures": ["Summary"],
        }
        if geometry:
            options["LegGeometryFormat"] = "Simple"
        if len(positions) > 2:
            options["Waypoints"] = [{"Position": position, "PassThrough": True} for position in positions[1:-1]]
        routes = self.routes.calculate_routes(**options).get("Routes", [])
        if not routes:
            raise NoRoadRoute("No driving route was found.")
        distance = routes[0].get("Summary", {}).get("Distance")
        if type(distance) is not int or distance < 0:
            raise RuntimeError("Amazon Location did not return a route distance.")
        return routes[0], positions, distance

    def measure(self, points: list[RoutePoint]) -> int:
        return self.calculate(points, geometry=False)[2]

    def plan(self, points: list[RoutePoint]):
        route, positions, distance = self.calculate(points, geometry=True)
        lines = [
            line for leg in route.get("Legs", [])
            if len(line := leg.get("Geometry", {}).get("LineString", [])) >= 2
        ]
        if not lines:
            raise NoRoadRoute("Amazon Location returned no road geometry.")
        return {
            "mode": "aws_distance",
            "distance_m": distance,
            "score": distance / 1000,
            "peak_air": None,
            "route": {
                "lines": lines,
                "points": [
                    {"label": point.label, "coordinates": position}
                    for point, position in zip(points, positions)
                ],
            },
        }
