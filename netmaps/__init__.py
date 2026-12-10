"""netmaps: network wallpapers.

collect/  downloads data and builds layers in data/networks/  (collect.py)
render/   draws one or several layers into a PNG              (wallpaper.py)
network   the layer format both sides share
geo       sphere geometry both sides share
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
IMAGES_DIR = ROOT / "images"
