"""STAC logic with no QGIS imports, so it can be unit-tested on its own.

Every function takes an ``http`` object with two methods:
    http.get_json(url) -> dict
    http.post_json(url, body: dict) -> dict
"""
import time
import urllib.parse

PC_SAS = "https://planetarycomputer.microsoft.com/api/sas/v1/token/{collection}"

DEFAULT_CATALOGS = [
    {
        "name": "Microsoft Planetary Computer",
        "url": "https://planetarycomputer.microsoft.com/api/stac/v1",
        "sign": "planetary_computer",
        "note": "Sentinel-1/2, Landsat, NAIP (US 0.6 m aerial), Copernicus DEM, land cover, many more.",
    },
    {
        "name": "Element 84 Earth Search (AWS)",
        "url": "https://earth-search.aws.element84.com/v1",
        "note": "Sentinel-2 on AWS (public COGs), Copernicus DEM.",
    },
    {
        "name": "NRCan CCMEO Datacube (Canada)",
        "url": "https://datacube.services.geo.ca/pgstac/api",
        "note": "HRDEM lidar 1-2 m, CDEM/CDSM, land cover, Canadian mosaics.",
    },
    {
        "name": "NRCan EODMS (Canadian radar: RCM, Sentinel-1)",
        "url": "https://www.eodms-sgdot.nrcan-rncan.gc.ca/stac",
        "note": "RADARSAT Constellation Mission analysis-ready radar over Canada, Sentinel-1.",
    },
    {
        "name": "NASA Earthdata – LP DAAC (HLS, ASTER, NASADEM)",
        "url": "https://cmr.earthdata.nasa.gov/stac/LPCLOUD",
        "auth": "earthdata",
        "note": "HLS 30 m every 2-3 days, ASTER, NASADEM. Downloads use your NASA Earthdata login (Sources tab).",
    },
    {
        "name": "NASA Earthdata – ASF (OPERA ground movement, radar)",
        "url": "https://cmr.earthdata.nasa.gov/stac/ASF",
        "auth": "earthdata",
        "note": "OPERA ground movement (InSAR) over North America, radar. Downloads use your NASA Earthdata login.",
    },
]

STAC_INDEX_URL = "https://stacindex.org/api/catalogs"

# Asset keys, best first, when picking what to show / download.
ASSET_PREFERENCE = ["visual", "image", "rendered_tif", "data", "dem", "dtm", "dsm", "map", "B04", "red"]
RGB_KEYS = [("red", "green", "blue"), ("B04", "B03", "B02"), ("b04", "b03", "b02")]
RGB_PSEUDO = "RGB composite"


# ----------------------------------------------------------------------------- collections

def list_collections(http, base_url, max_pages=60):
    """Return every collection in a catalog as a list of compact dicts."""
    url = base_url.rstrip("/") + "/collections"
    out, seen = [], set()
    for _ in range(max_pages):
        doc = http.get_json(url)
        for c in doc.get("collections", []):
            if c.get("id") in seen:
                continue
            seen.add(c.get("id"))
            out.append(summarise_collection(c))
        nxt = _link(doc, "next")
        if not nxt or not nxt.get("href") or nxt["href"] == url:
            break
        url = nxt["href"]
    out.sort(key=lambda c: (c["title"] or c["id"]).lower())
    return out


def summarise_collection(c):
    ext = c.get("extent") or {}
    bbox = ((ext.get("spatial") or {}).get("bbox") or [[None]])[0]
    interval = ((ext.get("temporal") or {}).get("interval") or [[None, None]])[0]
    summ = c.get("summaries") or {}
    gsd = summ.get("gsd")
    if isinstance(gsd, list) and gsd:
        gsd = min(g for g in gsd if isinstance(g, (int, float))) if any(isinstance(g, (int, float)) for g in gsd) else None
    elif isinstance(gsd, dict):
        gsd = gsd.get("minimum")
    desc = (c.get("description") or "").strip()
    return {
        "id": c.get("id"),
        "title": c.get("title") or c.get("id"),
        "description": desc,
        "license": c.get("license") or "",
        "bbox": bbox if bbox and None not in bbox else None,
        "start": (interval[0] or "")[:10] if interval else "",
        "end": (interval[1] or "")[:10] if interval and len(interval) > 1 else "",
        "gsd": gsd,
        "keywords": c.get("keywords") or [],
    }


# ----------------------------------------------------------------------------- search

def search(http, base_url, collection_ids, bbox, datetime_range=None, max_items=100,
           max_cloud=None, progress=None, cancelled=None):
    """Search each collection separately (so one big collection can't crowd out the rest).

    bbox: [minx, miny, maxx, maxy] in EPSG:4326.
    datetime_range: "2024-01-01T00:00:00Z/2024-12-31T23:59:59Z" or None.
    max_cloud: drop items whose eo:cloud_cover is above this (items without it are kept).
    Returns (items, errors) where errors is a list of (collection, message).
    """
    url = base_url.rstrip("/") + "/search"
    items, errors = [], []
    for i, cid in enumerate(collection_ids):
        if cancelled and cancelled():
            break
        if progress:
            progress(i, len(collection_ids), cid)
        body = {"collections": [cid], "bbox": list(bbox), "limit": min(100, max_items)}
        if datetime_range:
            body["datetime"] = datetime_range
        try:
            got = 0
            try:
                doc = http.post_json(url, body)
            except Exception:
                # Fallback for catalogs without POST /search: OGC API Features items endpoint.
                q = {"bbox": ",".join(str(v) for v in bbox), "limit": body["limit"]}
                if datetime_range:
                    q["datetime"] = datetime_range
                doc = http.get_json(f"{base_url.rstrip('/')}/collections/{urllib.parse.quote(cid)}/items?"
                                    + urllib.parse.urlencode(q))
            for _ in range(50):
                for f in doc.get("features", []):
                    cc = (f.get("properties") or {}).get("eo:cloud_cover")
                    if max_cloud is not None and isinstance(cc, (int, float)) and cc > max_cloud:
                        continue
                    items.append(f)
                    got += 1
                    if got >= max_items:
                        break
                if got >= max_items or (cancelled and cancelled()):
                    break
                nxt = _link(doc, "next")
                if not nxt or not nxt.get("href"):
                    break
                if (nxt.get("method") or "GET").upper() == "POST":
                    nb = nxt.get("body") or {}
                    body = {**body, **nb} if nxt.get("merge") else (nb or body)
                    doc = http.post_json(nxt["href"], body)
                else:
                    doc = http.get_json(nxt["href"])
        except Exception as e:  # keep going with the other collections
            errors.append((cid, str(e)))
    if progress:
        progress(len(collection_ids), len(collection_ids), "")
    return items, errors


# ----------------------------------------------------------------------------- items & assets

# AWS "requester pays" buckets: free to list, but downloading bills an AWS account, so GDAL can't read them
# anonymously. Earth Search's Landsat and NAIP point here; Planetary Computer has free copies of both.
REQUESTER_PAYS = ("usgs-landsat", "naip-analytic", "naip-source", "naip-visualization",
                  "sentinel-s2-l1c", "sentinel-s2-l2a", "sentinel-s1-l1c")
NOT_FREE = "(requester pays – use Planetary Computer's copy)"


def requester_pays(href):
    h = (href or "").lower()
    for b in REQUESTER_PAYS:
        if h.startswith(f"s3://{b}/") or f"//{b}.s3." in h or f"s3.amazonaws.com/{b}/" in h:
            return True
    return False


def is_raster_asset(key, a):
    t = (a.get("type") or "").lower()
    href = (a.get("href") or "").lower().split("?")[0]
    roles = a.get("roles") or []
    if "thumbnail" in roles or "overview" in roles or key in ("thumbnail", "preview", "rendered_preview"):
        return False
    if requester_pays(a.get("href")):
        return False
    return "tiff" in t or href.endswith((".tif", ".tiff", ".vrt", ".jp2"))


def raster_assets(item):
    """Asset keys that GDAL can open as rasters, best first. Adds an RGB pseudo-asset when possible."""
    assets = item.get("assets") or {}
    keys = [k for k, a in assets.items() if is_raster_asset(k, a)]
    if not keys:
        return []

    def rank(k):
        return ASSET_PREFERENCE.index(k) if k in ASSET_PREFERENCE else len(ASSET_PREFERENCE)

    keys.sort(key=lambda k: (rank(k), k))
    if rgb_keys(item) and not any(k in ("visual", "image") for k in keys):
        keys.insert(0, RGB_PSEUDO)
    return keys


def no_asset_reason(item):
    """Why an item has no usable raster file, for the Asset column."""
    if any(requester_pays(a.get("href")) for a in (item.get("assets") or {}).values()):
        return NOT_FREE
    return "(no raster asset)"


def rgb_keys(item):
    assets = item.get("assets") or {}
    for trio in RGB_KEYS:
        if all(k in assets and is_raster_asset(k, assets[k]) for k in trio):
            return trio
    return None


def item_row(item):
    p = item.get("properties") or {}
    dt = p.get("datetime") or p.get("start_datetime") or ""
    gsd = p.get("gsd")
    if gsd is None:
        for a in (item.get("assets") or {}).values():
            if isinstance(a.get("gsd"), (int, float)):
                gsd = a["gsd"]
                break
    return {
        "id": item.get("id"),
        "collection": item.get("collection") or "",
        "datetime": dt[:19].replace("T", " "),
        "cloud": p.get("eo:cloud_cover"),
        "gsd": gsd,
        "platform": p.get("platform") or p.get("constellation") or "",
        "epsg": p.get("proj:epsg") or (p.get("proj:code") or "").replace("EPSG:", "") or None,
    }


def normalise_href(href):
    """Turn s3:// links into https so GDAL /vsicurl/ can read public buckets."""
    if href.startswith("s3://"):
        bucket, _, key = href[5:].partition("/")
        return f"https://{bucket}.s3.amazonaws.com/{key}"
    return href


# ----------------------------------------------------------------------------- signing

class Signer:
    """Adds short-lived SAS tokens to Planetary Computer blob URLs. Cached per collection."""

    def __init__(self, http):
        self.http = http
        self._tokens = {}

    def sign(self, href, collection, catalog):
        href = normalise_href(href)
        if (catalog or {}).get("sign") != "planetary_computer" or "blob.core.windows.net" not in href:
            return href
        if "?" in href and "sig=" in href:
            return href
        tok = self._tokens.get(collection)
        if not tok or tok[1] < time.time() + 300:
            doc = self.http.get_json(PC_SAS.format(collection=urllib.parse.quote(collection)))
            expiry = time.time() + 45 * 60
            tok = (doc["token"], expiry)
            self._tokens[collection] = tok
        return href + ("&" if "?" in href else "?") + tok[0]


# ----------------------------------------------------------------------------- catalog discovery

def discover_catalogs(http):
    """Public STAC APIs listed on stacindex.org (community index)."""
    doc = http.get_json(STAC_INDEX_URL)
    rows = doc if isinstance(doc, list) else doc.get("catalogs", [])
    out = []
    for r in rows:
        if not r.get("isApi") or r.get("isPrivate"):
            continue
        if (r.get("access") or "public") not in ("public", ""):
            continue
        if not r.get("url"):
            continue
        out.append({"name": r.get("title") or r["url"], "url": r["url"].rstrip("/"),
                    "note": (r.get("summary") or "").strip()[:300], "discovered": True})
    out.sort(key=lambda c: c["name"].lower())
    return out


def _link(doc, rel):
    for ln in doc.get("links", []) or []:
        if ln.get("rel") == rel:
            return ln
    return None


# ----------------------------------------------------------------------------- search everything

def collection_relevant(col, bbox, date_from=None, date_to=None):
    """Skip collections whose published extent can't overlap the area or dates. Unknown extent = keep."""
    cb = col.get("bbox")
    if cb and len(cb) in (4, 6) and None not in cb:
        minx, miny, maxx, maxy = (cb[0], cb[1], cb[3], cb[4]) if len(cb) == 6 else cb
        crosses_antimeridian = minx > maxx
        if not crosses_antimeridian and (maxx < bbox[0] or minx > bbox[2] or maxy < bbox[1] or miny > bbox[3]):
            return False
    if date_from and col.get("end") and col["end"] < date_from:
        return False
    if date_to and col.get("start") and col["start"] > date_to:
        return False
    return True


def search_all(http_factory, jobs, bbox, datetime_range=None, max_items=100, max_cloud=None,
               progress=None, cancelled=None, workers=8, mapper=None):
    """Run many (catalog_url, collection_id) searches in parallel.
    http_factory() makes one http client per worker thread.
    Returns ({catalog_url: [items]}, [(catalog_url, collection, error)])."""
    import threading
    from concurrent.futures import ThreadPoolExecutor, as_completed

    local = threading.local()

    def one(job):
        url, cid = job
        if cancelled and cancelled():
            return url, cid, [], None
        if not hasattr(local, "http"):
            local.http = http_factory()
        items, errs = search(local.http, url, [cid], bbox, datetime_range, max_items, max_cloud,
                             cancelled=cancelled)
        return url, cid, items, (errs[0][1] if errs else None)

    results, errors, done = {}, [], 0
    if not jobs:
        return results, errors

    def default_mapper(fn, js, n):
        with ThreadPoolExecutor(max_workers=max(1, min(n, len(js)))) as ex:
            futs = {ex.submit(fn, j): j for j in js}
            for f in as_completed(futs):
                try:
                    yield futs[f], f.result(), None
                except Exception as e:
                    yield futs[f], None, e

    for job, out, exc in (mapper or default_mapper)(one, jobs, workers):
        if exc is not None:
            out = (job[0], job[1], [], str(exc))
        url, cid, items, err = out
        done += 1
        if err:
            errors.append((url, cid, err))
        if items:
            results.setdefault(url, []).extend(items)
        if progress:
            progress(done, len(jobs), cid)
    for url in results:  # newest first within each catalog
        results[url].sort(key=lambda it: (it.get("properties") or {}).get("datetime") or "", reverse=True)
    return results, errors


# ----------------------------------------------------------------------------- dataset type

_TYPE_RULES = [
    ("Lidar points", r"point.?cloud|copc|\blaz\b"),
    ("Elevation", r"\bdem\b|dsm|dtm|elevation|hrdem|cdem|cdsm|nasadem|srtm|alos.?dem|3dep|terrain|-dem-|mrdem"),
    ("Ground movement", r"(^|[^a-z])disp([^a-z]|$)|displacement|deformation|insar"),
    ("Land cover", r"land.?cover|landcover|lulc|worldcover|land.?use|wetland"),
    ("Water", r"water|flood|hydro|jrc-gsw"),
    ("Aerial photo", r"naip|ortho|aerial|imagery-program|high-resolution-imagery"),
    ("Radar", r"sentinel-1|\bs1\b|rcm|radarsat|sar\b|\bgrd\b|\brtc\b|alos-palsar|nisar|backscatter"),
    ("Thermal / climate", r"modis-1[01]|lst|temperature|daymet|era5|climate|precip"),
    ("Optical imagery", r"sentinel-2|landsat|\bhls|aster|modis|viirs|spot|planet|optical|multispectral"),
]


def dataset_type(item, collection=None):
    """Short human label for what kind of data an item is."""
    import re as _re
    p = item.get("properties") or {}
    if any(k.startswith("sar:") for k in p):
        return "Radar"
    text = " ".join([item.get("collection") or "", (collection or {}).get("title") or "",
                     " ".join(map(str, (collection or {}).get("keywords") or []))]).lower()
    for label, pat in _TYPE_RULES:
        if _re.search(pat, text):
            return label
    if "eo:cloud_cover" in p or any(k.startswith("eo:") for k in p):
        return "Optical imagery"
    return "Other"
