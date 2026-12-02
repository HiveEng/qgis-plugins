"""Generic helpers for ArcGIS REST layers and OGC API feature collections.

Sources built on these return a QGIS-free payload: payload["layers"] = [
    {"name", "geom" ("MultiPolygon" | "MultiLineString" | "MultiPoint" | "Point"), "fields": [(name, type, alias)],
     "rows": [{"geometry": GeoJSON-style dict, "values": {name: value}}], "style": {...}, "attribution"}]
which special.layers() turns into styled memory layers.
"""
import datetime
import urllib.parse


def query(http, url, bbox, where="1=1", page=1000, max_features=20000, cancelled=None, out_fields="*"):
    """Features (Esri JSON, lon/lat) of an ArcGIS layer intersecting bbox, paged."""
    out, offset = [], 0
    while len(out) < max_features:
        if cancelled and cancelled():
            break
        q = {"where": where, "geometry": ",".join(str(v) for v in bbox), "geometryType": "esriGeometryEnvelope",
             "inSR": "4326", "spatialRel": "esriSpatialRelIntersects", "outFields": out_fields,
             "returnGeometry": "true", "outSR": "4326", "f": "json",
             "resultOffset": str(offset), "resultRecordCount": str(min(page, max_features - len(out)))}
        doc = http.get_json(f"{url}/query?" + urllib.parse.urlencode(q))
        if not isinstance(doc, dict):
            break
        if "error" in doc:
            raise RuntimeError("map service: " + str(doc["error"])[:300])
        feats = doc.get("features", [])
        out.extend(feats)
        if not feats or not (doc.get("exceededTransferLimit") or
                             (doc.get("properties") or {}).get("exceededTransferLimit")):
            break
        offset += len(feats)
    return out[:max_features]


def layer_by_name(http, service_url, prefix):
    """Id of the first layer whose name starts with prefix (layer names that change yearly, e.g. NPRI)."""
    doc = http.get_json(service_url + "?f=json")
    for lyr in doc.get("layers", []):
        if str(lyr.get("name", "")).lower().startswith(prefix.lower()):
            return lyr["id"]
    raise RuntimeError(f"no layer named '{prefix}…' in {service_url}")


def geometry(g):
    """Esri JSON geometry -> GeoJSON-style dict (polygons keep holes; lines and points become multi)."""
    if not g:
        return None
    if "rings" in g:
        from .census import esri_to_feature
        return esri_to_feature({"geometry": g})["geometry"]
    if "paths" in g:
        paths = [[p[:2] for p in path] for path in g["paths"] if len(path) > 1]
        return {"type": "MultiLineString", "coordinates": paths} if paths else None
    if "points" in g:
        return {"type": "MultiPoint", "coordinates": [p[:2] for p in g["points"]]} if g["points"] else None
    if g.get("x") is not None and g.get("y") is not None and g.get("x") == g.get("x"):
        return {"type": "Point", "coordinates": [g["x"], g["y"]]}
    return None


def epoch_date(v):
    """Esri epoch milliseconds (or ISO text) -> YYYY-MM-DD."""
    if v in (None, "", 0):
        return ""
    if isinstance(v, (int, float)):
        try:
            return datetime.datetime.utcfromtimestamp(v / 1000).strftime("%Y-%m-%d")
        except (OverflowError, OSError, ValueError):
            return ""
    s = str(v).strip()
    return s[:10] if len(s) >= 10 and s[4] == "-" else s


def text(v):
    if v is None:
        return ""
    s = str(v).strip()
    return "" if s.lower() in ("null", "none", "<null>") else s


def number(v):
    try:
        if v in (None, ""):
            return None
        f = float(str(v).replace(",", "").replace("$", ""))
        return round(f, 3)
    except (TypeError, ValueError):
        return None


def get(a, *names):
    """First non-empty attribute among names (case-insensitive)."""
    low = {k.lower(): v for k, v in a.items()}
    for n in names:
        v = a.get(n, low.get(n.lower()))
        if v not in (None, ""):
            return v
    return None


def rows_from(feats, mapper, geom=geometry):
    out = []
    for f in feats:
        g = geom(f.get("geometry"))
        if g:
            out.append({"geometry": g, "values": mapper(f.get("attributes") or f.get("properties") or {})})
    return out


def ogc_items(http, url, bbox=None, params=None, page=500, max_features=5000, cancelled=None):
    """GeoJSON features of an OGC API – Features collection (e.g. api.weather.gc.ca), paged."""
    out, offset = [], 0
    while len(out) < max_features:
        if cancelled and cancelled():
            break
        q = dict(params or {})
        q.update({"f": "json", "limit": str(min(page, max_features - len(out))), "offset": str(offset)})
        if bbox:
            q["bbox"] = ",".join(str(v) for v in bbox)
        doc = http.get_json(f"{url}/items?" + urllib.parse.urlencode(q))
        feats = doc.get("features", []) if isinstance(doc, dict) else []
        out.extend(feats)
        matched = doc.get("numberMatched") if isinstance(doc, dict) else None
        if not feats or (matched is not None and offset + len(feats) >= matched) or len(feats) < int(q["limit"]):
            break
        offset += len(feats)
    return out[:max_features]


def flatten_geojson(g):
    """GeoJSON geometry -> same dict (OGC API already returns GeoJSON)."""
    return g if g and g.get("coordinates") not in (None, []) else None
