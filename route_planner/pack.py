import gzip
import sys
from pathlib import Path
import osmnx as ox
from shapely.geometry import LineString


def pack(path):
    g = ox.load_graphml(path)
    print(len(g), g.number_of_edges(), flush=True)
    with gzip.open(Path(__file__).with_name("data") / "roads.tsv.gz", "wt") as out:
        for u, v, d in g.edges(data=True):

            def coord(n):
                return (g.nodes[n]["x"], g.nodes[n]["y"])

            line = d.get("geometry") or LineString([coord(u), coord(v)])
            if line.length and u != v:
                print(u, v, line.wkt, sep="\t", file=out)


if __name__ == "__main__":
    pack(sys.argv[1])
