"""Data collection: every source downloads its data and builds one layer.

A source module provides NAME, TITLE, STYLE, collect(opts) -> Network and,
optionally, add_arguments(parser) for its own options.
"""
from . import airports, cables, coastline, continental, maritime

SOURCES = {m.NAME: m for m in (airports, maritime, cables, continental,
                               coastline)}
# layers that can be mixed in a wallpaper; "base" ones (coastline) are drawn
# underneath when --coast is on
LAYERS = [n for n, m in SOURCES.items() if not m.STYLE.get("base")]
