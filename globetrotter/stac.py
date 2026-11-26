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
ASSET_PREFERENCE = ["visual", "image", "rendered_tif", "data", "dem", "dsm", "dtm", "map", "B04", "red"]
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

def is_raster_asset(key, a):
    t = (a.get("type") or "").lower()
    href = (a.get("href") or "").lower().split("?")[0]
    roles = a.get("roles") or []
    if "thumbnail" in roles or "overview" in roles or key in ("thumbnail", "preview", "rendered_preview"):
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
