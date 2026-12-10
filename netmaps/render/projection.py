"""Colours and map projections."""
import numpy as np
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.patches import Circle

from ..geo import to_xyz, wrap

# West -> east rainbow, tied to geographic longitude in every view
STOPS = [(-180, "#7a0000"), (-135, "#a80808"), (-115, "#d7191c"),
         (-80, "#e65a30"), (-50, "#f4a14a"), (-5, "#fff166"),
         (20, "#d2e675"), (50, "#8fd07f"), (80, "#62b394"),
         (105, "#4a9aa6"), (125, "#2c7bb6"), (180, "#12478f")]
CMAP = LinearSegmentedColormap.from_list(
    "east_west", [((lon + 180) / 360, c) for lon, c in STOPS], N=1024)


def colour(lon):
    return CMAP((wrap(np.asarray(lon)) + 180) / 360)


class Flat:
    """World map; centre_lon chooses where the map is cut."""

    def __init__(self, width, height, clon, lat_min, lat_max):
        self.w, self.h, self.clon = width, height, clon
        self.lat_min, self.lat_max = lat_min, lat_max

    def _xy(self, lon_rel, lat):
        return np.stack(
            [(lon_rel + 180) / 360 * self.w,
             (lat - self.lat_min) / (self.lat_max - self.lat_min) * self.h], -1)

    def points(self, ll):
        return (self._xy(wrap(ll[:, 0] - self.clon), ll[:, 1]),
                np.ones(len(ll), bool))

    def segments(self, a, b):
        x0 = wrap(a[:, 0] - self.clon)
        x1 = x0 + wrap(b[:, 0] - a[:, 0])  # always the short way round
        seg = np.stack([self._xy(x0, a[:, 1]), self._xy(x1, b[:, 1])], 1)
        index = np.arange(len(a))
        # a segment leaving one edge is drawn again entering the other
        for out, shift in ((x1 > 180, -self.w), (x1 < -180, self.w)):
            seg = np.concatenate([seg, seg[:len(a)][out] + [shift, 0]])
            index = np.concatenate([index, np.nonzero(out)[0]])
        return seg, index

    def decorate(self, ax, scale):
        pass


class Globe:
    """Orthographic view: the Earth as seen from space."""

    def __init__(self, cx, cy, radius, clon, clat):
        self.c, self.r = np.array([cx, cy]), radius
        lon, lat = np.radians([clon, clat])
        self.front = np.array([np.cos(lat) * np.cos(lon),
                               np.cos(lat) * np.sin(lon), np.sin(lat)])
        self.east = np.array([-np.sin(lon), np.cos(lon), 0.0])
        self.north = np.cross(self.front, self.east)

    def points(self, ll):
        v = to_xyz(ll)
        xy = self.c + self.r * np.stack([v @ self.east, v @ self.north], -1)
        return xy, v @ self.front > 0.01

    def segments(self, a, b):
        pa, va = self.points(a)
        pb, vb = self.points(b)
        keep = np.nonzero(va & vb)[0]
        return np.stack([pa[keep], pb[keep]], 1), keep

    def decorate(self, ax, scale):
        ax.add_patch(Circle(self.c, self.r, facecolor="#03050a",
                            edgecolor="#26344d", lw=1.4 * scale, zorder=0))


def projections(opts):
    W, H = opts.width, opts.height
    if opts.center_lon is None:      # globes: Europe-Asia | Americas
        opts.center_lon = 70 if opts.view == "globes" else 0
    if opts.view == "flat":
        return [Flat(W, H, opts.center_lon, opts.lat_min, opts.lat_max)]
    if opts.view == "globe":
        return [Globe(W / 2, H / 2, 0.47 * H, opts.center_lon,
                      opts.center_lat)]
    r = min(0.47 * H, 0.242 * W)       # "globes": two opposite hemispheres
    return [Globe(W / 4, H / 2, r, opts.center_lon, opts.center_lat),
            Globe(3 * W / 4, H / 2, r, opts.center_lon + 180,
                  -opts.center_lat)]
