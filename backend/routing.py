from typing import Any

from backend.models import RoutePoint


def generate_intermediate_points(_source: RoutePoint, _destination: RoutePoint) -> list[RoutePoint]:
    """Extension point for waypoint generation."""
    return []


def delivery_route(delivery: dict[str, Any]) -> list[RoutePoint]:
    source = RoutePoint(position=delivery["pickupAddress"], label=delivery["source"])
    destination = RoutePoint(position=delivery["shelter"]["location"], label=delivery["shelter"]["name"])
    return [source, *generate_intermediate_points(source, destination), destination]
