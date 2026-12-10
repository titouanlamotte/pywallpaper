"""
Continental internet backbone: metros and the networks linking them.

Data: PeeringDB (https://www.peeringdb.com, public API, no key needed)
  fac    : colocation facilities / data centres with coordinates
  netfac : which network (ASN) is present in which facility
  ixfac  : which internet exchange (IXP) spans which facilities
Facilities are grouped into metros (city + country). A network or IXP present
in several metros of one continent is assumed to join them along its minimum
spanning tree (shortest total distance). PeeringDB does not publish fibre
routes: links are modelled great circles showing who interconnects where,
NOT physical cable paths or capacity.
"""
from collections import Counter, defaultdict

import numpy as np

from ..geo import distance_km, to_xyz
from ..network import Network
from .common import csv_path, fetch_json, raw_dir, write_csv

NAME = "continental"
TITLE = "Continental internet backbone"
STYLE = {"line_alpha": 0.2, "max_size": 70, "coast": True}
BASE = "https://www.peeringdb.com/api/"
QUERIES = {
    "fac": "fac?fields=id,city,country,region_continent,latitude,longitude,"
           "net_count,status",
    "netfac": "netfac?fields=net_id,fac_id,status",
    "ixfac": "ixfac?fields=ix_id,fac_id,status",
}


def add_arguments(p):
    g = p.add_argument_group("continental")
    g.add_argument("--min-links", type=int, default=2,
                   help="drop links used by fewer networks/IXPs")


def extract(opts):
    out = {}
    for name, query in QUERIES.items():
        data = fetch_json(BASE + query, raw_dir(opts, NAME) / f"{name}.json",
                          opts, pause=1.0)
        out[name] = [r for r in data["data"] if r.get("status", "ok") == "ok"]
    return out["fac"], out["netfac"], out["ixfac"]


def metros(facs):
    """Group facilities by city; a metro sits at its busiest facility."""
    groups = defaultdict(list)
    for f in facs:
        lon, lat, city = f.get("longitude"), f.get("latitude"), f.get("city")
        if lon is None or lat is None or not city or lon == lat == 0:
            continue
        groups[(f.get("country") or "", city.strip().lower())].append(f)
    nodes, continent, metro_of = {}, {}, {}
    for key, fs in groups.items():
        hub = max(fs, key=lambda f: f.get("net_count") or 0)
        nodes[key] = (float(hub["longitude"]), float(hub["latitude"]),
                      hub["city"].strip())
        continent[key] = Counter(
            f.get("region_continent") for f in fs).most_common(1)[0][0]
        for f in fs:
            metro_of[f["id"]] = key
    return nodes, continent, metro_of


def spanning_tree(lonlat):
    """Prim's minimum spanning tree on the sphere; returns index pairs."""
    n = len(lonlat)
    if n < 2:
        return []
    xyz = to_xyz(lonlat)
    best = 1 - xyz @ xyz[0]          # ordered like the great-circle distance
    parent = np.zeros(n, int)
    done = np.zeros(n, bool)
    done[0] = True
    edges = []
    for _ in range(n - 1):
        best[done] = np.inf
        j = int(np.argmin(best))
        edges.append((parent[j], j))
        done[j] = True
        d = 1 - xyz @ xyz[j]
        closer = d < best
        best[closer], parent[closer] = d[closer], j
    return edges


def links(members, metro_of, nodes, continent):
    """members: owner -> facility ids. Owners using each metro-metro link."""
    count = Counter()
    for fids in members.values():
        by_continent = defaultdict(set)
        for fid in fids:
            if fid in metro_of:
                m = metro_of[fid]
                by_continent[continent[m]].add(m)
        for ms in by_continent.values():
            ms = sorted(ms)
            pts = np.array([nodes[m][:2] for m in ms])
            for i, j in spanning_tree(pts):
                count[tuple(sorted((ms[i], ms[j])))] += 1
    return count


def collect(opts):
    facs, netfac, ixfac = extract(opts)
    nodes, continent, metro_of = metros(facs)
    nets, ixs = defaultdict(set), defaultdict(set)
    for r in netfac:
        nets[r["net_id"]].add(r["fac_id"])
    for r in ixfac:
        ixs[r["ix_id"]].add(r["fac_id"])
    present = defaultdict(set)
    for net, fids in nets.items():
        for fid in fids:
            if fid in metro_of:
                present[metro_of[fid]].add(net)
    size = {m: len(s) for m, s in present.items()}
    count = (links(nets, metro_of, nodes, continent)
             + links(ixs, metro_of, nodes, continent))
    count = {e: n for e, n in count.items() if n >= opts.min_links}
    if not size or not count:
        raise SystemExit("No data matched - has the PeeringDB API changed?")

    write_csv(csv_path(opts, "continental_metros.csv"),
              ["country", "city", "continent", "lat", "lon", "networks"],
              [(m[0], nodes[m][2], continent[m], nodes[m][1], nodes[m][0], k)
               for m, k in sorted(size.items(), key=lambda x: -x[1])])
    write_csv(csv_path(opts, "continental_links.csv"),
              ["a", "b", "km", "networks"],
              [(f"{nodes[a][2]} ({a[0]})", f"{nodes[b][2]} ({b[0]})",
                round(float(distance_km(np.array([nodes[a][:2]]),
                                        nodes[b][:2])[0])), k)
               for (a, b), k in sorted(count.items(), key=lambda x: -x[1])])
    print(f"{len(size)} metros, {len(count)} links")

    def key(m):
        return f"{m[0]}|{m[1]}"

    return Network(NAME, TITLE, credit="Interconnection data: PeeringDB",
                   nodes={key(m): list(v) for m, v in nodes.items()},
                   size={key(m): n for m, n in size.items()},
                   arcs=[[key(a), key(b), n]
                         for (a, b), n in sorted(count.items())],
                   style=STYLE, meta={"min_links": opts.min_links}).prune()
