"""Airline network. Data: github.com/Jonty/airline-route-data"""
from ..network import Network
from .common import csv_path, fetch_json, raw_dir, write_csv

NAME = "airports"
TITLE = "Airline routes between airports"
STYLE = {"line_alpha": 0.13, "max_size": 100, "coast": False}
URL = ("https://raw.githubusercontent.com/Jonty/airline-route-data/"
       "main/airline_routes.json")


def collect(opts):
    raw = fetch_json(URL, raw_dir(opts, NAME) / "airline_routes.json", opts)
    nodes = {}
    for code, a in raw.items():
        try:
            nodes[code] = [float(a["longitude"]), float(a["latitude"]), code]
        except (KeyError, TypeError, ValueError):
            continue
    edges = set()
    for code, a in raw.items():
        for r in a.get("routes") or []:
            dest = r.get("iata")
            if code in nodes and dest in nodes and dest != code:
                edges.add(tuple(sorted((code, dest))))
    if not edges:
        raise SystemExit("No routes found - has the JSON format changed?")
    edges = sorted(edges)
    size = {}
    for edge in edges:
        for code in edge:
            size[code] = size.get(code, 0) + 1
    write_csv(csv_path(opts, "airports.csv"),
              ["iata", "lat", "lon", "connections"],
              [(c, nodes[c][1], nodes[c][0], n) for c, n in
               sorted(size.items(), key=lambda x: -x[1])])
    write_csv(csv_path(opts, "airport_routes.csv"), ["a", "b"], edges)
    print(f"{len(size)} airports, {len(edges)} connections")
    return Network(NAME, TITLE, credit="Routes: Jonty/airline-route-data",
                   nodes=nodes, size=size,
                   arcs=[[a, b, 1] for a, b in edges], style=STYLE).prune()
