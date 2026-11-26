"""Property assessment and sales data for an area (New Brunswick and Nova Scotia).

New Brunswick – GeoNB "Property Assessment Map" (Service New Brunswick, Open Government Licence – NB):
  ArcGIS layer GeoNB_SNB_Pan/MapServer/0, one polygon per Property Account Number (PAN) with assessed
  value and year, last sale value and date, current and previous tax levy, location and description.
Nova Scotia – PVSC datazONE "Assessed Value and Taxable Assessed Value History" (Socrata bt58-qu28,
  Open Data & Information Government Licence – PVSC & Participating Municipalities): one row per
  assessment account per tax year for the last five years, with coordinates. No sales (PVSC releases
  bulk sales only on request).

No QGIS imports: functions take an `http` object with get_json(url).
"""
import re
import urllib.parse

NB_LAYER = "https://geonb.snb.ca/arcgis/rest/services/GeoNB_SNB_Pan/MapServer/0"
NS_DATASET = "https://www.thedatazone.ca/resource/bt58-qu28.json"
NB_ATTRIBUTION = "Service New Brunswick, GeoNB Property Assessment Map (Open Government Licence – New Brunswick)"
NS_ATTRIBUTION = ("Property Valuation Services Corporation, datazONE Assessed Value History "
                  "(Open Data & Information Government Licence – PVSC & Participating Municipalities)")

# Coarse provincial outlines (lon, lat), only to decide which sources to ask. They follow the Bay of Fundy
# and the Chignecto isthmus closely enough that Saint John is NB-only and Amherst is NS-only.
NS_OUTLINE = [(-66.5, 44.0), (-66.0, 43.3), (-65.0, 43.3), (-61.0, 44.6), (-59.6, 45.6), (-59.6, 47.1),
              (-60.7, 47.1), (-61.5, 46.0), (-62.5, 45.9), (-63.8, 45.9), (-64.3, 45.85), (-64.5, 45.75),
              (-64.9, 45.35), (-65.8, 44.7), (-66.5, 44.2)]
NB_OUTLINE = [(-69.1, 47.5), (-68.3, 48.1), (-64.4, 48.1), (-64.0, 47.0), (-63.8, 46.1), (-64.3, 45.85),
              (-64.5, 45.75), (-64.9, 45.35), (-66.2, 45.1), (-67.2, 45.0), (-67.8, 45.7), (-67.8, 47.1)]


def _inside(x, y, poly):
    """Ray-casting point-in-polygon."""
    hit = False
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            hit = not hit
    return hit


def overlaps(bbox, poly, n=6):
    """True if a grid of points across the bbox touches the outline (or the outline sits inside the bbox)."""
    xs = [bbox[0] + (bbox[2] - bbox[0]) * i / (n - 1) for i in range(n)]
    ys = [bbox[1] + (bbox[3] - bbox[1]) * j / (n - 1) for j in range(n)]
    if any(_inside(x, y, poly) for x in xs for y in ys):
        return True
    return any(bbox[0] <= x <= bbox[2] and bbox[1] <= y <= bbox[3] for x, y in poly)


def provinces_for(bbox):
    return [p for p, poly in (("NB", NB_OUTLINE), ("NS", NS_OUTLINE)) if overlaps(bbox, poly)]


def money(v):
    """'$123,400' / '123400.00' / 123400 -> 123400.0; blanks and junk -> None."""
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = re.sub(r"[^0-9.\-]", "", str(v))
    try:
        return float(s) if s not in ("", "-", ".") else None
    except ValueError:
        return None


def iso_date(v):
    """Common date spellings -> 'YYYY-MM-DD' (epoch milliseconds too); unknown -> original text."""
    if v in (None, ""):
        return None
    if isinstance(v, (int, float)) and v > 10 ** 10:  # ArcGIS epoch ms
        import datetime
        return datetime.datetime.utcfromtimestamp(v / 1000).strftime("%Y-%m-%d")
    s = str(v).strip()
    m = re.match(r"^(\d{4})[-/]?(\d{2})[-/]?(\d{2})", s)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    return s  # e.g. 05/14/2019: day/month order is ambiguous, so it's kept exactly as published


def pct(new, old):
    if new is None or old in (None, 0):
        return None
    return round((new - old) / old * 100.0, 2)


# ----------------------------------------------------------------------------- New Brunswick

def fetch_nb(http, bbox, page=2000, max_features=50000, progress=None, cancelled=None):
    """Parcels (PANs) intersecting bbox, as dicts with geometry (GeoJSON-style) and clean values."""
    from .census import esri_to_feature  # same Esri polygon handling
    out, offset = [], 0
    while len(out) < max_features:
        if cancelled and cancelled():
            break
        q = {"geometry": ",".join(str(v) for v in bbox), "geometryType": "esriGeometryEnvelope",
             "inSR": "4326", "spatialRel": "esriSpatialRelIntersects", "outFields": "*",
             "returnGeometry": "true", "outSR": "4326", "f": "json",
             "resultOffset": str(offset), "resultRecordCount": str(page)}
        doc = http.get_json(f"{NB_LAYER}/query?" + urllib.parse.urlencode(q))
        if "error" in doc:
            raise RuntimeError("GeoNB: " + str(doc["error"])[:300])
        feats = doc.get("features", [])
        for f in feats:
            g = esri_to_feature(f)
            out.append({"geometry": g["geometry"], "values": nb_values(f.get("attributes") or {})})
        if progress:
            progress(len(out))
        if not feats or not doc.get("exceededTransferLimit"):
            break
        offset += len(feats)
    return out


def nb_values(a):
    from .census import prop
    assessed = money(prop(a, "Assess_Val"))
    levy, prev = money(prop(a, "Tax_Levy")), money(prop(a, "Tax_Levy_Prev"))
    area = money(prop(a, "Shape_Area"))  # square metres (layer's native NAD83(CSRS) NB stereographic)
    sale = money(prop(a, "Sale_Val"))
    return {
        "pan": str(prop(a, "Pan") or ""),
        "location": str(prop(a, "Location") or ""),
        "description": str(prop(a, "Descript") or ""),
        "tax_area": str(prop(a, "TA_Desc") or prop(a, "TA_Code") or ""),
        "assess_year": str(prop(a, "Assess_Yr") or ""),
        "assessed_value": assessed,
        "value_per_m2": round(assessed / area, 2) if assessed and area else None,
        "last_sale_price": sale if sale else None,  # 0 = no recorded sale
        "last_sale_date": iso_date(prop(a, "Trans_Date")),
        "tax_levy": levy,
        "tax_levy_prev": prev,
        "tax_change_pct": pct(levy, prev),
        "area_m2": round(area, 1) if area else None,
    }


NB_FIELDS = [("pan", str, "Property Account Number (PAN)"), ("location", str, "Location"),
             ("description", str, "Description"), ("tax_area", str, "Taxing authority"),
             ("assess_year", str, "Assessment year"), ("assessed_value", float, "Assessed value ($)"),
             ("value_per_m2", float, "Assessed value per m² of parcel ($)"),
             ("last_sale_price", float, "Last sale price ($)"), ("last_sale_date", str, "Last sale date"),
             ("tax_levy", float, "Tax levy ($)"), ("tax_levy_prev", float, "Previous tax levy ($)"),
             ("tax_change_pct", float, "Tax levy change (%)"), ("area_m2", float, "Parcel area (m²)")]


# ----------------------------------------------------------------------------- Nova Scotia

def fetch_ns(http, bbox, page=50000, max_rows=500000, progress=None, cancelled=None):
    """Rows for accounts inside bbox, pivoted to one record per account with a value per tax year."""
    minx, miny, maxx, maxy = bbox
    filters = [f"within_box(location, {maxy}, {minx}, {miny}, {maxx})",
               # fallback if the location column can't be box-searched: plain coordinate ranges
               f"y_coord between '{miny}' and '{maxy}' and x_coord between '{minx}' and '{maxx}'"]
    last_err = None
    for where in filters:
        try:
            rows = _ns_rows(http, where, page, max_rows, progress, cancelled)
            return pivot_ns(rows, bbox)
        except Exception as e:
            last_err = e
    raise RuntimeError(f"datazONE query failed: {last_err}")


def _ns_rows(http, where, page, max_rows, progress, cancelled):
    rows, offset = [], 0
    while len(rows) < max_rows:
        if cancelled and cancelled():
            break
        q = {"$where": where, "$limit": str(page), "$offset": str(offset), "$order": "aan, tax_year"}
        got = http.get_json(NS_DATASET + "?" + urllib.parse.urlencode(q))
        if isinstance(got, dict):  # Socrata error object
            raise RuntimeError(got.get("message") or str(got)[:300])
        rows.extend(got)
        if progress:
            progress(len(rows))
        if len(got) < page:
            break
        offset += page
    return rows


def ns_coords(r):
    loc = r.get("location") or {}
    if isinstance(loc, dict):
        if "latitude" in loc and "longitude" in loc:
            return money(loc["longitude"]), money(loc["latitude"])
        if loc.get("coordinates"):
            return money(loc["coordinates"][0]), money(loc["coordinates"][1])
    x, y = money(r.get("x_coord")), money(r.get("y_coord"))
    if x is not None and y is not None and -180 <= x <= 180 and -90 <= y <= 90:
        return x, y
    return None, None


def pivot_ns(rows, bbox=None):
    accounts = {}
    for r in rows:
        aan = str(r.get("aan") or "")
        if not aan:
            continue
        a = accounts.setdefault(aan, {"aan": aan, "years": {}, "taxable": {}, "lon": None, "lat": None})
        yr = str(r.get("tax_year") or "")
        if yr:
            a["years"][yr] = money(r.get("assessed_value"))
            a["taxable"][yr] = money(r.get("taxable_assessed_value"))
        if a["lon"] is None:
            a["lon"], a["lat"] = ns_coords(r)
        parts = [r.get("address_num"), r.get("address_add"), r.get("address_street"), r.get("address_suffix"),
                 r.get("address_direction")]
        addr = " ".join(str(p) for p in parts if p).strip()
        if addr:
            a["address"] = addr
        a["city"] = r.get("address_city") or a.get("city") or ""
        a["municipal_unit"] = r.get("municipal_unit") or a.get("municipal_unit") or ""
    out = []
    for a in accounts.values():
        if a["lon"] is None:
            continue
        if bbox and not (bbox[0] <= a["lon"] <= bbox[2] and bbox[1] <= a["lat"] <= bbox[3]):
            continue
        yrs = sorted(y for y, v in a["years"].items() if v is not None)
        latest = yrs[-1] if yrs else None
        first = yrs[0] if yrs else None
        span = (int(latest) - int(first)) if latest and first and latest.isdigit() and first.isdigit() else 0
        change = pct(a["years"].get(latest), a["years"].get(first)) if span else None
        out.append({
            "aan": a["aan"], "address": a.get("address", ""), "city": a.get("city", ""),
            "municipal_unit": a.get("municipal_unit", ""), "lon": a["lon"], "lat": a["lat"],
            "latest_year": latest or "", "assessed_value": a["years"].get(latest) if latest else None,
            "taxable_value": a["taxable"].get(latest) if latest else None,
            "change_pct": change, "change_per_year_pct": round(change / span, 2) if change is not None and span else None,
            "first_year": first or "", "years": {y: a["years"][y] for y in yrs},
        })
    return out


def ns_year_columns(records):
    return sorted({y for r in records for y in r["years"]})


NS_FIELDS = [("aan", str, "Assessment Account Number"), ("address", str, "Civic address"), ("city", str, "City"),
             ("municipal_unit", str, "Municipal unit"), ("latest_year", str, "Latest tax year"),
             ("assessed_value", float, "Assessed value, latest year ($)"),
             ("taxable_value", float, "Taxable (capped) assessed value, latest year ($)"),
             ("first_year", str, "First tax year in the history"),
             ("change_pct", float, "Assessed value change, first to latest year (%)"),
             ("change_per_year_pct", float, "Average change per year (%)")]
