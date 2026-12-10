"""Wallpaper command line: python wallpaper.py --help

Without layer arguments (and on a terminal) it asks which layers to mix,
offers to collect the ones never downloaded, then asks for the view.
"""
import argparse
import sys
from pathlib import Path

from .. import DATA_DIR, IMAGES_DIR
from ..collect import LAYERS, SOURCES
from ..collect.cli import default_options, gather
from ..network import collected_at, load, status
from .draw import FLOW, FLOW_RANGE, LAYER_FLOW, flow, render

PRESETS = {"cable_full": ["cables", "continental"], "all": LAYERS}
VIEWS = ["flat", "globe", "globes"]


def level(key):
    """argparse type for 'layer=N' or 'N' within the range of a setting."""
    lo, hi = FLOW_RANGE[key]

    def parse(text):
        layer, _, value = text.rpartition("=")
        try:
            n = int(value)
        except ValueError:
            n = None
        if n is None or not lo <= n <= hi:
            raise argparse.ArgumentTypeError(
                f"'{text}': expected [LAYER=]N with N from {lo} to {hi}")
        return layer.strip().lower() or "*", n
    return parse


def defaults(key):
    return f"{key} " + " ".join(
        f"{n}={LAYER_FLOW.get(n, {}).get(key, FLOW[key])}" for n in LAYERS)


def parser():
    p = argparse.ArgumentParser(
        description="Draw a wallpaper mixing one or more collected layers.")
    p.add_argument("layers", nargs="*",
                   help=f"layers ({', '.join(LAYERS)}) or presets "
                        f"({', '.join(PRESETS)}); omit to choose in a menu")
    p.add_argument("-y", "--yes", action="store_true",
                   help="collect missing layers without asking")
    p.add_argument("--no-input", action="store_true",
                   help="never ask; skip layers that were never collected")
    p.add_argument("--view", choices=VIEWS, default=None,
                   help="default: asked in the menu, else flat")
    p.add_argument("--center-lon", type=float, default=None,
                   help="middle of the picture; 150 = Pacific-centred")
    p.add_argument("--center-lat", type=float, default=20, help="globe tilt")
    p.add_argument("--lat-min", type=float, default=-62)
    p.add_argument("--lat-max", type=float, default=84)
    p.add_argument("--width", type=int, default=3840)
    p.add_argument("--height", type=int, default=2160)
    p.add_argument("--line-alpha", type=float, default=None,
                   help="override the line opacity of every layer")
    p.add_argument("--max-size", type=float, default=None,
                   help="override the biggest circle size of every layer")
    p.add_argument("--labels", type=int, default=0,
                   help="name the N biggest nodes")
    p.add_argument("--coast", action=argparse.BooleanOptionalAction,
                   default=None,
                   help="coastline background; default: on if a chosen "
                        "layer asks for it (maritime, continental)")
    p.add_argument("--no-marks", action="store_true",
                   help="hide callouts such as shipping chokepoints")
    flows = p.add_argument_group(
        "flows", "per layer ('maritime=6') or for all layers ('6'). "
        "Defaults: " + "; ".join(defaults(k) for k in FLOW))
    flows.add_argument("--merge", nargs="+", type=level("merge"), default=[],
                       metavar="LAYER=N",
                       help="0-10: merge routes closer than 0.1 (1) to 2 "
                            "(10) degrees into corridors adding up their "
                            "usage; 0 = draw every route where it is")
    flows.add_argument("--thickness", nargs="+", type=level("thickness"),
                       default=[], metavar="LAYER=N",
                       help="1-10: how much thicker busy corridors get; "
                            "1 = all the same")
    p.add_argument("--data-dir", type=Path, default=DATA_DIR)
    p.add_argument("--out", type=Path, default=None,
                   help="default: images/<layers>[_view].png")
    return p


def ask(prompt, default=""):
    try:
        answer = input(prompt).strip()
    except EOFError:
        return default
    return answer or default


def confirm(question, default=True):
    answer = ask(f"{question} [{'Y/n' if default else 'y/N'}] ").lower()
    return answer.startswith(("y", "o")) if answer else default


def expand(tokens):
    """Layer names, presets or menu numbers -> ordered layer names."""
    names = []
    for token in tokens:
        t = token.strip().lower()
        if t.isdigit() and 1 <= int(t) <= len(LAYERS):
            picked = [LAYERS[int(t) - 1]]
        elif t in PRESETS:
            picked = PRESETS[t]
        elif t in LAYERS:
            picked = [t]
        else:
            raise ValueError(f"Unknown layer '{token}'. Choose from "
                             f"{', '.join(LAYERS)} or {', '.join(PRESETS)}.")
        names += [n for n in picked if n not in names]
    if not names:
        raise ValueError("Choose at least one layer.")
    return names


def choose_layers(data_dir):
    print("Layers:")
    for i, name in enumerate(LAYERS, 1):
        print(f"  {i}. {name:<12} {SOURCES[name].TITLE:<36} "
              f"{status(data_dir, name)}")
    print("Presets: " + ", ".join(f"{k} = {' + '.join(v)}"
                                  for k, v in PRESETS.items()))
    ready = [n for n in LAYERS if collected_at(data_dir, n)]
    default = " ".join(ready) or "all"
    while True:
        answer = ask(f"Layers to mix (numbers, names or a preset) "
                     f"[{default}]: ", default)
        try:
            return expand(answer.replace(",", " ").split())
        except ValueError as e:
            print(e)


def choose_view():
    while True:
        answer = ask(f"View: 1. flat map  2. globe  3. two globes "
                     f"[flat]: ", "flat").lower()
        if answer in ("1", "2", "3"):
            return VIEWS[int(answer) - 1]
        if answer in VIEWS:
            return answer
        print(f"Choose one of {', '.join(VIEWS)}.")


def choose_flows(layers, opts):
    """Ask merge and thickness for each layer (Enter keeps the value)."""
    if not confirm("Tune how flows are drawn (corridor merge 0-10, "
                   "thickness 1-10)?", default=False):
        return
    for key in FLOW:
        lo, hi = FLOW_RANGE[key]
        chosen = dict(getattr(opts, key))
        for net in layers:
            current = flow(net, opts, key)
            while True:
                answer = ask(f"  {net.name:<12} {key} {lo}-{hi} "
                             f"[{current}]: ", str(current))
                if answer.isdigit() and lo <= int(answer) <= hi:
                    chosen[net.name] = int(answer)
                    break
                print(f"  Enter a number from {lo} to {hi}.")
        setattr(opts, key, chosen)


def ensure(names, opts, interactive):
    """Collect never-collected layers when allowed; return the ready ones."""
    todo = [n for n in names if not collected_at(opts.data_dir, n) and (
        opts.yes or (interactive and confirm(
            f"'{n}' ({SOURCES[n].TITLE}) has no data yet. "
            f"Download and build it now?")))]
    if todo:
        gather(todo, default_options(opts.data_dir))
    ready = [n for n in names if collected_at(opts.data_dir, n)]
    for n in names:
        if n not in ready:
            print(f"Skipping {n}: not collected (python collect.py {n})")
    return ready


def default_out(names, view):
    label = next((k for k, v in PRESETS.items() if v == names),
                 "-".join(names))
    return IMAGES_DIR / f"{label}{'' if view == 'flat' else '_' + view}.png"


def main(argv=None):
    p = parser()
    opts = p.parse_args(argv)
    interactive = not opts.no_input and sys.stdin.isatty()
    menu = interactive and not opts.layers
    for key in FLOW:
        wrong = {n for n, _ in getattr(opts, key)} - {"*", *LAYERS}
        if wrong:
            p.error(f"--{key}: unknown layer(s) {', '.join(sorted(wrong))}")

    if opts.layers:
        try:
            names = expand(opts.layers)
        except ValueError as e:
            p.error(str(e))
    elif menu:
        names = choose_layers(opts.data_dir)
    else:
        names = [n for n in LAYERS if collected_at(opts.data_dir, n)]
        if not names:
            raise SystemExit("No layer collected yet: python collect.py all")

    if menu:
        ready = [n for n in names if collected_at(opts.data_dir, n)]
        if ready and confirm(f"Check the sources of {', '.join(ready)} "
                             f"for updates first?", default=False):
            gather(ready, default_options(opts.data_dir))
    names = ensure(names, opts, interactive)
    if not names:
        raise SystemExit("Nothing to draw.")
    layers = [load(opts.data_dir, n) for n in names]

    if opts.view is None:
        opts.view = choose_view() if menu else "flat"
    if menu:
        choose_flows(layers, opts)
    if opts.coast is None:
        opts.coast = any(net.style.get("coast") for net in layers)
    base = []
    if opts.coast:
        if ensure(["coastline"], opts, interactive):
            base = [load(opts.data_dir, "coastline")]
    if opts.out is None:
        opts.out = default_out(names, opts.view)
    print("Drawing " + " + ".join(net.title for net in layers))
    render(layers, opts, base)
