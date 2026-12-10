"""
Shipping network routed through the sea.

Ports and port pairs : IMF PortWatch (table last edited February 2023)
Sea lanes            : searoute  (pip install searoute)
Routes are modelled shortest sea paths, NOT observed ship tracks.
"""
import json
import time
import urllib.parse

import numpy as np

from ..geo import densify, distance_km
from ..network import Network
from .common import (cache_dir, csv_path, is_fresh, load_json, raw_dir,
                     request_json, save_json, write_csv)

NAME = "maritime"
TITLE = "Shipping lanes between ports"
STYLE = {"line_alpha": 0.16, "max_size": 70, "coast": True}
LAYER = ("https://services9.arcgis.com/weJ1QsnbMYJlCHdG/ArcGIS/rest/services/"
         "Spillover_Simulator_Maritime_Connections/FeatureServer/0")
FIELDS = "from_id,from_name,from_lat,from_lon,to_id,to_name,to_lat,to_lon"
PASSAGES = ["suez", "panama", "malacca", "gibraltar", "babalmandab", "ormuz",
            "bosporus", "sunda", "chili", "south_africa", "northwest"]
# name: (lon, lat, radius in km, label offset x, y in px at 4K)
CHOKEPOINTS = {
    "Suez": (32.4, 30.5, 60, 130, 60),
    "Bab-el-Mandeb": (43.4, 12.6, 60, 110, -90),
    "Hormuz": (56.4, 26.5, 80, 140, 50),
    "Malacca": (101.0, 2.7, 150, -90, -120),
    "Sunda": (105.8, -6.0, 60, -60, -190),
    "Lombok": (115.8, -8.6, 60, 90, -170),
    "Taiwan Strait": (119.5, 24.5, 130, 200, -20),
    "Gibraltar": (-5.6, 35.95, 50, -150, -20),
    "Dover": (1.5, 51.0, 50, -190, 40),
    "Danish Straits": (11.5, 55.8, 150, -60, 170),
    "Bosporus": (29.05, 41.1, 40, 150, 130),
    "Panama": (-79.7, 9.1, 60, -160, -70),
    "Cape of Good Hope": (19.0, -35.5, 600, -170, -90),
    "Magellan / Cape Horn": (-69.0, -55.0, 450, 220, 40),
}


def add_arguments(p):
    g = p.add_argument_group("maritime")
    g.add_argument("--max-routes", type=int, default=8000,
                   help="route only the busiest port pairs; 0 = all (slow)")
    g.add_argument("--avoid", nargs="*", default=[], choices=PASSAGES,
                   help="what-if: close passages, e.g. --avoid suez")
    g.add_argument("--pause", type=float, default=2.0,
                   help="seconds between PortWatch page requests")


def extract(opts):
    """Download the port table only if PortWatch changed it; resumable."""
    raw = raw_dir(opts, NAME)
    cache = raw / "port_connections.json"
    state_file = raw / "port_connections.state.json"
    partial = raw / "port_connections.partial.jsonl"
    state = load_json(state_file) if state_file.exists() else {}
    if cache.exists() and not opts.refresh and (
            opts.offline or is_fresh(state, opts.check_every)):
        return load_json(cache)
    if opts.offline:
        raise SystemExit("--offline, but the port table was never downloaded")

    try:                       # one small request: when was the data edited?
        info, _ = request_json(f"{LAYER}?f=json")
        edit = info.get("editingInfo", {})
        version = edit.get("dataLastEditDate") or edit.get("lastEditDate")
    except Exception as e:
        if not cache.exists():
            raise
        print(f"Update check failed ({e}); using saved data")
        return load_json(cache)
    if (cache.exists() and not opts.refresh and version
            and state.get("version") == version):
        print("PortWatch data unchanged, nothing to download")
        save_json(state_file, {"version": version, "checked": time.time()})
        return load_json(cache)

    # resume an interrupted download of the same data version
    rows, last_id = [], -1
    raw.mkdir(parents=True, exist_ok=True)
    if partial.exists() and not opts.refresh:
        for line in partial.read_text(encoding="utf-8").splitlines():
            try:
                page = json.loads(line)
            except ValueError:
                break
            if page["version"] != version:
                rows, last_id = [], -1
                break
            rows += page["rows"]
            last_id = page["last_id"]
    if rows:
        print(f"Resuming after {len(rows)} rows")
    else:
        partial.unlink(missing_ok=True)

    while True:
        # "ObjectId > last" is cheaper for the server than a growing offset
        query = urllib.parse.urlencode({
            "where": f"ObjectId>{last_id}", "outFields": f"ObjectId,{FIELDS}",
            "orderByFields": "ObjectId", "resultRecordCount": 1000,
            "f": "json"})
        page, _ = request_json(f"{LAYER}/query?{query}")
        batch = [f["attributes"] for f in page.get("features", [])]
        if not batch:
            break
        rows += batch
        last_id = batch[-1]["ObjectId"]
        with open(partial, "a", encoding="utf-8") as f:
            f.write(json.dumps({"version": version, "last_id": last_id,
                                "rows": batch}) + "\n")
        print(f"  {len(rows)} rows", end="\r")
        if len(batch) < 1000 and not page.get("exceededTransferLimit"):
            break
        time.sleep(opts.pause)
    if not rows:
        raise SystemExit("PortWatch returned no rows")
    save_json(cache, rows)
    save_json(state_file, {"version": version, "checked": time.time()})
    partial.unlink(missing_ok=True)
    print()
    return rows


def graph(rows):
    nodes, edges = {}, set()
    for row in rows:
        ends = []
        for side in ("from", "to"):
            pid, lon, lat = (row.get(f"{side}_{k}")
                             for k in ("id", "lon", "lat"))
            if None in (pid, lon, lat):
                break
            nodes[pid] = (float(lon), float(lat), str(row[f"{side}_name"]))
            ends.append(pid)
        if len(ends) == 2 and ends[0] != ends[1]:
            edges.add(tuple(sorted(ends)))
    if not edges:
        raise SystemExit("No connections found - has the table changed?")
    size = {}
    for edge in edges:
        for pid in edge:
            size[pid] = size.get(pid, 0) + 1
    return nodes, edges, size


def route(nodes, pairs, avoid, opts):
    """Sea path for every port pair, cached so reruns are fast."""
    try:
        import searoute as sr
    except ImportError:
        raise SystemExit("Missing library: pip install searoute")
    cache = cache_dir(opts, NAME) / f"searoutes_{'_'.join(avoid) or 'open'}.json"
    done = {}
    if cache.exists():
        done = load_json(cache)

    def key_of(a, b):
        return "|".join(f"{nodes[i][0]:.3f},{nodes[i][1]:.3f}" for i in (a, b))

    restrictions = sorted({"northwest", *avoid})
    failed = 0
    for i, (a, b) in enumerate(pairs, 1):
        key = key_of(a, b)
        if key not in done:
            try:
                f = sr.searoute(list(nodes[a][:2]), list(nodes[b][:2]),
                                restrictions=restrictions,
                                append_orig_dest=True)
                done[key] = [[round(x, 3), round(y, 3)]
                             for x, y in f["geometry"]["coordinates"]]
            except Exception as e:
                failed += 1
                if failed == 1:
                    print(f"\nFirst routing failure ({key}): {e}")
        if i % 250 == 0 or i == len(pairs):
            print(f"  routing {i}/{len(pairs)}", end="\r")
        if i % 2000 == 0:
            save_json(cache, done)
    save_json(cache, done)
    lines = [done[key_of(a, b)] for a, b in pairs if key_of(a, b) in done]
    if failed:
        print(f"\nWARNING: {failed} of {len(pairs)} pairs could not be routed")
    if not lines:
        raise SystemExit("No route could be computed.")
    return lines


def bundle(lines):
    """Merge shared lane segments and count the routes on each one."""
    count = {}
    for line in lines:
        pts = [(round(x, 2), round(y, 2)) for x, y in line]
        for key in {tuple(sorted(s)) for s in zip(pts[:-1], pts[1:])
                    if s[0] != s[1]}:
            count[key] = count.get(key, 0) + 1
    return [[[list(a), list(b)], n] for (a, b), n in count.items()]


def traffic(lines):
    """Number of routes passing near each chokepoint."""
    total = dict.fromkeys(CHOKEPOINTS, 0)
    for line in lines:
        pts = densify(line, step=0.3)
        for name, (lon, lat, radius, *_) in CHOKEPOINTS.items():
            if np.any(distance_km(pts, (lon, lat)) <= radius):
                total[name] += 1
    return total


def collect(opts):
    nodes, edges, size = graph(extract(opts))
    pairs = sorted(edges, key=lambda e: (-(size[e[0]] + size[e[1]]), e))
    if opts.max_routes:
        pairs = pairs[:opts.max_routes]
    print(f"{len(size)} ports, {len(edges)} connections, "
          f"{len(pairs)} routed")
    avoid = sorted(opts.avoid)
    lines = route(nodes, pairs, avoid, opts)
    through = traffic(lines)
    write_csv(csv_path(opts, "maritime_chokepoints.csv"),
              ["chokepoint", "routes", "share_of_routed"],
              [(k, v, round(v / len(lines), 4)) for k, v in
               sorted(through.items(), key=lambda x: -x[1])])
    write_csv(csv_path(opts, "maritime_ports.csv"),
              ["id", "name", "lat", "lon", "connections"],
              [(i, nodes[i][2], nodes[i][1], nodes[i][0], n) for i, n in
               sorted(size.items(), key=lambda x: -x[1])])
    marks = [[lon, lat, f"{name}\n{through[name]:,}", dx, dy]
             for name, (lon, lat, _, dx, dy) in CHOKEPOINTS.items()
             if through[name]]
    title = TITLE + (f" (avoiding {', '.join(avoid)})" if avoid else "")
    return Network(NAME, title,
                   credit="Ports: IMF PortWatch; sea lanes: searoute",
                   nodes={str(k): list(v) for k, v in nodes.items()},
                   size={str(k): n for k, n in size.items()},
                   lines=bundle(lines), marks=marks, style=STYLE,
                   meta={"avoid": avoid, "max_routes": opts.max_routes}
                   ).prune()
