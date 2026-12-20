from typing import Any

from backend.models import RoutePoint


def delivery_route(delivery: dict[str, Any]) -> list[RoutePoint]:
    source = RoutePoint(position=delivery["pickupAddress"], label=delivery["source"])
    destination = RoutePoint(position=delivery["shelter"]["location"], label=delivery["shelter"]["name"])
    return [source, destination]
