"""Extract numbered street addresses from a Geofabrik eastern India PBF."""

import csv
import sys
from pathlib import Path
import osmium as osm
from pyproj import Geod

geo = Geod(ellps="WGS84")
with open(Path(__file__).with_name("data") / "addresses.csv", "w") as out:
    writer = csv.writer(out)
    writer.writerow(["address", "latitude", "longitude", "osm", "place"])
    for obj in (
        osm.FileProcessor(sys.argv[1], osm.osm.NODE | osm.osm.WAY)
        .with_locations()
        .with_filter(osm.filter.KeyFilter("addr:housenumber"))
    ):
        t = obj.tags
        if not t.get("addr:street"):
            continue
        pts = (
            [obj.location]
            if obj.is_node()
            else [n.location for n in obj.nodes if n.location.valid()]
        )
        if not pts:
            continue
        x = sum(p.lon for p in pts) / len(pts)
        y = sum(p.lat for p in pts) / len(pts)
        if geo.inv(88.3639, 22.5726, x, y)[2] <= 20000:
            writer.writerow(
                [
                    t["addr:housenumber"] + " " + t["addr:street"],
                    round(y, 7),
                    round(x, 7),
                    obj.type_str() + str(obj.id),
                    t.get("name", ""),
                ]
            )
