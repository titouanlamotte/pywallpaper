"""Layer format: collection writes data/networks/<name>.json, rendering reads it."""
import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

FORMAT = 1


@dataclass
class Network:
    name: str
    title: str = ""
    credit: str = ""
    nodes: dict = field(default_factory=dict)  # id -> [lon, lat, label]
    size: dict = field(default_factory=dict)   # id -> number setting circle size
    lines: list = field(default_factory=list)  # [[[lon, lat], ...], weight]
    arcs: list = field(default_factory=list)   # [id_a, id_b, weight] great circles
    marks: list = field(default_factory=list)  # [lon, lat, text, dx, dy] callouts
    style: dict = field(default_factory=dict)  # line_alpha, max_size, coast, base
    meta: dict = field(default_factory=dict)

    def prune(self):
        """Keep only nodes that get a circle or anchor an arc."""
        used = set(self.size)
        for a, b, _ in self.arcs:
            used.update((a, b))
        self.nodes = {k: v for k, v in self.nodes.items() if k in used}
        self.size = {k: v for k, v in self.size.items() if k in self.nodes}
        return self

    def save(self, data_dir):
        path = network_path(data_dir, self.name)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.meta = {**self.meta, "format": FORMAT, "collected": time.time()}
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(asdict(self), separators=(",", ":")),
                       encoding="utf-8")
        tmp.replace(path)
        return path


def network_path(data_dir, name):
    return Path(data_dir) / "networks" / f"{name}.json"


def collected_at(data_dir, name):
    path = network_path(data_dir, name)
    return path.stat().st_mtime if path.exists() else None


def status(data_dir, name):
    t = collected_at(data_dir, name)
    if t is None:
        return "not collected"
    return time.strftime("ready, %Y-%m-%d %H:%M", time.localtime(t))


def load(data_dir, name):
    data = json.loads(network_path(data_dir, name).read_text(encoding="utf-8"))
    if data.get("meta", {}).get("format") != FORMAT:
        raise SystemExit(f"{name}: layer saved in an older format, "
                         f"rebuild it with: python collect.py {name}")
    return Network(**data)
