import sys
from pathlib import Path
import osmnx as ox
from shapely.geometry import Point
from pyproj import Transformer
from shapely.ops import transform

if __name__ == "__main__":
    km = float(sys.argv[1]) if len(sys.argv) > 1 else 5
    forward = Transformer.from_crs(4326, 32645, always_xy=True)
    back = Transformer.from_crs(32645, 4326, always_xy=True)
    circle = Point(*forward.transform(88.3639, 22.5726)).buffer(km * 1000)
    graph = ox.graph_from_polygon(
        transform(back.transform, circle), network_type="drive", retain_all=True
    )
    ox.save_graphml(
        ox.project_graph(graph, to_crs="EPSG:32645"), Path(__file__).with_name("data") / f"roads-{km:g}.graphml"
    )
