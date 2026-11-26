"""Statistics Canada 2021 Census: boundaries for an area + Census Profile values, joined.

Boundaries: StatCan's own ArcGIS map service of 2021 cartographic boundary files. The layer for each
geography level is found by name at run time ("DA - …", "CT - …"), and field names are matched loosely.
Values: the 2021 Census Profile SDMX API (agency STC_CP, one dataflow per geography level). Its key is
frequency.geography.gender.characteristic.statistic; geographies are joined with '+'. Characteristic codes
are read from the API's own code list and matched by name, so nothing here depends on guessed codes.

No QGIS imports: every function takes an `http` object with get_json(url) and get_text(url, accept).
"""
import csv
import io
import json
import re
import urllib.parse
import xml.etree.ElementTree as ET

BOUNDARY_SERVICE = "https://geo.statcan.gc.ca/geo_wa/rest/services/2021/Cartographic_boundary_files/MapServer"
SDMX = "https://api.statcan.gc.ca/census-recensement/profile/sdmx/rest"
ATTRIBUTION = "Statistics Canada, 2021 Census of Population and 2021 boundary files (Open Government Licence – Canada)"

# level key -> label, boundary layer name prefix, SDMX dataflow, DGUID prefix (vintage+type+schema), id field
LEVELS = {
    "DA": ("Dissemination areas (≈400–700 people)", "DA", "DF_DA", "2021S0512", "DAUID"),
    "ADA": ("Aggregate dissemination areas", "ADA", "DF_ADA", "2021S0516", "ADAUID"),
    "CT": ("Census tracts (cities, ≈2,500–8,000 people)", "CT", "DF_CT", "2021S0507", "CTUID"),
    "CSD": ("Census subdivisions (municipalities)", "CSD", "DF_CSD", "2021A0005", "CSDUID"),
    "CD": ("Census divisions (counties)", "CD", "DF_CD", "2021A0003", "CDUID"),
}

# Ticked by default: matched against the code list's names (case-insensitive, start of name).
DEFAULT_FIELDS = [
    ("pop_2021", "Population, 2021"),
    ("pop_chg_pct", "Population percentage change, 2016 to 2021"),
    ("dwell_total", "Total private dwellings"),
    ("dwell_occ", "Private dwellings occupied by usual residents"),
    ("density_km2", "Population density per square kilometre"),
    ("land_km2", "Land area in square kilometres"),
    ("age_avg", "Average age of the population"),
    ("hh_size_avg", "Average household size"),
    ("hh_inc_med", "Median total income of household in 2020"),
]

BATCH = 20  # geographies per API request; fetch_values splits further if the API objects


# ----------------------------------------------------------------------------- boundaries

def find_layer(http, prefix, service=BOUNDARY_SERVICE):
    """Layer id whose name starts with e.g. 'DA -' (not 'ADA -')."""
    doc = http.get_json(service + "?f=json")
    for lyr in doc.get("layers", []):
        name = (lyr.get("name") or "").strip()
        if re.match(rf"^{re.escape(prefix)}\b\s*[-–]", name):
            return lyr["id"], name
    raise RuntimeError(f"No '{prefix}' layer in the StatCan boundary service")


def fetch_boundaries(http, layer_id, bbox, service=BOUNDARY_SERVICE, page=1000, max_features=20000):
    """GeoJSON-like features (EPSG:4326) intersecting bbox [minx, miny, maxx, maxy]."""
    feats, offset = [], 0
    while len(feats) < max_features:
        q = {
            "geometry": ",".join(str(v) for v in bbox), "geometryType": "esriGeometryEnvelope",
            "inSR": "4326", "spatialRel": "esriSpatialRelIntersects", "outFields": "*",
            "returnGeometry": "true", "outSR": "4326", "f": "json",
            "resultOffset": str(offset), "resultRecordCount": str(page),
        }
        doc = http.get_json(f"{service}/{layer_id}/query?" + urllib.parse.urlencode(q))
        if "error" in doc:
            raise RuntimeError("Boundary service: " + json.dumps(doc["error"])[:300])
        got = [esri_to_feature(f) for f in doc.get("features", [])]
        feats.extend(got)
        if not got or not doc.get("exceededTransferLimit"):
            break
        offset += len(got)
    return feats


def esri_to_feature(f):
    """Esri JSON polygon -> GeoJSON-style dict (rings kept as one Polygon/MultiPolygon via ring order)."""
    rings = (f.get("geometry") or {}).get("rings") or []
    polys = []
    for ring in rings:
        if _signed_area(ring) <= 0 or not polys:  # Esri: clockwise = outer ring
            polys.append([ring])
        else:
            polys[-1].append(ring)  # counter-clockwise = hole in the previous outer ring
    geom = None
    if len(polys) == 1:
        geom = {"type": "Polygon", "coordinates": polys[0]}
    elif polys:
        geom = {"type": "MultiPolygon", "coordinates": polys}
    return {"type": "Feature", "geometry": geom, "properties": f.get("attributes") or {}}


def _signed_area(ring):
    return sum(x1 * y2 - x2 * y1 for (x1, y1, *_), (x2, y2, *_) in zip(ring, ring[1:])) / 2.0


def prop(props, *names):
    """Case-insensitive property lookup."""
    low = {k.lower(): v for k, v in props.items()}
    for n in names:
        if n.lower() in low and low[n.lower()] not in (None, ""):
            return low[n.lower()]
    return None


def dguid_for(props, level):
    """DGUID from the boundary feature (present in 2021 files), else built from the level's UID."""
    g = prop(props, "DGUID")
    if g:
        return str(g)
    uid = prop(props, LEVELS[level][4])
    return f"{LEVELS[level][3]}{uid}" if uid else None


# ----------------------------------------------------------------------------- characteristics

def load_characteristics(http, level="DA"):
    """[(code, name)] for every Census Profile characteristic, from the dataflow's own code list."""
    flow = LEVELS[level][2]
    xml = http.get_text(f"{SDMX}/dataflow/STC_CP/{flow}/latest?references=all", "application/xml")
    root = ET.fromstring(xml)
    best = []
    for cl in root.iter():
        if not cl.tag.endswith("}Codelist") and cl.tag != "Codelist":
            continue
        codes = []
        for code in cl:
            if not code.tag.endswith("Code"):
                continue
            name = next((n.text for n in code if n.tag.endswith("}Name") and
                         n.attrib.get("{http://www.w3.org/XML/1998/namespace}lang", "en") == "en"), None)
            name = name or next((n.text for n in code if n.tag.endswith("}Name")), None)
            codes.append((code.attrib.get("id"), (name or "").strip()))
        if any(n.lower().startswith("population, 2021") for _c, n in codes) and len(codes) > len(best):
            best = codes  # the characteristic list is the big one that contains "Population, 2021"
    if not best:
        raise RuntimeError("Couldn't find the characteristic list in the Census Profile API")
    return best


def default_selection(chars):
    """{code: short_field_name} for DEFAULT_FIELDS found in the code list (first match by name)."""
    out = {}
    for short, label in DEFAULT_FIELDS:
        for code, name in chars:
            if name.lower().startswith(label.lower()) and code not in out:
                out[code] = short
                break
    return out


def field_name(name, taken):
    base = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:40] or "value"
    f, i = base, 2
    while f in taken:
        f, i = f"{base}_{i}", i + 1
    taken.add(f)
    return f


# ----------------------------------------------------------------------------- values

def fetch_values(http, dguids, codes, level="DA", progress=None, cancelled=None, log=None):
    """{dguid: {code: float|None}} for total gender (1) and counts/values statistic (1).

    The live API answered HTTP 500 to a request combining many areas with many values, so there are four
    request styles, tried in order on the first batch; whichever works is then used for the rest:
      both      – all areas in the batch + all listed values in one request
      per_value – all areas in the batch, one value per request
      per_area  – one area per request, all listed values
      wildcard  – one area per request, every value (documented form), filtered here
    Areas that fail in every style are left empty and reported via log()."""
    flow = LEVELS[level][2]
    out = {g: {} for g in dguids}
    want = set(codes)
    modes = ["both", "per_value", "per_area", "wildcard"]
    good = {"mode": None}

    def get(geos, chars):
        key = f"A5.{'+'.join(geos)}.1.{'+'.join(chars)}.1"
        text = http.get_text(f"{SDMX}/data/STC_CP,{flow}/{key}?format=csv", "text/csv")
        for g, code, val in parse_csv(text, set(geos), want):
            if code in want:
                out.setdefault(g, {})[code] = val

    def run(mode, geos):
        """True if every request of this style succeeded for these areas."""
        try:
            if mode == "both":
                get(geos, codes)
            elif mode == "per_value":
                for c in codes:
                    get(geos, [c])
            elif mode == "per_area":
                for g in geos:
                    get([g], codes)
            else:
                for g in geos:
                    get([g], [])
            return True
        except Exception as e:
            run.last_err = e
            return False

    run.last_err = None
    batches = [dguids[i:i + BATCH] for i in range(0, len(dguids), BATCH)]
    for n, batch in enumerate(batches):
        if cancelled and cancelled():
            break
        order = ([good["mode"]] + [m for m in modes if m != good["mode"]]) if good["mode"] else modes
        for mode in order:
            if run(mode, batch):
                good["mode"] = good["mode"] or mode
                break
        else:  # no style worked for the whole batch: rescue area by area
            for g in batch:
                if not any(run(m, [g]) for m in ("per_area", "wildcard", "per_value")) and log:
                    log(f"{g}: no census values ({run.last_err})")
        if progress:
            progress(n + 1, len(batches))
    return out


def parse_csv(text, dguids, codes):
    """Yield (dguid, code, value) from an SDMX CSV, finding the geography/characteristic columns by
    their contents rather than trusting exact column names."""
    rows = list(csv.DictReader(io.StringIO(text.lstrip("﻿"))))
    if not rows:
        return
    cols = list(rows[0].keys())
    val_col = next((c for c in cols if c and c.upper() in ("OBS_VALUE", "VALUE")), cols[-1])

    def col_matching(pool, hint):
        """Column whose values cover the most distinct members of pool (ties: name hint, then hits),
        so a GENDER or STATISTIC column full of '1' doesn't win over CHARACTERISTIC."""
        best, score = None, (0, 0, 0)
        for c in cols:
            vals = [(r.get(c) or "").strip() for r in rows[:500]]
            matched = [v for v in vals if v in pool]
            sc = (len(set(matched)), int(hint in (c or "").upper()), len(matched))
            if sc > score:
                best, score = c, sc
        return best

    geo_col, char_col = col_matching(dguids, "AREA"), col_matching(codes, "CHAR")
    if not geo_col or not char_col:
        return
    for r in rows:
        v = (r.get(val_col) or "").strip()
        try:
            num = float(v) if v not in ("", "..", "x", "F", "NaN") else None
        except ValueError:
            num = None
        yield r[geo_col].strip(), r[char_col].strip(), num
