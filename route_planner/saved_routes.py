"""Persist one complete route for each assigned delivery."""

import base64
import json
import zlib

from backend.road_distance import NoRoadRoute

MAX_ENCODED_PLAN_SIZE = 380_000


def pack_plan(plan):
    payload = json.dumps(plan, separators=(",", ":"), allow_nan=False).encode()
    encoded = base64.b64encode(zlib.compress(payload)).decode("ascii")
    if len(encoded) > MAX_ENCODED_PLAN_SIZE:
        raise NoRoadRoute("The driving route is too large to save.")
    return encoded


def unpack_plan(encoded):
    return json.loads(zlib.decompress(base64.b64decode(encoded)))
