"""The non-STAC sources: Census 2021, CHSP median assessment, NB parcels, NS assessment history,
NS topographic water features and the NS lidar tile index.

Each has: applies(bbox) -> (bool, why_not), fetch(...) -> payload (worker thread, no Qt widgets),
and layer(payload, settings) -> QgsVectorLayer (main thread).
"""
import json
import os

from osgeo import ogr
from qgis.core import QgsFeature, QgsGeometry, QgsVectorLayer

from . import census, chsp, federal, municipal, nrcan, nsgi, nsprov
from . import property as property_data
from .categories import SPECIAL
from .widgets import field, shade

CANADA = (-141.1, 41.6, -52.5, 83.2)

SHADE_OPTIONS = {
    "census": [],  # filled from the ticked census values
    "chsp": [("Median assessed value, latest year", "median_latest"), ("Change %, first to latest year", "change_pct")],
    "nb": [("Assessed value", "assessed_value"), ("Value per m² of parcel", "value_per_m2"),
           ("Last sale price", "last_sale_price"), ("Tax levy change %", "tax_change_pct")],
    "ns": [("Assessed value", "assessed_value"), ("Change %, first to latest year", "change_pct"),
           ("Average change per year %", "change_per_year_pct")],
    "nswater": [],
    "nslidar": [],
    "nrcanflood": [],
    "nrcanpc": [],
    "municipal": [],
    "geology": [],
    "chn": [],
    "hydrometric": [],
    "climate_stn": [],
    "envcon": [],
    "nsparcels": [],
    "nsflood": [],
    "nshydro": [],
    "nsground": [],
    "nstopo": [],
}
GENERIC = ("municipal", "geology", "chn", "hydrometric", "climate_stn", "envcon")


def applies(key, bbox):
    inside_canada = not (bbox[2] < CANADA[0] or bbox[0] > CANADA[2] or bbox[3] < CANADA[1] or bbox[1] > CANADA[3])
    if key in ("census", "chsp", "nrcanflood", "nrcanpc") + GENERIC:
        return inside_canada, "" if inside_canada else "outside Canada"
    prov = property_data.provinces_for(bbox)
    want = "NB" if key == "nb" else "NS"  # ns, nswater, nslidar, nsprov.KEYS
    return want in prov, "" if want in prov else f"not in {'New Brunswick' if want == 'NB' else 'Nova Scotia'}"


# ----------------------------------------------------------------------------- fetch (worker thread)

def fetch(key, http, bbox, settings, cache_dir, cancelled=None, progress=None, log=None):
    if key == "census":
        level = settings.get("level", "DA")
        codes = settings["codes"]  # [(code, name)]
        layer_id, _n = census.find_layer(http, census.LEVELS[level][1])
        feats = census.fetch_boundaries(http, layer_id, bbox)
        dguids = sorted({g for g in (census.dguid_for(f["properties"], level) for f in feats) if g})
        values = census.fetch_values(http, dguids, [c for c, _ in codes], level, cancelled=cancelled,
                                     progress=(lambda i, n: progress(i / max(n, 1))) if progress else None, log=log)
        unit = census.LEVELS[level][0].split(" (")[0].lower()
        return {"key": key, "count": len(feats), "level": level, "codes": codes, "feats": feats, "values": values,
                "summary": f"Census 2021 · {len(feats)} {unit} · {len(codes)} values"}
    if key == "chsp":
        layer_id, _n = census.find_layer(http, "CSD")
        feats = census.fetch_boundaries(http, layer_id, bbox)
        table = chsp.parse(chsp.table_csv(http, cache_dir))
        rows = []
        for f in feats:
            uid = str(census.prop(f["properties"], "CSDUID") or "")
            years = table.get(uid, {})
            rows.append({"feat": f, "uid": uid, "name": census.prop(f["properties"], "CSDNAME") or "", "years": years})
        with_data = sum(1 for r in rows if r["years"])
        return {"key": key, "count": len(rows), "rows": rows,
                "summary": f"Median assessed value · {len(rows)} municipalities ({with_data} with data)"}
    if key == "nb":
        parcels = property_data.fetch_nb(http, bbox, cancelled=cancelled)
        return {"key": key, "count": len(parcels), "parcels": parcels,
                "summary": f"NB assessment parcels · {len(parcels):,} property accounts"}
    if key == "ns":
        recs = property_data.fetch_ns(http, bbox, cancelled=cancelled)
        yrs = property_data.ns_year_columns(recs)
        span = f" · {yrs[0]}–{yrs[-1]}" if yrs else ""
        return {"key": key, "count": len(recs), "records": recs,
                "summary": f"NS assessment history · {len(recs):,} accounts{span}"}
    if key == "nswater":
        parts = nsgi.fetch_water(http, bbox, settings.get("layers"), cancelled=cancelled, progress=progress)
        n = sum(len(v) for v in parts.values())
        kinds = sum(1 for v in parts.values() if v)
        return {"key": key, "count": n, "parts": parts,
                "summary": f"NS topographic water (1:10,000) · {n:,} features in {kinds} layer{'s' * (kinds != 1)}"}
    if key == "municipal":
        parts = municipal.fetch(http, bbox, settings.get("parts", ["permits", "zoning"]),
                                settings.get("period", "open_12m"), settings.get("discover", True),
                                cancelled=cancelled, progress=progress, log=log)
        specs = municipal.payload_layers(parts)
        return {"key": key, "count": sum(len(l["rows"]) for l in specs), "layers": specs,
                "summary": municipal.summary(parts)}
    if key in nsprov.KEYS:
        res = nsprov.fetch(key, http, bbox, settings.get("parts"), cancelled=cancelled, progress=progress, log=log)
        return {"key": key, "count": sum(len(l["rows"]) for l in res["layers"]) + len(res["rasters"]),
                "layers": res["layers"], "rasters": res["rasters"], "summary": nsprov.summary(key, res)}
    if key in GENERIC:
        specs = federal.fetch(key, http, bbox, settings.get("parts"), cancelled=cancelled, progress=progress, log=log)
        return {"key": key, "count": sum(len(l["rows"]) for l in specs), "layers": specs,
                "summary": federal.summary(key, specs)}
    if key == "nrcanflood":
        parts = nrcan.fetch_flood(http, bbox, settings.get("parts"), cancelled=cancelled, progress=progress)
        return {"key": key, "count": sum(len(v) for v in parts.values()), "parts": parts,
                "summary": nrcan.flood_summary(parts)}
    if key == "nrcanpc":
        tiles = nrcan.fetch_pointclouds(http, bbox, cancelled=cancelled)
        return {"key": key, "count": len(tiles), "tiles": tiles, "summary": nrcan.pointcloud_summary(tiles)}
    if key == "nslidar":
        res = nsgi.fetch_lidar(http, bbox, settings.get("products"), cancelled=cancelled)
        res.update(key=key, count=len(res["rows"]), summary=nsgi.lidar_summary(res))
        return res
    raise KeyError(key)


# ----------------------------------------------------------------------------- layers (main thread)

def _geom(gj):
    return QgsGeometry.fromWkt(ogr.CreateGeometryFromJson(json.dumps(gj)).ExportToWkt())


def _make(geom_type, name, fields, attribution):
    lyr = QgsVectorLayer(f"{geom_type}?crs=EPSG:4326", name, "memory")
    pr = lyr.dataProvider()
    pr.addAttributes([field(f, t) for f, t, _a in fields])
    lyr.updateFields()
    for i, (_f, _t, alias) in enumerate(fields):
        lyr.setFieldAlias(i, alias)
    if hasattr(lyr, "setAttribution"):
        lyr.setAttribution(attribution)
    return lyr, pr


def census_fields(codes):
    defaults = census.default_selection(codes)
    taken = {"dguid", "uid", "name"}
    out = []
    for code, name in codes:
        f = defaults.get(code) or census.field_name(name, taken)
        taken.add(f)
        out.append((code, f, name))
    return out


def census_shade_options(codes):
    return [(name, f) for _c, f, name in census_fields(codes)]


def build_layer(spec):
    """Memory layer from a QGIS-free layer spec (arcgis.py)."""
    lyr, pr = _make(spec["geom"], spec["name"], spec["fields"], spec.get("attribution", ""))
    feats = []
    multi = spec["geom"].startswith("Multi")
    for r in spec["rows"]:
        g = _geom(r["geometry"])
        if g is None or g.isNull():
            continue
        if multi:
            g.convertToMultiType()
        q = QgsFeature(lyr.fields())
        q.setGeometry(g)
        q.setAttributes([r["values"].get(n) for n, _t, _a in spec["fields"]])
        feats.append(q)
    pr.addFeatures(feats)
    lyr.updateExtents()
    _spec_style(lyr, spec.get("style") or {})
    return lyr


PALETTE = ["31,120,180", "51,160,44", "227,26,28", "255,127,0", "106,61,154", "177,89,40", "166,206,227",
           "178,223,138", "251,154,153", "253,191,111", "202,178,214", "255,255,153", "120,120,120"]


def _rgba(c, alpha):
    p = [x.strip() for x in str(c).split(",")]
    return ",".join(p[:3] + [p[3] if len(p) > 3 else str(alpha)])


def _symbol(geom_type, color, style):
    from qgis.core import QgsFillSymbol, QgsLineSymbol, QgsMarkerSymbol
    if "Polygon" in geom_type:
        if style.get("kind") == "outline":
            return QgsFillSymbol.createSimple({"color": "0,0,0,0", "outline_color": _rgba(color, 255),
                                               "outline_width": "0.4"})
        return QgsFillSymbol.createSimple({"color": _rgba(color, 120),
                                           "outline_color": _rgba(style.get("outline", color), 255),
                                           "outline_width": "0.2"})
    if "Line" in geom_type:
        return QgsLineSymbol.createSimple({"color": _rgba(color, 255), "width": style.get("width", "0.4")})
    return QgsMarkerSymbol.createSimple({"name": style.get("shape", "circle"), "color": _rgba(color, 255),
                                         "size": "2.6", "outline_color": "255,255,255,255"})


def _spec_style(lyr, style):
    from qgis.core import QgsCategorizedSymbolRenderer, QgsRendererCategory, QgsWkbTypes
    name = QgsWkbTypes.displayString(lyr.dataProvider().wkbType())
    if style.get("kind") == "categorized":
        idx = lyr.fields().indexOf(style["field"])
        values = sorted({str(f[idx]) if f[idx] not in (None, "") else "" for f in lyr.getFeatures()}) if idx >= 0 else []
        if 0 < len(values) <= 40:
            cats = [QgsRendererCategory(v, _symbol(name, PALETTE[i % len(PALETTE)], style), v or "(blank)")
                    for i, v in enumerate(values)]
            lyr.setRenderer(QgsCategorizedSymbolRenderer(style["field"], cats))
            return
        color = PALETTE[0]
    else:
        color = style.get("color", PALETTE[0])
    lyr.renderer().setSymbol(_symbol(name, color, style))


def layers(payload, settings):
    """All map layers for a payload (most sources give one; NS water gives one per feature type)."""
    key = payload["key"]
    if "layers" in payload:
        return [build_layer(s) for s in payload["layers"] if s["rows"]]
    if key == "nswater":
        out = []
        for k, _lid, gtype, label in nsgi.WATER_LAYERS:
            feats = payload["parts"].get(k)
            if not feats:
                continue  # not asked for, or nothing of that type in the area
            lyr, pr = _make(gtype, f"NS water – {label}", nsgi.WATER_FIELDS, nsgi.WATER_ATTRIBUTION)
            qf = []
            for f in feats:
                q = QgsFeature(lyr.fields())
                g = _geom(f["geometry"])
                if gtype.startswith("Multi"):
                    g.convertToMultiType()
                q.setGeometry(g)
                q.setAttributes([f["values"].get(n) for n, _t, _a in nsgi.WATER_FIELDS])
                qf.append(q)
            pr.addFeatures(qf)
            lyr.updateExtents()
            _water_style(lyr, k)
            out.append(lyr)
        return out
    if key == "nrcanflood":
        out = []
        for k, (label, gtype, fields) in nrcan.FLOOD_PARTS.items():
            feats = payload["parts"].get(k)
            if not feats:
                continue
            lyr, pr = _make(gtype, f"NRCan flood – {label}", fields, nrcan.FLOOD_ATTRIBUTION)
            qf = []
            for f in feats:
                q = QgsFeature(lyr.fields())
                g = _geom(f["geometry"])
                g.convertToMultiType()
                q.setGeometry(g)
                q.setAttributes([f["values"].get(n) for n, _t, _a in fields])
                qf.append(q)
            pr.addFeatures(qf)
            lyr.updateExtents()
            _flood_style(lyr, k)
            out.append(lyr)
        return out
    return [layer(payload, settings)]


def files(payload, settings):
    """[(url, relative path)] of whole files a source downloads alongside its layer (point clouds)."""
    if payload.get("rasters"):
        return [(job, os.path.join("NS_raster_maps", export_safe(job["name"]) + ".tif")) for job in payload["rasters"]]
    if payload["key"] == "nrcanpc" and settings.get("download_files", True):
        return [(t["values"]["url"], os.path.join("Point_clouds", export_safe(t["values"]["project"]),
                                                  t["values"]["file_name"])) for t in payload["tiles"]]
    return []


def export_safe(s):
    from .export import safe_name
    return safe_name(s) or "lidar"


def _flood_style(lyr, key):
    from qgis.core import QgsFillSymbol, QgsMarkerSymbol
    if key == "extents":
        sym = QgsFillSymbol.createSimple({"color": "0,90,200,110", "outline_color": "0,60,160,255", "outline_width": "0.2"})
    elif key == "maps":
        sym = QgsFillSymbol.createSimple({"color": "255,255,255,0", "outline_color": "200,0,120,255",
                                          "outline_width": "0.6", "outline_style": "dash"})
    else:
        sym = QgsMarkerSymbol.createSimple({"name": "triangle", "color": "230,60,30,255", "size": "3"})
    lyr.renderer().setSymbol(sym)


def _water_style(lyr, key):
    from qgis.core import QgsFillSymbol, QgsLineSymbol, QgsMarkerSymbol
    if key == "wet_lines":
        sym = QgsLineSymbol.createSimple({"color": "31,120,180,255", "width": "0.4"})
    elif key == "dry_lines":
        sym = QgsLineSymbol.createSimple({"color": "90,90,90,255", "width": "0.6"})
    elif key == "wet_polys":
        sym = QgsFillSymbol.createSimple({"color": "166,206,227,160", "outline_color": "31,120,180,255",
                                          "outline_width": "0.2"})
    elif key == "rapids":
        sym = QgsFillSymbol.createSimple({"color": "255,255,255,0", "outline_color": "31,120,180,255",
                                          "style": "dense5"})
    elif key == "dry_polys":
        sym = QgsFillSymbol.createSimple({"color": "150,150,150,180", "outline_color": "70,70,70,255",
                                          "outline_width": "0.2"})
    else:
        sym = QgsMarkerSymbol.createSimple({"name": "circle", "color": "31,120,180,255", "size": "1.6"})
    lyr.renderer().setSymbol(sym)


def layer(payload, settings):
    key = payload["key"]
    sh = settings.get("shade")
    if key == "census":
        level = payload["level"]
        cf = census_fields(payload["codes"])
        fields = [("dguid", str, "DGUID"), ("uid", str, "Geographic code"), ("name", str, "Name")] + \
                 [(f, float, n) for _c, f, n in cf]
        label = census.LEVELS[level][0].split(" (")[0]
        lyr, pr = _make("MultiPolygon", f"Census 2021 – {label}", fields, census.ATTRIBUTION)
        feats = []
        for ft in payload["feats"]:
            if not ft.get("geometry"):
                continue
            props = ft["properties"]
            g = census.dguid_for(props, level)
            v = payload["values"].get(g, {})
            q = QgsFeature(lyr.fields())
            q.setGeometry(_geom(ft["geometry"]))
            name = census.prop(props, "DANAME", "CTNAME", "CSDNAME", "CDNAME", "ADANAME", "NAME") or ""
            q.setAttributes([g, str(census.prop(props, census.LEVELS[level][4]) or ""), str(name)] +
                            [v.get(c) for c, _f, _n in cf])
            feats.append(q)
        pr.addFeatures(feats)
        names = [f for _c, f, _n in cf]
        sh = sh if sh in names else ("density_km2" if "density_km2" in names else (names[0] if names else None))
        ramp = "Reds"
    elif key == "chsp":
        years = sorted({y for r in payload["rows"] for y in r["years"]})
        fields = [("csduid", str, "Census subdivision code"), ("name", str, "Municipality"),
                  ("latest_year", str, "Latest year with data"),
                  ("median_latest", float, "Median assessed value, residential, latest year ($)"),
                  ("change_pct", float, "Change %, first to latest year")] + \
                 [(f"median_{y}", float, f"Median assessed value {y} ($)") for y in years]
        lyr, pr = _make("MultiPolygon", "Median assessed value by municipality (CHSP)", fields, chsp.ATTRIBUTION)
        feats = []
        for r in payload["rows"]:
            if not r["feat"].get("geometry"):
                continue
            s = chsp.summarise(r["years"])
            q = QgsFeature(lyr.fields())
            q.setGeometry(_geom(r["feat"]["geometry"]))
            q.setAttributes([r["uid"], str(r["name"]), s["latest_year"], s["median_latest"], s["change_pct"]] +
                            [r["years"].get(y) for y in years])
            feats.append(q)
        pr.addFeatures(feats)
        sh = sh or "median_latest"
        ramp = "RdYlGn" if "change" in sh else "Purples"
    elif key == "nb":
        lyr, pr = _make("MultiPolygon", "Property – NB assessment parcels", property_data.NB_FIELDS,
                        property_data.NB_ATTRIBUTION)
        feats = []
        for p in payload["parcels"]:
            if not p.get("geometry"):
                continue
            q = QgsFeature(lyr.fields())
            q.setGeometry(_geom(p["geometry"]))
            q.setAttributes([p["values"].get(k) for k, _t, _a in property_data.NB_FIELDS])
            feats.append(q)
        pr.addFeatures(feats)
        sh = sh or "assessed_value"
        ramp = "RdYlGn" if "change" in sh else "Blues"
    elif key == "ns":
        recs = payload["records"]
        years = property_data.ns_year_columns(recs)
        fields = property_data.NS_FIELDS + [(f"value_{y}", float, f"Assessed value {y} ($)") for y in years]
        lyr, pr = _make("Point", "Property – NS assessment history", fields, property_data.NS_ATTRIBUTION)
        feats = []
        for r in recs:
            q = QgsFeature(lyr.fields())
            q.setGeometry(QgsGeometry.fromWkt(f"POINT({r['lon']} {r['lat']})"))
            q.setAttributes([r.get(k) for k, _t, _a in property_data.NS_FIELDS] + [r["years"].get(y) for y in years])
            feats.append(q)
        pr.addFeatures(feats)
        sh = sh or "assessed_value"
        ramp = "RdYlGn" if "change" in sh else "Blues"
    elif key == "nslidar":
        lyr, pr = _make("MultiPolygon", "NS lidar tiles – DataLocator index", nsgi.LIDAR_FIELDS, nsgi.LIDAR_ATTRIBUTION)
        feats = []
        for r in payload["rows"]:
            q = QgsFeature(lyr.fields())
            g = _geom(r["geometry"])
            g.convertToMultiType()
            q.setGeometry(g)
            q.setAttributes([r["values"].get(n) for n, _t, _a in nsgi.LIDAR_FIELDS])
            feats.append(q)
        pr.addFeatures(feats)
        lyr.updateExtents()
        _lidar_style(lyr)
        return lyr
    elif key == "nrcanpc":
        lyr, pr = _make("MultiPolygon", "Lidar point cloud tiles (CanElevation)", nrcan.PC_FIELDS, nrcan.PC_ATTRIBUTION)
        feats = []
        for t in payload["tiles"]:
            q = QgsFeature(lyr.fields())
            g = _geom(t["geometry"])
            g.convertToMultiType()
            q.setGeometry(g)
            q.setAttributes([t["values"].get(n) for n, _t, _a in nrcan.PC_FIELDS])
            feats.append(q)
        pr.addFeatures(feats)
        lyr.updateExtents()
        from qgis.core import QgsFillSymbol
        lyr.renderer().setSymbol(QgsFillSymbol.createSimple(
            {"color": "228,26,28,20", "outline_color": "228,26,28,220", "outline_width": "0.3"}))
        return lyr
    elif "layers" in payload:
        built = layers(payload, settings)
        if built:
            return built[0]
        spec = dict(payload["layers"][0]) if payload["layers"] else {
            "name": default_name(key), "geom": "Point", "fields": [("note", str, "Note")], "rows": []}
        return build_layer(spec)
    elif key in ("nswater", "nrcanflood"):
        return layers(payload, settings)[0]
    else:
        raise KeyError(key)
    lyr.updateExtents()
    if sh:
        shade(lyr, sh, ramp)
    return lyr


def _lidar_style(lyr):
    from qgis.core import QgsCategorizedSymbolRenderer, QgsFillSymbol, QgsRendererCategory
    colours = {"LAZ": "228,26,28", "DEM": "55,126,184", "DSM": "77,175,74", "HILL": "152,78,163",
               "CHM": "255,127,0", "INT": "166,86,40", "RAW_DEM": "102,166,206", "SLP": "247,129,191", "ASP": "153,153,153"}
    idx = lyr.fields().indexOf("product_code")
    cats = []
    for code in sorted({f[idx] for f in lyr.getFeatures()}):
        c = colours.get(code, "120,120,120")
        sym = QgsFillSymbol.createSimple({"color": c + ",25", "outline_color": c + ",220", "outline_width": "0.3"})
        cats.append(QgsRendererCategory(code, sym, nsgi.PRODUCTS.get(code, code)))
    if cats:
        lyr.setRenderer(QgsCategorizedSymbolRenderer("product_code", cats))


def default_name(key):
    return SPECIAL[key][1]


def cache_dir(store_path):
    return os.path.join(os.path.dirname(store_path), "cache")
