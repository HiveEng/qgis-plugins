"""The non-STAC sources: Census 2021, CHSP median assessment, NB parcels, NS assessment history.

Each has: applies(bbox) -> (bool, why_not), fetch(...) -> payload (worker thread, no Qt widgets),
and layer(payload, settings) -> QgsVectorLayer (main thread).
"""
import json
import os

from osgeo import ogr
from qgis.core import QgsFeature, QgsGeometry, QgsVectorLayer

from . import census, chsp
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
}


def applies(key, bbox):
    inside_canada = not (bbox[2] < CANADA[0] or bbox[0] > CANADA[2] or bbox[3] < CANADA[1] or bbox[1] > CANADA[3])
    if key in ("census", "chsp"):
        return inside_canada, "" if inside_canada else "outside Canada"
    prov = property_data.provinces_for(bbox)
    want = "NB" if key == "nb" else "NS"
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
    else:
        raise KeyError(key)
    lyr.updateExtents()
    if sh:
        shade(lyr, sh, ramp)
    return lyr


def default_name(key):
    return SPECIAL[key][1]


def cache_dir(store_path):
    return os.path.join(os.path.dirname(store_path), "cache")
