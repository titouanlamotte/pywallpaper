"""Coastline background. Data: Natural Earth 1:50m (public domain)"""
from ..network import Network
from .common import fetch_json, raw_dir

NAME = "coastline"
TITLE = "Coastline background (Natural Earth)"
STYLE = {"base": True}
URL = ("https://raw.githubusercontent.com/nvkelso/natural-earth-vector/"
       "master/geojson/ne_50m_coastline.geojson")


def collect(opts):
    data = fetch_json(URL, raw_dir(opts, NAME) / "coastline.geojson", opts,
                      max_age=float("inf"))
    lines = []
    for f in data["features"]:
        g = f["geometry"]
        parts = g["coordinates"]
        for line in [parts] if g["type"] == "LineString" else parts:
            lines.append([[[p[0], p[1]] for p in line], 1])
    return Network(NAME, TITLE, lines=lines, style=STYLE)
