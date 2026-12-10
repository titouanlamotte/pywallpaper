"""Collection helpers: cached downloads, data folders, CSV export."""
import csv
import json
import re
import ssl
import time
import urllib.error
import urllib.request
from pathlib import Path

# Python 3.13+ rejects CA certificates whose Basic Constraints is not marked
# critical (common with corporate proxies). Certificates, chain and host name
# are still fully verified; only that one strictness flag is relaxed.
SSL_CONTEXT = ssl.create_default_context()
SSL_CONTEXT.verify_flags &= ~getattr(ssl, "VERIFY_X509_STRICT", 0)


def raw_dir(opts, source):
    """Downloads exactly as received from the source."""
    return Path(opts.data_dir) / "raw" / source


def cache_dir(opts, source):
    """Expensive intermediate results (e.g. computed sea routes)."""
    return Path(opts.data_dir) / "cache" / source


def csv_path(opts, name):
    return Path(opts.data_dir) / "csv" / name


class RateLimited(Exception):
    def __init__(self, wait):
        super().__init__(f"rate limited, retry after {wait}s")
        self.wait = wait


def request_json(url, headers=None, retries=6):
    """GET JSON. Waits when the server says "too many requests".

    Returns (data, response_headers); data is None for "304 Not Modified".
    """
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": "netmaps", **(headers or {})})
            with urllib.request.urlopen(req, timeout=120,
                                        context=SSL_CONTEXT) as r:
                data, info = json.load(r), r.headers
            error = data.get("error") if isinstance(data, dict) else None
            if error and error.get("code") == 429:   # ArcGIS: 429 inside 200
                found = re.search(r"Retry after (\d+)", str(error))
                raise RateLimited(int(found[1]) if found else 60)
            if error:
                raise RuntimeError(f"Server error: {error}")
            return data, info
        except urllib.error.HTTPError as e:
            if e.code == 304:
                return None, e.headers
            if e.code not in (429, 503) or attempt == retries:
                raise
            after = e.headers.get("Retry-After", "")
            wait = int(after) if after.isdigit() else 60
        except RateLimited as e:
            if attempt == retries:
                raise
            wait = e.wait
        wait += 5 + 10 * attempt                     # back off a bit more
        print(f"\n  Server busy, waiting {wait}s ...")
        time.sleep(wait)


def save_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    tmp.replace(path)                # never leaves a half-written file


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def is_fresh(meta, max_age_hours):
    return time.time() - meta.get("checked", 0) < max_age_hours * 3600


def fetch_json(url, cache, opts, max_age=None, pause=0.0):
    """Cached download that only transfers a file when it has changed."""
    cache = Path(cache)
    meta_file = cache.with_name(cache.name + ".meta")
    meta = load_json(meta_file) if meta_file.exists() else {}
    max_age = opts.check_every if max_age is None else max_age
    if cache.exists() and not opts.refresh and (
            opts.offline or is_fresh(meta, max_age)):
        return load_json(cache)
    if opts.offline:
        raise SystemExit(f"--offline, but {cache} was never downloaded")
    headers = {}
    if cache.exists() and not opts.refresh:
        if meta.get("etag"):
            headers["If-None-Match"] = meta["etag"]
        if meta.get("modified"):
            headers["If-Modified-Since"] = meta["modified"]
    try:
        data, info = request_json(url, headers)
    except Exception as e:
        if not cache.exists():
            raise
        print(f"\n  Update check failed ({e}); using saved {cache.name}")
        return load_json(cache)
    time.sleep(pause)
    if data is None:                                  # unchanged on server
        data = load_json(cache)
    else:
        save_json(cache, data)
        meta = {"etag": info.get("ETag"), "modified": info.get("Last-Modified")}
    meta["checked"] = time.time()
    save_json(meta_file, meta)
    return data


def write_csv(path, header, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
