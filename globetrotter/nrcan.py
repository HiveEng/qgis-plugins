"""Natural Resources Canada vector services: flood data and CanElevation lidar point clouds.

Flood (all Open Government Licence – Canada):
  * Canada Flood Map Inventory (CFM), NRCan's published National Flood Hazard Data Layer (NFHDL) – outlines of areas with a flood hazard map, who owns it and how to get it.
      server_serveur/rest/services/NRCan/canada_flood_map_inventory_en/MapServer/0
  * Historical Flood Events (HFE) – documented floods since the 1700s with dates, cause, evacuations, deaths.
      server_serveur/rest/services/NRCan/historical_flood_event_en/MapServer/0
  * Floods in Canada (Emergency Geomatics Service) – satellite-mapped open-water flood extents, archive
    since 2005 plus the current year.
      egs_sgu/rest/services/Flood_Inondation/EGS_Flood_Product_{Archive,Current}_en/MapServer/1
Lidar point clouds – CanElevation tile index with a direct link to each .copc.laz file on a public
  AWS bucket (no account needed).
      server_serveur/rest/services/NRCan/lidar_point_cloud_canelevation_en/MapServer/1

No QGIS imports: functions take an `http` object with get_json(url).
"""
import datetime
import os
import urllib.parse

HOST = "https://maps-cartes.services.geo.ca"
CFM_LAYER = HOST + "/server_serveur/rest/services/NRCan/canada_flood_map_inventory_en/MapServer/0"
HFE_LAYER = HOST + "/server_serveur/rest/services/NRCan/historical_flood_event_en/MapServer/0"
EGS_ARCHIVE = HOST + "/egs_sgu/rest/services/Flood_Inondation/EGS_Flood_Product_Archive_en/MapServer/1"
EGS_CURRENT = HOST + "/egs_sgu/rest/services/Flood_Inondation/EGS_Flood_Product_Current_en/MapServer/1"
PC_LAYER = HOST + "/server_serveur/rest/services/NRCan/lidar_point_cloud_canelevation_en/MapServer/1"
FLOOD_ATTRIBUTION = "Natural Resources Canada, flood mapping data (Open Government Licence – Canada)"
PC_ATTRIBUTION = "Natural Resources Canada, CanElevation lidar point clouds (Open Government Licence – Canada)"

# key -> (label, geometry, fields)
FLOOD_PARTS = {
    "extents": ("Flood extents mapped from satellite (2005–now)", "MultiPolygon", [
        ("flood_date", str, "Date mapped"), ("river_or_area", str, "River / area"), ("sensor", str, "Satellite"),
        ("confidence", str, "Confidence"), ("product", str, "Product file"), ("notes", str, "Notes"),
        ("period", str, "Archive or current year"), ("package_url", str, "Download package")]),
    "events": ("Historical flood events", "MultiPoint", [
        ("event_name", str, "Event"), ("year", str, "Year"), ("start_date", str, "Start"), ("end_date", str, "End"),
        ("season", str, "Season"), ("cause", str, "Cause"), ("evacuation", str, "Evacuations"), ("deaths", str, "Deaths"),
        ("province", str, "Province / territory"), ("summary", str, "Summary"), ("source", str, "Source")]),
    "maps": ("Flood hazard map inventory (NFHDL)", "MultiPolygon", [
        ("study_name", str, "Study"), ("study_date", str, "Study date"), ("status", str, "Study status"),
        ("availability", str, "Availability"), ("availability_note", str, "How to get it"),
        ("owner", str, "Data owner"), ("link", str, "Link"), ("province", str, "Province / territory"),
        ("description", str, "Description")]),
}
FLOOD_DEFAULT = list(FLOOD_PARTS)

PC_FIELDS = [("tile", str, "Tile"), ("project", str, "Lidar project"), ("provider", str, "Provider"),
             ("file_name", str, "File name"), ("url", str, "Download link")]


def _query(http, url, bbox, page=2000, max_features=20000, cancelled=None):
    """Features (Esri JSON, lon/lat) of an ArcGIS layer intersecting bbox, paged."""
    out, offset = [], 0
    while len(out) < max_features:
        if cancelled and cancelled():
            break
        q = {"where": "1=1", "geometry": ",".join(str(v) for v in bbox), "geometryType": "esriGeometryEnvelope",
             "inSR": "4326", "spatialRel": "esriSpatialRelIntersects", "outFields": "*", "returnGeometry": "true",
             "outSR": "4326", "f": "json", "resultOffset": str(offset), "resultRecordCount": str(page)}
        doc = http.get_json(f"{url}/query?" + urllib.parse.urlencode(q))
        if "error" in doc:
            raise RuntimeError("NRCan map service: " + str(doc["error"])[:300])
        feats = doc.get("features", [])
        out.extend(feats)
        if not feats or not doc.get("exceededTransferLimit"):
            break
        offset += len(feats)
    return out[:max_features]


def esri_geometry(g):
    """Esri JSON polygon / multipoint / point -> GeoJSON-style geometry."""
    from .census import esri_to_feature
    if not g:
        return None
    if "rings" in g:
        return esri_to_feature({"geometry": g})["geometry"]
    if "points" in g:
        return {"type": "MultiPoint", "coordinates": [p[:2] for p in g["points"]]}
    if "x" in g and g.get("x") is not None:
        return {"type": "MultiPoint", "coordinates": [[g["x"], g["y"]]]}
    return None


def _date(v):
    if v in (None, ""):
        return ""
    if isinstance(v, (int, float)):
        try:
            return datetime.datetime.utcfromtimestamp(v / 1000).strftime("%Y-%m-%d")
        except (OverflowError, OSError, ValueError):
            return ""
    return str(v)[:10]


def _s(v):
    return "" if v is None else str(v).strip()


def extent_values(a, period):
    return {"flood_date": _date(a.get("date_utc") or a.get("datetime_utc")),
            "river_or_area": _s(a.get("target_name")).split(" | ")[0], "sensor": _s(a.get("sensor_name")),
            "confidence": _s(a.get("confidence_level")), "product": _s(a.get("product_file_name")),
            "notes": _s(a.get("product_notes")), "period": period, "package_url": _s(a.get("package_url"))}


def event_values(a):
    return {"event_name": _s(a.get("event_name")), "year": _s(a.get("year")), "start_date": _date(a.get("start_date")),
            "end_date": _date(a.get("end_date")), "season": _s(a.get("season")),
            "cause": _s(a.get("flood_cause_description") or a.get("flood_cause")),
            "evacuation": _s(a.get("evacuation")), "deaths": _s(a.get("death")),
            "province": _s(a.get("province_territory_description") or a.get("province_territory")),
            "summary": _s(a.get("event_summary")), "source": _s(a.get("source_description") or a.get("source"))}


def map_values(a):
    return {"study_name": _s(a.get("study_name")), "study_date": _date(a.get("study_date")),
            "status": _s(a.get("study_status_en")), "availability": _s(a.get("availability_status_en_1")),
            "availability_note": _s(a.get("availability_status_description_en_1")),
            "owner": _s(a.get("data_owner_en")), "link": _s(a.get("public_link")),
            "province": _s(a.get("province_or_territory_description_en_1")), "description": _s(a.get("description_en"))}


def fetch_flood(http, bbox, wanted=None, cancelled=None, progress=None):
    """{part: [{'geometry', 'values'}]} for the wanted flood parts."""
    wanted = [k for k in FLOOD_PARTS if k in (wanted or FLOOD_DEFAULT)]
    out = {}
    for i, key in enumerate(wanted):
        if cancelled and cancelled():
            break
        rows = []
        if key == "extents":
            for url, period in ((EGS_ARCHIVE, "archive"), (EGS_CURRENT, "current year")):
                rows += [(f, extent_values(f.get("attributes") or {}, period))
                         for f in _query(http, url, bbox, cancelled=cancelled)]
            rows.sort(key=lambda r: r[1]["flood_date"], reverse=True)
        elif key == "events":
            rows = [(f, event_values(f.get("attributes") or {})) for f in _query(http, HFE_LAYER, bbox, cancelled=cancelled)]
            rows.sort(key=lambda r: (r[1]["start_date"] or r[1]["year"]), reverse=True)
        else:
            rows = [(f, map_values(f.get("attributes") or {})) for f in _query(http, CFM_LAYER, bbox, cancelled=cancelled)]
        out[key] = [{"geometry": g, "values": v} for f, v in rows if (g := esri_geometry(f.get("geometry")))]
        if progress:
            progress((i + 1) / len(wanted))
    return out


def flood_summary(parts):
    bits = []
    if "extents" in parts:
        n = len(parts["extents"])
        dates = sorted({r["values"]["flood_date"][:4] for r in parts["extents"] if r["values"]["flood_date"]})
        bits.append(f"{n} mapped flood extent{'s' * (n != 1)}" + (f" ({dates[0]}–{dates[-1]})" if len(dates) > 1 else
                                                              (f" ({dates[0]})" if dates else "")))
    if "events" in parts:
        n = len(parts["events"])
        bits.append(f"{n} historical event{'s' * (n != 1)}")
    if "maps" in parts:
        n = len(parts["maps"])
        bits.append(f"{n} flood hazard map{'s' * (n != 1)} on record (NFHDL)")
    return "NRCan flood data · " + ", ".join(bits)


def fetch_pointclouds(http, bbox, max_tiles=2000, cancelled=None):
    out = []
    for f in _query(http, PC_LAYER, bbox, max_features=max_tiles, cancelled=cancelled):
        a = f.get("attributes") or {}
        url = _s(a.get("url"))
        g = esri_geometry(f.get("geometry"))
        if not g or not url:
            continue
        out.append({"geometry": g, "values": {"tile": _s(a.get("tile_name")), "project": _s(a.get("project")),
                                              "provider": _s(a.get("provider")),
                                              "file_name": os.path.basename(urllib.parse.urlparse(url).path),
                                              "url": url}})
    out.sort(key=lambda r: (r["values"]["project"], r["values"]["tile"]))
    return out


def pointcloud_summary(tiles):
    projects = sorted({t["values"]["project"] for t in tiles})
    p = f" from {len(projects)} project{'s' * (len(projects) != 1)}" if projects else ""
    return f"Lidar point clouds (CanElevation) · {len(tiles)} tile{'s' * (len(tiles) != 1)}{p}"
