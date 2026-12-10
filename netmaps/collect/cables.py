"""Submarine cables. Data: TeleGeography Submarine Cable Map (CC BY-NC-SA 3.0)"""
from ..network import Network
from .common import csv_path, fetch_json, raw_dir, write_csv

NAME = "cables"
TITLE = "Submarine cables"
STYLE = {"line_alpha": 0.55, "max_size": 70, "coast": False}
BASE = "https://www.submarinecablemap.com/api/v3/"


def add_arguments(p):
    g = p.add_argument_group("cables")
    g.add_argument("--planned", action="store_true",
                   help="include cables that are not built yet")


def extract(opts):
    def get(path, max_age=None):
        return fetch_json(BASE + path, raw_dir(opts, NAME) / path, opts,
                          max_age=max_age, pause=0.5)

    routes = get("cable/cable-geo.json")
    points = get("landing-point/landing-point-geo.json")
    ids = sorted({f["properties"]["id"] for f in routes["features"]})
    details, failed = {}, []
    for i, cid in enumerate(ids, 1):
        print(f"  cable {i}/{len(ids)}", end="\r")
        try:
            details[cid] = get(f"cable/{cid}.json", max_age=24 * 30)
        except Exception as e:
            failed.append((cid, e))
    if failed:
        print(f"\nWARNING: {len(failed)} cables unreadable, e.g. {failed[0]}")
    if not opts.planned:
        details = {k: v for k, v in details.items()
                   if not v.get("is_planned")}
    return routes, points, details


def collect(opts):
    routes, points, details = extract(opts)
    size = {}
    for cable in details.values():
        for lp in {x["id"] for x in cable.get("landing_points", [])}:
            size[lp] = size.get(lp, 0) + 1
    nodes = {}
    for f in points["features"]:
        lon, lat = f["geometry"]["coordinates"][:2]
        name = f["properties"].get("name", "").split(",")[0]
        nodes[f["properties"]["id"]] = [lon, lat, name]
    size = {k: v for k, v in size.items() if k in nodes}
    lines = []
    for f in routes["features"]:
        if f["properties"]["id"] in details:
            g = f["geometry"]
            parts = g["coordinates"]
            for line in [parts] if g["type"] == "LineString" else parts:
                lines.append([[p[0], p[1]] for p in line])
    if not size or not lines:
        raise SystemExit("No data matched - has the API changed?")
    write_csv(csv_path(opts, "cable_landing_points.csv"),
              ["id", "name", "lat", "lon", "cables"],
              [(i, nodes[i][2], nodes[i][1], nodes[i][0], n)
               for i, n in sorted(size.items(), key=lambda x: -x[1])])
    print(f"\n{len(size)} landing points, {len(details)} cables")
    return Network(NAME, TITLE,
                   credit="Cable data: TeleGeography, CC BY-NC-SA 3.0",
                   nodes=nodes, size=size,
                   lines=[[line, 1] for line in lines], style=STYLE,
                   meta={"planned": opts.planned}).prune()
