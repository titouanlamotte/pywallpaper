"""Sphere geometry shared by data collection and rendering."""
import numpy as np

EARTH_KM = 6371.0


def wrap(lon):
    return (lon + 180) % 360 - 180


def to_xyz(lonlat):
    lon, lat = np.radians(np.asarray(lonlat, dtype=float)).T
    return np.stack([np.cos(lat) * np.cos(lon),
                     np.cos(lat) * np.sin(lon), np.sin(lat)], axis=-1)


def great_circle(a, b, step=2.0):
    """Shortest path on the sphere between two (lon, lat) points."""
    p, q = to_xyz(a), to_xyz(b)
    angle = np.arccos(np.clip(p @ q, -1, 1))
    if angle < 1e-6:
        return np.array([a, b], dtype=float)
    n = int(np.ceil(np.degrees(angle) / step)) + 1
    t = np.linspace(0, 1, n)[:, None]
    v = (np.sin((1 - t) * angle) * p + np.sin(t * angle) * q) / np.sin(angle)
    return np.stack([np.degrees(np.arctan2(v[:, 1], v[:, 0])),
                     np.degrees(np.arcsin(np.clip(v[:, 2], -1, 1)))], axis=1)


def densify(line, step=2.0):
    """Add points along a published path, crossing the date line correctly."""
    xy = np.array(line, dtype=float)[:, :2]
    xy[:, 0] = np.unwrap(xy[:, 0], period=360)
    out = [xy[:1]]
    for a, b in zip(xy[:-1], xy[1:]):
        n = max(1, int(np.ceil(np.abs(b - a).max() / step)))
        out.append(a + (b - a) * (np.arange(1, n + 1) / n)[:, None])
    return np.concatenate(out)


def distance_km(points, centre):
    return EARTH_KM * np.arccos(np.clip(to_xyz(points) @ to_xyz(centre), -1, 1))
