"""Nova Scotia Geomatics Centre (NSGI) services.

Water – Nova Scotia Topographic Database (NSTDB) 1:10,000 water theme,
  BASE/BASE_NSTDB_10k_Water_UT83/MapServer (query, GeoJSON, 2000 per page):
    1 Hydrography Points (rocks, falls...), 3 Dry line features (dams, wharves, locks),
    4 Wet line features (rivers, streams, coast, canals), 6 Dry polygons (dams, wharves, breakwaters),
    7 Rapids, 8 Wet polygons (lakes, rivers, coastal water, swamps).
Lidar – DataLocator Elevation Explorer index, ELEV/ELEV_LIDAR_ELEVATION_UT83/MapServer (1000 per page):
    0 Project Areas, 2 LIDAR Tiles (1 km LAZ point-cloud tiles), 3 10K Derived Products
    (DEM, DSM, hillshade, CHM, intensity, slope, aspect ... per 1:10,000 map sheet).
  The tile files themselves are downloaded one at a time from the Elevation Explorer.

No QGIS imports: functions take an `http` object with get_json(url).
"""
import datetime
import urllib.parse

WATER_SERVICE = "https://nsgiwa.novascotia.ca/arcgis/rest/services/BASE/BASE_NSTDB_10k_Water_UT83/MapServer"
LIDAR_SERVICE = "https://nsgiwa.novascotia.ca/arcgis/rest/services/ELEV/ELEV_LIDAR_ELEVATION_UT83/MapServer"
EXPLORER = "https://nsgi.novascotia.ca/datalocator/elevation/"
WATER_ATTRIBUTION = "Province of Nova Scotia, NSTDB 1:10,000 Water (Open Government Licence – Nova Scotia)"
LIDAR_ATTRIBUTION = "Province of Nova Scotia, DataLocator Elevation Explorer lidar index (Open Government Licence – Nova Scotia)"

# key -> (layer id, layer name, geometry, label)
WATER_LAYERS = [
    ("wet_lines", 4, "MultiLineString", "Rivers, streams & shoreline"),
    ("wet_polys", 8, "MultiPolygon", "Lakes, rivers, coastal water & wetlands"),
    ("dry_lines", 3, "MultiLineString", "Dams, wharves & locks (lines)"),
    ("dry_polys", 6, "MultiPolygon", "Dams, wharves & breakwaters (areas)"),
    ("rapids", 7, "MultiPolygon", "Rapids"),
    ("points", 1, "Point", "Hydrography points (rocks, falls)"),
]
WATER_DEFAULT = [k for k, *_r in WATER_LAYERS]

WATER_FIELDS = [("feat_code", str, "Feature code"), ("feat_desc", str, "Feature"),
                ("name", str, "Name"), ("name_2", str, "Second name"),
                ("z_m", float, "Elevation (m, CGVD2013)"), ("length_m", float, "Length (m)"),
                ("area_m2", float, "Area (m²)")]

# Derived-product codes used by the Elevation Explorer.
PRODUCTS = {"LAZ": "Point cloud (LAZ)", "DEM": "Bare-earth DEM", "RAW_DEM": "Raw DEM", "DSM": "Surface model (DSM)",
            "HILL": "Hillshade", "CHM": "Canopy height (CHM)", "INT": "Intensity", "SLP": "Slope", "ASP": "Aspect"}
LIDAR_DEFAULT = ["DEM", "DSM", "LAZ"]

LIDAR_FIELDS = [("product", str, "Product"), ("product_code", str, "Product code"), ("tile", str, "Tile / map sheet"),
                ("file_name", str, "File name"), ("project", str, "Project number"), ("project_name", str, "Project"),
                ("year", str, "Year flown"), ("resolution", str, "Resolution"), ("size_mb", float, "Size (MB)"),
                ("vertical_datum", str, "Vertical datum"), ("reference", str, "Explorer reference"),
                ("get_it", str, "Download from")]


def _query_pages(http, url, bbox, fmt, page, max_features, cancelled=None, progress=None):
    """All features of an ArcGIS layer intersecting bbox (lon/lat), paged."""
    out, offset = [], 0
    while len(out) < max_features:
        if cancelled and cancelled():
            break
        q = {"geometry": ",".join(str(v) for v in bbox), "geometryType": "esriGeometryEnvelope",
             "inSR": "4326", "spatialRel": "esriSpatialRelIntersects", "outFields": "*",
             "returnGeometry": "true", "outSR": "4326", "f": fmt,
             "resultOffset": str(offset), "resultRecordCount": str(page)}
        doc = http.get_json(f"{url}/query?" + urllib.parse.urlencode(q))
        if isinstance(doc, dict) and "error" in doc:
            raise RuntimeError("Nova Scotia map service: " + str(doc["error"])[:300])
        feats = doc.get("features", [])
        out.extend(feats)
        if progress:
            progress(len(out))
        more = doc.get("exceededTransferLimit") or (doc.get("properties") or {}).get("exceededTransferLimit")
        if not feats or not more:
            break
        offset += len(feats)
    return out[:max_features]


def _num(v):
    try:
        return round(float(v), 2) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def water_values(props):
    from .census import prop
    return {"feat_code": str(prop(props, "FEAT_CODE") or ""), "feat_desc": str(prop(props, "FEAT_DESC") or ""),
            "name": str(prop(props, "RIVNAME_1") or ""), "name_2": str(prop(props, "RIVNAME_2") or ""),
            "z_m": _num(prop(props, "ZVALUE")), "length_m": _num(prop(props, "SHAPE_Length")),
            "area_m2": _num(prop(props, "SHAPE_Area"))}


def fetch_water(http, bbox, wanted=None, max_features=50000, cancelled=None, progress=None):
    """{key: [GeoJSON-style feature with clean 'values']} for each wanted water layer."""
    wanted = [k for k, *_r in WATER_LAYERS if k in (wanted or WATER_DEFAULT)]
    out = {}
    for i, (key, lid, _g, _label) in enumerate([w for w in WATER_LAYERS if w[0] in wanted]):
        if cancelled and cancelled():
            break
        feats = _query_pages(http, f"{WATER_SERVICE}/{lid}", bbox, "geojson", 2000, max_features, cancelled)
        out[key] = [{"geometry": f.get("geometry"), "values": water_values(f.get("properties") or {})}
                    for f in feats if f.get("geometry")]
        if progress:
            progress((i + 1) / len(wanted))
    return out


def _date(ms):
    try:
        return datetime.datetime.utcfromtimestamp(ms / 1000).strftime("%Y-%m-%d")
    except (TypeError, ValueError, OverflowError, OSError):
        return ""


def lidar_row(a, layer):
    """One lidar index record (layer 2 = LAZ tile, 3 = 10K derived product) -> clean values."""
    from .census import prop
    if layer == 2:
        code = str(prop(a, "LIDAR_Tiles_Products.PRODTYPE") or "LAZ")
        tile = str(prop(a, "LIDAR_Tiles.TILENUMB") or "")
        proj = str(prop(a, "LIDAR_Tiles_Products.PROJNUMB", "LIDAR_Projects.PROJNUMB") or "")
        name = str(prop(a, "LIDAR_Tiles_Products.PRODNAME") or "")
        gb = prop(a, "LIDAR_Tiles_Products.LAZ_GB")
        size = round(float(gb) * 1024, 1) if gb not in (None, "") else None
        res = ""
    else:
        code = str(prop(a, "LIDAR_Derived_Products.PRODTYPE") or "")
        tile = str(prop(a, "MapSheets_10K.SHEETNUMB") or "")
        proj = str(prop(a, "LIDAR_Derived_Products.PROJNUMB", "LIDAR_Projects.PROJNUMB") or "")
        name = str(prop(a, "LIDAR_Derived_Products.PRODNAME") or "")
        size = None
        res = str(prop(a, "LIDAR_Derived_Products.PRODRESLTN") or "")
    if res and res.replace(".", "", 1).isdigit():
        res = f"{res} m"
    return {"product": PRODUCTS.get(code, code), "product_code": code, "tile": tile, "file_name": name,
            "project": proj, "project_name": "", "year": str(prop(a, "LIDAR_Projects.YEARDATE") or ""),
            "resolution": res, "size_mb": size, "vertical_datum": str(prop(a, "LIDAR_Projects.VERDATM") or ""),
            "reference": f"{tile}_{proj}" if tile and proj else "", "get_it": EXPLORER}


def fetch_lidar(http, bbox, products=None, max_features=20000, cancelled=None):
    """Lidar project areas plus one row per downloadable tile/product intersecting bbox."""
    from .census import esri_to_feature
    products = set(products or LIDAR_DEFAULT)
    projects = {}
    for f in _query_pages(http, f"{LIDAR_SERVICE}/0", bbox, "json", 1000, 2000, cancelled):
        a = f.get("attributes") or {}
        num = str(a.get("PROJNUMB") or "")
        projects[num] = {"name": str(a.get("PROJNAME") or ""), "year": str(a.get("YEARDATE") or ""),
                         "start": _date(a.get("ACQSTART")), "end": _date(a.get("ACQEND")),
                         "sensor": str(a.get("SENSORMAKE") or ""), "vdatum": str(a.get("VERDATM") or ""),
                         "density": str(a.get("PULSDENSRQ") or "")}
    rows = []
    layers = ([2] if "LAZ" in products else []) + ([3] if products - {"LAZ"} else [])
    for layer in layers:
        for f in _query_pages(http, f"{LIDAR_SERVICE}/{layer}", bbox, "json", 1000, max_features, cancelled):
            v = lidar_row(f.get("attributes") or {}, layer)
            if v["product_code"] not in products:
                continue
            p = projects.get(v["project"])
            if p:
                v["project_name"] = p["name"]
                v["year"] = v["year"] or p["year"]
                v["vertical_datum"] = v["vertical_datum"] or p["vdatum"]
            g = esri_to_feature(f)["geometry"]
            if g:
                rows.append({"geometry": g, "values": v})
    rows.sort(key=lambda r: (r["values"]["product_code"], r["values"]["year"], r["values"]["tile"]), reverse=False)
    return {"projects": projects, "rows": rows}


def lidar_summary(payload):
    rows = payload["rows"]
    by = {}
    for r in rows:
        by[r["values"]["product_code"]] = by.get(r["values"]["product_code"], 0) + 1
    years = sorted({r["values"]["year"] for r in rows if r["values"]["year"]})
    parts = ", ".join(f"{n} {PRODUCTS.get(k, k).split(' (')[0]}" for k, n in sorted(by.items()))
    span = f" · flown {years[0]}–{years[-1]}" if len(years) > 1 else (f" · flown {years[0]}" if years else "")
    return f"NS lidar tiles · {len(rows)} ({parts or 'none'}){span}"
