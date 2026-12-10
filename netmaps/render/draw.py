"""Draw one or several layers (Network objects) into a PNG."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.collections import EllipseCollection, LineCollection

from ..geo import densify, great_circle, wrap
from .projection import colour, projections

DEFAULT_STYLE = {"line_alpha": 0.2, "max_size": 70}
COAST_COLOUR = "#34425c"

# Flow settings, chosen per layer when drawing:
#   merge 0-10:     0 = every route where it is; 1-10 = routes closer than a
#                   grid cell share one corridor whose usage is their sum
#   thickness 1-10: 1 = same width for all; 10 = busiest corridors very thick
FLOW = {"merge": 0, "thickness": 5}
LAYER_FLOW = {"maritime": {"merge": 3, "thickness": 6},
              "cables": {"merge": 2}}
FLOW_RANGE = {"merge": (0, 10), "thickness": (1, 10)}
MERGE_CELL = [0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0]  # degrees
CHUNK = 100_000


def flow(net, opts, key):
    """Flow setting of a layer: --merge/--thickness (layer=N or N for all),
    else the layer's default."""
    given = dict(getattr(opts, key, None) or {})
    default = LAYER_FLOW.get(net.name, {}).get(key, FLOW[key])
    return given.get(net.name, given.get("*", default))


def split(a, b, w, step):
    """Cut segments into pieces no longer than step degrees."""
    d = b - a
    d[:, 0] = wrap(d[:, 0])
    k = np.maximum(1, np.ceil(np.abs(d).max(axis=1) / step)).astype(int)
    idx = np.repeat(np.arange(len(a)), k)
    t = np.arange(k.sum()) - np.repeat(np.cumsum(k) - k, k)
    f0, f1 = (t / k[idx])[:, None], ((t + 1) / k[idx])[:, None]
    return a[idx] + d[idx] * f0, a[idx] + d[idx] * f1, w[idx]


def merge(a, b, w, level):
    """Snap segments to a grid and add up the usage of every cell-to-cell
    step, so routes running side by side become one weighted corridor."""
    if not level or not len(a):
        return a, b, w
    cell = MERGE_CELL[level]
    n = round(360 / cell)
    keys, totals = [], []
    for s in range(0, len(a), CHUNK):
        pa, pb, pw = split(a[s:s + CHUNK], b[s:s + CHUNK], w[s:s + CHUNK],
                           0.7 * cell)
        ka = np.round(pa / cell).astype(np.int64)
        kb = np.round(pb / cell).astype(np.int64)
        ka[:, 0] %= n
        kb[:, 0] %= n
        moved = np.any(ka != kb, axis=1)
        if not moved.any():
            continue
        ka, kb, pw = ka[moved], kb[moved], pw[moved]
        swap = (ka[:, 0] > kb[:, 0]) | (
            (ka[:, 0] == kb[:, 0]) & (ka[:, 1] > kb[:, 1]))
        k = np.where(swap[:, None], np.concatenate([kb, ka], axis=1),
                     np.concatenate([ka, kb], axis=1))
        u, inv = np.unique(k, axis=0, return_inverse=True)
        keys.append(u)
        totals.append(np.bincount(inv.ravel(), weights=pw,
                                  minlength=len(u)))
    if not keys:
        empty = np.empty((0, 2))
        return empty, empty, np.empty(0)
    u, inv = np.unique(np.concatenate(keys), axis=0, return_inverse=True)
    total = np.bincount(inv.ravel(), weights=np.concatenate(totals),
                        minlength=len(u))
    return u[:, :2] * cell, u[:, 2:] * cell, total


def segments(net):
    """Every line piece of a layer as start points, end points, weights."""
    paths = [(densify(line), w) for line, w in net.lines]
    paths += [(great_circle(net.nodes[a][:2], net.nodes[b][:2]), w)
              for a, b, w in net.arcs]
    paths = [(p, w) for p, w in paths if len(p) > 1]
    if not paths:
        empty = np.empty((0, 2))
        return empty, empty, np.empty(0)
    return (np.concatenate([p[:-1] for p, _ in paths]),
            np.concatenate([p[1:] for p, _ in paths]),
            np.concatenate([np.full(len(p) - 1, float(w)) for p, w in paths]))


def prepare(layers, opts, scale, pt):
    """Lines and circles of all layers. Brightness and circle size are
    relative within each layer, so mixed layers keep their own look."""
    a_, b_, rgba_, width_, heat_ = [], [], [], [], []
    ll_, rel_, diam_, labels, marks, credits = [], [], [], [], [], []
    for net in layers:
        style = {**DEFAULT_STYLE, **net.style}
        alpha = style["line_alpha"] if opts.line_alpha is None \
            else opts.line_alpha
        max_size = style["max_size"] if opts.max_size is None \
            else opts.max_size
        a, b, w = merge(*segments(net), flow(net, opts, "merge"))
        thick = flow(net, opts, "thickness") - 1
        if len(a):
            top = w.max()
            # busier segments are brighter and wider; a single route keeps
            # the base look (unweighted, unmerged layers: all equal)
            heat = (np.log(np.maximum(w, 1)) / np.log(top) if top > 1
                    else np.zeros(len(a)))
            rgba = colour(a[:, 0] + wrap(b[:, 0] - a[:, 0]) / 2)
            rgba[:, 3] = np.clip(alpha * (1 + 3 * heat), 0, 0.95)
            a_.append(a)
            b_.append(b)
            rgba_.append(rgba)
            heat_.append(heat)
            width_.append((1.1 + thick * heat ** 3) * scale * pt)
        ids = [i for i in net.size if i in net.nodes]
        if ids:
            s = np.array([net.size[i] for i in ids], dtype=float)
            rel = s / max(s.max(), 1e-9)
            ll_.append(np.array([net.nodes[i][:2] for i in ids], dtype=float))
            rel_.append(rel)
            diam_.append((5 + (max_size - 5) * rel ** 0.85) * scale)
            labels += [str(net.nodes[i][2]) for i in ids]
        if not opts.no_marks:
            marks += net.marks
        if net.credit and net.credit not in credits:
            credits.append(net.credit)
    if not a_ and not ll_:
        raise SystemExit("Nothing to draw: the chosen layers are empty.")

    lines = None
    if a_:
        heat = np.concatenate(heat_)
        order = np.argsort(heat, kind="stable")     # brightest drawn last
        lines = tuple(np.concatenate(x)[order]
                      for x in (a_, b_, rgba_, width_))
    nodes = None
    if ll_:
        rel = np.concatenate(rel_)
        order = np.argsort(-rel, kind="stable")      # biggest first
        nodes = (np.concatenate(ll_)[order], np.concatenate(diam_)[order],
                 [labels[i] for i in order])
    return lines, nodes, marks, "; ".join(credits)


def render(layers, opts, base=()):
    """layers: Networks to draw; base: background Networks (coastline)."""
    W, H, dpi = opts.width, opts.height, 100
    scale, pt = W / 3840, 72 / dpi
    lines, nodes, marks, credit = prepare(layers, opts, scale, pt)
    land = None
    if base:
        a, b, _ = (np.concatenate(x) for x in zip(*map(segments, base)))
        land = (a, b) if len(a) else None
    if nodes and opts.view != "flat":
        nodes = (nodes[0], nodes[1] * 0.75, nodes[2])

    fig = plt.figure(figsize=(W / dpi, H / dpi), dpi=dpi, facecolor="black")
    ax = fig.add_axes((0, 0, 1, 1))
    ax.set_xlim(0, W)
    ax.set_ylim(0, H)
    ax.axis("off")
    for proj in projections(opts):
        proj.decorate(ax, scale * pt)
        if land:
            seg, _ = proj.segments(*land)
            ax.add_collection(LineCollection(
                seg, colors=COAST_COLOUR, linewidths=1.2 * scale * pt,
                zorder=1))
        if lines:
            a, b, rgba, widths = lines
            seg, i = proj.segments(a, b)
            ax.add_collection(LineCollection(
                seg, colors=rgba[i], linewidths=widths[i], zorder=2))
        if nodes:
            ll, diam, labels = nodes
            xy, seen = proj.points(ll)
            ax.add_collection(EllipseCollection(
                diam[seen], diam[seen], np.zeros(seen.sum()), units="dots",
                offsets=xy[seen], offset_transform=ax.transData,
                facecolors=colour(ll[seen, 0]), edgecolors="#101010",
                linewidths=1.2 * scale * pt, zorder=3))
            for k in np.nonzero(seen[:opts.labels])[0]:
                ax.text(*xy[k], labels[k], color="white", ha="center",
                        va="center", fontsize=14 * scale * pt, zorder=4,
                        clip_on=True)
        for lon, lat, text, dx, dy in marks:
            p, vis = proj.points(np.array([[lon, lat]]))
            if vis[0]:
                spot = np.clip(p[0] + np.array([dx, dy]) * scale,
                               150 * scale, [W - 150 * scale, H - 60 * scale])
                ax.annotate(
                    text, p[0], xytext=spot,
                    color="white", ha="center", va="center",
                    fontsize=17 * scale * pt, zorder=5,
                    bbox=dict(boxstyle="round", fc="#000000cc", ec="#666666"),
                    arrowprops=dict(arrowstyle="-", color="#aaaaaa",
                                    lw=scale * pt))
    if credit:
        ax.text(W * 0.995, H * 0.008, credit, ha="right", color="#666666",
                fontsize=16 * scale * pt)
    out = Path(opts.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=dpi, facecolor="black")
    plt.close(fig)
    print(f"Saved {out} ({W}x{H}, view={opts.view})")
    return out
