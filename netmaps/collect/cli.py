"""Command line for data collection: python collect.py --help"""
import argparse
import sys
from pathlib import Path

from .. import DATA_DIR
from ..network import status
from . import SOURCES


def parser():
    p = argparse.ArgumentParser(
        description="Download data and build map layers in data/networks/.")
    p.add_argument("sources", nargs="*",
                   help=f"any of: {', '.join(SOURCES)}, or 'all'. "
                        "Without any, show what is collected.")
    p.add_argument("--data-dir", type=Path, default=DATA_DIR)
    p.add_argument("--refresh", action="store_true",
                   help="force a full new download")
    p.add_argument("--offline", action="store_true",
                   help="rebuild layers from saved downloads, no requests")
    p.add_argument("--check-every", type=float, default=24,
                   help="hours between checks for new data")
    for module in SOURCES.values():
        if hasattr(module, "add_arguments"):
            module.add_arguments(p)
    return p


def default_options(data_dir):
    """Options as if collect.py was run without flags."""
    opts = parser().parse_args([])
    opts.data_dir = Path(data_dir)
    return opts


def gather(names, opts):
    """Collect each source and save its layer; returns the names that failed."""
    failed = []
    for name in names:
        print(f"== {name}: {SOURCES[name].TITLE}")
        try:
            net = SOURCES[name].collect(opts)
        except (Exception, SystemExit) as e:   # sources exit on unusable data
            print(f"\n{name} failed: {e}")
            failed.append(name)
            continue
        print(f"Saved {net.save(opts.data_dir)}")
    return failed


def print_status(data_dir):
    for name, module in SOURCES.items():
        print(f"  {name:<12} {module.TITLE:<40} {status(data_dir, name)}")


def main(argv=None):
    p = parser()
    opts = p.parse_args(argv)
    names = list(SOURCES) if "all" in opts.sources else opts.sources
    unknown = [n for n in names if n not in SOURCES]
    if unknown:
        p.error(f"unknown source(s): {', '.join(unknown)}")
    if not names:
        print_status(opts.data_dir)
        return
    sys.exit(1 if gather(names, opts) else 0)
