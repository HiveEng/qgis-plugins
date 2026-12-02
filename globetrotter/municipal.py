"""Municipal building permits and zoning from towns' public ArcGIS layers.

REGISTRY holds layers checked by hand (publisher confirmed as the municipality or its regional service
commission). Each record says which of the town's fields fill the common columns; every other field is kept in
"details". Optionally, ArcGIS Online is searched for other towns' layers covering the area; those are guessed
field-by-name and marked "unverified" (anyone can publish a copy of a zoning map).
"""
import datetime
import re
import urllib.parse

from .arcgis import epoch_date, geometry, get, number, query, text

AGOL_SEARCH = "https://www.arcgis.com/sharing/rest/search"

PERMIT_FIELDS = [("municipality", str, "Municipality"), ("permit_no", str, "Permit number"),
                 ("category", str, "Category"), ("permit_type", str, "Type of work"),
                 ("description", str, "Description"), ("status", str, "Status"),
                 ("applied", str, "Applied"), ("issued", str, "Issued"), ("closed", str, "Completed / expires"),
                 ("address", str, "Address"), ("pid", str, "PID"), ("value", float, "Value of work ($)"),
                 ("units", str, "Dwelling units"), ("link", str, "Documents"), ("source", str, "Source"),
                 ("details", str, "Other fields")]
ZONING_FIELDS = [("municipality", str, "Municipality"), ("zone", str, "Zone"), ("zone_desc", str, "Zone description"),
                 ("link", str, "By-law / link"), ("source", str, "Source"), ("details", str, "Other fields")]

SYSTEM = re.compile(r"^(objectid|fid|orig_fid|shape|shape_.*|shape__.*|globalid|created_.*|creationdate|creator|"
                    r"edit.*|last_edit.*|last_edi_.*|esri_oid|rownumber|perimeter|area|.*_fr|.*fr)$", re.I)


def _yymmdd(v):
    """Saint John's AS/400 dates: 260303 -> 2026-03-03."""
    try:
        s = f"{int(v):06d}"
    except (TypeError, ValueError):
        return ""
    if s == "000000":
        return ""
    yy = int(s[:2])
    return f"{2000 + yy if yy < 70 else 1900 + yy}-{s[2:4]}-{s[4:6]}"


def _named(fn, names):
    fn.names = set(names)
    return fn


def _f(*names):
    return _named(lambda a: text(get(a, *names)), names)


def _d(*names):
    return _named(lambda a: epoch_date(get(a, *names)), names)


def _n(*names):
    return _named(lambda a: number(get(a, *names)), names)


def _fn(names, fn):
    return _named(fn, names)


SJ = "GISSDE_GISDATA_BLPTB_"
SJ_STATUS = {"AP": "AP – approved", "PC": "PC – closed", "PI": "PI – issued", "PE": "PE"}

# key: (municipality, province, kind, layer url, lon/lat box, {column: getter}, publisher)
REGISTRY = {
    "quispamsis_permits": ("Quispamsis", "NB", "permits",
        "https://services.arcgis.com/TkD6WFqZrtPnILbz/arcgis/rest/services/ActivePermits/FeatureServer/0",
        (-66.05, 45.39, -65.82, 45.50),
        {"permit_no": _f("PermitNumber"), "category": _f("PermitCategory"), "permit_type": _f("PermitType"),
         "description": _f("ProjectType"), "status": _fn(["ActivePermit"], lambda a: "Active" if text(get(a, "ActivePermit")) == "Yes" else ""),
         "address": _f("Street_Address"), "pid": _f("PID_1"), "link": _f("Permits")}, "Town of Quispamsis"),
    "quispamsis_zoning": ("Quispamsis", "NB", "zoning",
        "https://services.arcgis.com/TkD6WFqZrtPnILbz/arcgis/rest/services/ZoningMapPublic/FeatureServer/0",
        (-66.00, 45.39, -65.87, 45.50),
        {"zone": _f("Zone"), "zone_desc": _f("Zone_Description")}, "Town of Quispamsis"),
    "halifax_permits": ("Halifax (HRM)", "NS", "permits",
        "https://services2.arcgis.com/11XBiaBYA9Ep0yNJ/arcgis/rest/services/PPLC_Permits_Geolocated/FeatureServer/0",
        (-64.23, 44.43, -62.15, 45.28),
        {"permit_no": _f("PERMIT_NUMBER"), "category": _f("PERMIT_NAME"), "permit_type": _f("WORK_TYPE"),
         "description": _f("WORK_DESCRIPTION", "PRIMARY_WORK_SCOPE"), "status": _f("PERMIT_STATUS"),
         "applied": _d("DATE_OF_SUBMISSION"), "issued": _d("DATE_OF_PERMIT_ISSUANCE"),
         "closed": _d("COMPLETED_DATE", "EXPIRATION_DATE"),
         "address": _fn(["CIVIC_NUMBER", "STREET_NAME", "COMMUNITY"],
                        lambda a: " ".join(x for x in (text(get(a, "CIVIC_NUMBER")), text(get(a, "STREET_NAME")),
                                                       text(get(a, "COMMUNITY"))) if x)),
         "pid": _f("PID"), "value": _n("ESTIMATED_PROJECT_VALUE"), "units": _f("TOTAL_END_RESIDENTIAL_UNITS")},
        "Halifax Regional Municipality"),
    "halifax_zoning": ("Halifax (HRM)", "NS", "zoning",
        "https://services2.arcgis.com/11XBiaBYA9Ep0yNJ/arcgis/rest/services/ZoningBoundaries/FeatureServer/0",
        (-64.24, 44.43, -62.10, 45.28),
        {"zone": _f("ZONE"), "zone_desc": _f("DESCRIPTION")}, "Halifax Regional Municipality"),
    "saintjohn_permits": ("Saint John", "NB", "permits",
        "https://services.arcgis.com/DLk7hgTJeJILuEBg/arcgis/rest/services/Building_Permits/FeatureServer/0",
        (-66.26, 45.13, -65.84, 45.38),
        {"permit_no": _fn([SJ + "BPPYER", SJ + "BPPCNB", SJ + "BPPCB"],
                          lambda a: (f"{text(get(a, SJ + 'BPPYER'))}-{text(get(a, SJ + 'BPPCNB'))}"
                                     if get(a, SJ + "BPPCNB") is not None else "")),
         "permit_type": _f(SJ + "BPATYP"), "description": _f(SJ + "BPAPDS"),
         "status": _fn([SJ + "BPASTS"], lambda a: SJ_STATUS.get(text(get(a, SJ + "BPASTS")), text(get(a, SJ + "BPASTS")))),
         "applied": _fn([SJ + "BPADAT"], lambda a: _yymmdd(get(a, SJ + "BPADAT"))),
         "issued": _fn([SJ + "BPPISD"], lambda a: _yymmdd(get(a, SJ + "BPPISD"))),
         "address": _f("GISSDE_GISDATA_Emergency_Civic_Addresses_ENCIVSTNAM"),
         "value": _n(SJ + "BPEVAL", SJ + "BPPVAL")}, "City of Saint John"),
    "saintjohn_zoning": ("Saint John", "NB", "zoning",
        "https://services.arcgis.com/DLk7hgTJeJILuEBg/arcgis/rest/services/Zoning/FeatureServer/0",
        (-66.24, 45.14, -65.84, 45.38),
        {"zone": _f("ZoningCode"), "zone_desc": _f("Description"), "link": _f("Link")}, "City of Saint John"),
    "wolfville_permits": ("Wolfville", "NS", "permits",
        "https://services8.arcgis.com/ZHGfoyHzQsiKrCuY/arcgis/rest/services/Residential_Construction_Permits/FeatureServer/0",
        (-64.38, 45.08, -64.34, 45.10),
        {"permit_no": _f("permitid"), "permit_type": _f("permit_type", "permit_other"),
         "description": _f("project_desc"), "status": _f("status"), "applied": _d("application"),
         "issued": _d("approval"), "closed": _d("date_complete", "occ_issued"), "pid": _f("pid"),
         "value": _n("estimated_value"), "units": _f("addunits")}, "Town of Wolfville"),
    "wolfville_zoning": ("Wolfville", "NS", "zoning",
        "https://services8.arcgis.com/ZHGfoyHzQsiKrCuY/arcgis/rest/services/Zoning/FeatureServer/1",
        (-64.38, 45.08, -64.33, 45.10),
        {"zone": _f("ZONE_TAG"), "zone_desc": _f("ZONES")}, "Town of Wolfville"),
    "miramichi_permits_2026": ("Miramichi region", "NB", "permits",
        "https://services7.arcgis.com/Ekhg8HoLHR992KEG/arcgis/rest/services/Permit_Applications_2026/FeatureServer/0",
        (-65.80, 46.87, -65.14, 47.16), None, "Greater Miramichi Regional Service Commission"),
    "miramichi_permits_2025": ("Miramichi region", "NB", "permits",
        "https://services7.arcgis.com/Ekhg8HoLHR992KEG/arcgis/rest/services/Permit_Applications_2025/FeatureServer/0",
        (-65.80, 46.87, -65.14, 47.16), None, "Greater Miramichi Regional Service Commission"),
    "miramichi_zoning": ("Miramichi", "NB", "zoning",
        "https://services7.arcgis.com/Ekhg8HoLHR992KEG/arcgis/rest/services/MiramichiZoningBylawNo110/FeatureServer/0",
        (-65.80, 46.87, -65.14, 47.16),
        {"zone": _f("Zoning"), "zone_desc": _f("Name")}, "Greater Miramichi Regional Service Commission"),
    "cbrm_permits": ("Cape Breton (CBRM)", "NS", "permits",
        "https://gis2.cbrm.ns.ca/server/rest/services/Planning/Planning_Features/MapServer/7",
        (-60.80, 45.74, -59.81, 46.34),
        {"permit_no": _f("PermitNumber"), "permit_type": _f("ProjectType"), "status": _f("Status"),
         "issued": _d("DateOfPermit"), "closed": _d("StatusDate"),
         "category": _fn(["Residential"], lambda a: "Residential" if text(get(a, "Residential")) in ("1", "True", "true") else ""),
         "address": _f("CivicAddress")}, "Cape Breton Regional Municipality"),
    "cbrm_zoning": ("Cape Breton (CBRM)", "NS", "zoning",
        "https://gis2.cbrm.ns.ca/server/rest/services/Planning/Planning_Features/MapServer/5",
        (-60.80, 45.74, -59.81, 46.34),
        {"zone": _f("LUZONE"), "zone_desc": _f("LUZONE_NAME")}, "Cape Breton Regional Municipality"),
    "moncton_zoning": ("Moncton", "NB", "zoning",
        "https://services1.arcgis.com/E26PuSoie2Y7bbyI/arcgis/rest/services/Zoning/FeatureServer/0",
        (-64.92, 46.05, -64.68, 46.17),
        {"zone": _f("ZONING"), "zone_desc": _f("ZONING_DESC"), "link": _f("DOCLINK")}, "City of Moncton"),
    "rothesay_zoning": ("Rothesay", "NB", "zoning",
        "https://services1.arcgis.com/9M0W2FyHuittNScn/arcgis/rest/services/Rothesay_Zoning/FeatureServer/0",
        (-66.03, 45.34, -65.90, 45.42),
        {"zone": _f("Code"), "zone_desc": _f("Zone")}, "Town of Rothesay"),
    "fredericton_zoning": ("Fredericton", "NB", "zoning",
        "https://services2.arcgis.com/iLWAxhpxafhOza2U/arcgis/rest/services/Zoning/FeatureServer/0",
        (-66.78, 45.87, -66.55, 46.03),
        {"zone": _f("Key_"), "zone_desc": _f("Zones"), "link": _f("Link")}, "City of Fredericton"),
    "riverview_zoning": ("Riverview", "NB", "zoning",
        "https://services2.arcgis.com/EFg39h3DBNzpxORa/arcgis/rest/services/RI_Zoning/FeatureServer/0",
        (-64.89, 46.02, -64.73, 46.09),
        {"zone": _f("Zone_Code_EN"), "zone_desc": _f("Zone_Name_EN"), "link": _f("URL")},
        "Southeast Regional Service Commission"),
    "edmundston_zoning": ("Edmundston", "NB", "zoning",
        "https://services8.arcgis.com/jJ9BCntksycSGAMU/arcgis/rest/services/Edmundston_zoning_33R2024_(View)/FeatureServer/0",
        (-68.51, 47.30, -68.12, 47.51),
        {"zone": _f("Zone_Code"), "zone_desc": _f("Affectation")}, "Edmundston (by-law 33R2024)"),
    "kentville_zoning": ("Kentville", "NS", "zoning",
        "https://services1.arcgis.com/PrQSnoiweMSB1jo7/arcgis/rest/services/Zoning1/FeatureServer/128",
        (-64.57, 45.06, -64.47, 45.09),
        {"zone": _f("ZoneCode"), "zone_desc": _f("Zone")}, "Town of Kentville"),
    "kings_zoning": ("Kings County", "NS", "zoning",
        "https://services8.arcgis.com/EKgs6jOgtqEQoqHR/arcgis/rest/services/KingsZoning/FeatureServer/0",
        (-65.03, 44.66, -64.17, 45.34),
        {"zone": _f("Zone", "ZoneID"), "zone_desc": _f("Location")}, "Municipality of the County of Kings"),
    "easthants_zoning": ("East Hants", "NS", "zoning",
        "https://services.arcgis.com/mrvsguor7fEXSaqM/arcgis/rest/services/Zoning_2016/FeatureServer/0",
        (-64.01, 44.78, -63.38, 45.34),
        {"zone": _f("Zone"), "zone_desc": _f("ZName")}, "Municipality of East Hants"),
    "summerside_zoning": ("Summerside", "PE", "zoning",
        "https://services.arcgis.com/saEl5YeiAcYEyKvA/arcgis/rest/services/Zoning_View/FeatureServer/0",
        (-63.85, 46.39, -63.72, 46.45),
        {"zone": _f("KEYWORD"), "zone_desc": _f("Zone_City")}, "City of Summerside"),
}

# Field-name guesses for layers without a hand-made mapping (Miramichi's yearly layers, discovered layers).
GUESS = {
    "permit_no": [r"permit_?(number|no|num|nb|id)$", r"^permitid$", r"^application_?(no|number)$", r"^permit$"],
    "category": [r"^category$", r"^permit_?category$", r"^permit_?name$"],
    "permit_type": [r"^permit_?type$", r"^work_?type$", r"^project_?type$", r"^type$"],
    "description": [r"descr", r"^work_?desc", r"^project_?desc", r"scope"],
    "status": [r"status$"],
    "applied": [r"(appl|submi|received)"],
    "issued": [r"issue", r"^approval$", r"^date_?of_?permit$"],
    "closed": [r"(complete|closed|final|expir)"],
    "address": [r"(civic_?address|street_?address|municipal_?address|^address|^location$|full_?addr)"],
    "pid": [r"^pid", r"property_?id", r"^parcel"],
    "value": [r"(value|cost|valuation)"],
    "units": [r"(dwelling_?units|units_?permitted|^units$|res.*units)"],
    "link": [r"(link|url|document)"],
    "zone": [r"^zon(e|ing)_?(code|tag|id)?$", r"^zone$", r"^zoning$", r"^luzone$", r"^zone_?code", r"^code$",
             r"^keyword$", r"^key_$"],
    "zone_desc": [r"(zone|zoning)_?(desc|name)", r"^description$", r"^desc$", r"^zones$", r"^name$"],
}
DATES = {"applied", "issued", "closed"}


def guess_mapping(fields, kind):
    """{column: field name} from a layer's [(name, alias, type)] by name patterns."""
    want = [c for c, _t, _a in (PERMIT_FIELDS if kind == "permits" else ZONING_FIELDS)
            if c not in ("municipality", "source", "details")]
    used, out = set(), {}
    for col in want:
        for pat in GUESS.get(col, []):
            hit = next((n for n, al, t in fields if n not in used and not SYSTEM.match(n) and
                        (re.search(pat, n, re.I) or re.search(pat, re.sub(r"\W+", "_", al or ""), re.I)) and
                        (col not in DATES or "Date" in t or "date" in n.lower() or "date" in (al or "").lower())),
                       None)
            if hit:
                out[col] = hit
                used.add(hit)
                break
    return out


def _getter(col, field):
    if col in DATES:
        return lambda a: epoch_date(a.get(field))
    if col == "value":
        return lambda a: number(a.get(field))
    return lambda a: text(a.get(field))


def _details(a, used):
    parts = []
    for k, v in a.items():
        if k in used or SYSTEM.match(k) or v in (None, "", " "):
            continue
        if isinstance(v, (int, float)) and v > 10 ** 11 and re.search("date|_dt$|time", k, re.I):
            v = epoch_date(v)
        parts.append(f"{k.replace('GISSDE_GISDATA_BLPTB_', '').replace('GISSDE_GISDATA_', '')}: {str(v).strip()[:120]}")
    return "; ".join(parts)[:2000]


def make_rows(feats, kind, municipality, source, mapping):
    """mapping: {column: getter(attrs)} or {column: field name}."""
    getters = {c: (g if callable(g) else _getter(c, g)) for c, g in mapping.items()}
    used = set()
    for g in mapping.values():
        used |= {g} if isinstance(g, str) else set(getattr(g, "names", ()))
    cols = PERMIT_FIELDS if kind == "permits" else ZONING_FIELDS
    rows = []
    for f in feats:
        g = geometry(f.get("geometry"))
        if not g:
            continue
        a = f.get("attributes") or {}
        v = {c: None for c, _t, _a in cols}
        for c, fn in getters.items():
            try:
                v[c] = fn(a)
            except Exception:
                v[c] = None
        v.update(municipality=municipality, source=source)
        v["details"] = _details(a, used)
        rows.append({"geometry": g, "values": v})
    return rows


OPEN_WORDS = re.compile(r"(active|open|issued|approved|progress|review|pending|received|^ap|^pi)", re.I)
DONE_WORDS = re.compile(r"(complet|closed|final|withdrawn|cancel|expired|refused|denied|void|^pc)", re.I)


def keep_permit(v, since):
    """Open permits always; others when applied/issued/completed on or after `since` (YYYY-MM-DD)."""
    if not since:
        return True
    st = v.get("status") or ""
    if st and OPEN_WORDS.search(st) and not DONE_WORDS.search(st):
        return True
    dates = [d for d in (v.get("closed"), v.get("issued"), v.get("applied")) if d]
    return not dates or max(dates) >= since


PERIODS = {"open_12m": ("Open + last 12 months", 365), "open_3y": ("Open + last 3 years", 3 * 365),
           "all": ("All on record", None)}


def overlaps(a, b):
    return not (a[2] < b[0] or a[0] > b[2] or a[3] < b[1] or a[1] > b[3])


def registry_for(bbox, kinds):
    return [(k, r) for k, r in REGISTRY.items() if r[2] in kinds and overlaps(bbox, r[4])]


def discover(http, bbox, kind, known_urls, limit=4):
    """Other public ArcGIS Online layers for permits/zoning in the area (unverified)."""
    words = "(permit OR permits)" if kind == "permits" else "(zoning OR zonage)"
    q = {"f": "json", "num": "50", "bbox": ",".join(str(v) for v in bbox),
         "q": f'{words} (type:"Feature Service" OR type:"Map Service")', "sortField": "modified", "sortOrder": "desc"}
    doc = http.get_json(AGOL_SEARCH + "?" + urllib.parse.urlencode(q))
    title_ok = re.compile(r"permit" if kind == "permits" else r"zon", re.I)
    title_bad = re.compile(r"(parking|snow|waste|garbage|school|fire|polling|ward|time|flood|burn|water|sewer|"
                           r"service|inspection|enforcement|collection|transit|street|test|copy|old|historic|"
                           r"improvement|amélioration|amendment|rezoning|proposal|setback)", re.I)
    out, seen = [], set()
    for it in doc.get("results", []):
        ext = it.get("extent") or []
        if len(ext) != 2 or not it.get("url"):
            continue
        box = (ext[0][0], ext[0][1], ext[1][0], ext[1][1])
        if not overlaps(bbox, box) or (box[2] - box[0]) > 3 or (box[3] - box[1]) > 2:
            continue  # not local, or provincial/national-scale
        if not title_ok.search(it.get("title", "")) or title_bad.search(it.get("title", "")):
            continue
        base = it["url"].rstrip("/")
        if base in seen or any(u.startswith(base) for u in known_urls):
            continue
        seen.add(base)
        out.append({"title": it.get("title", ""), "owner": it.get("owner", ""), "url": base})
        if len(out) >= limit:
            break
    return out


def resolve_layer(http, url, kind):
    """Layer URL + [(name, alias, type)] for a service or layer URL."""
    if not re.search(r"/\d+$", url):
        svc = http.get_json(url + "?f=json")
        lyrs = [l for l in svc.get("layers", []) if not l.get("subLayerIds")]
        geoms = ("esriGeometryPolygon",) if kind == "zoning" else ("esriGeometryPoint", "esriGeometryPolygon")
        lyr = next((l for l in lyrs if l.get("geometryType") in geoms), lyrs[0] if lyrs else None)
        if lyr is None:
            raise RuntimeError("no layers")
        url = f"{url}/{lyr['id']}"
    info = http.get_json(url + "?f=json")
    if "error" in info:
        raise RuntimeError(str(info["error"])[:200])
    fields = [(f["name"], f.get("alias") or "", f.get("type", "").replace("esriFieldType", ""))
              for f in info.get("fields", [])]
    return url, fields, info.get("geometryType", "")


def fetch(http, bbox, kinds=("permits", "zoning"), period="open_12m", discover_more=True, max_features=20000,
          cancelled=None, progress=None, log=None):
    """[{municipality, kind, verified, source, rows}] for every layer covering the area."""
    since = None
    days = PERIODS.get(period, PERIODS["open_12m"])[1]
    if days:
        since = (datetime.date.today() - datetime.timedelta(days=days)).isoformat()
    jobs = [(k, r[0], r[2], r[3], r[5], r[6], True) for k, r in registry_for(bbox, kinds)]
    if discover_more:
        known = [r[3].rsplit("/", 1)[0] for r in REGISTRY.values()]
        for kind in kinds:
            if any(j[2] == kind for j in jobs):
                continue  # an official layer already covers the area
            try:
                for d in discover(http, bbox, kind, known):
                    jobs.append((None, d["title"], kind, d["url"], None, f"{d['owner']} on ArcGIS Online", False))
            except Exception as e:
                if log:
                    log(f"ArcGIS Online search ({kind}): {e}")
    out = []
    for i, (key, town, kind, url, mapping, source, verified) in enumerate(jobs):
        if cancelled and cancelled():
            break
        try:
            lyr_url = url
            if mapping is None:
                lyr_url, fields, _g = resolve_layer(http, url, kind)
                mapping = guess_mapping(fields, kind)
            feats = query(http, lyr_url, bbox, max_features=max_features, cancelled=cancelled)
            label = town if verified else f"{town} (unverified)"
            rows = make_rows(feats, kind, label, source, mapping)
            if kind == "permits":
                rows = [r for r in rows if keep_permit(r["values"], since)]
                rows = _dedupe(rows)
            out.append({"municipality": label, "kind": kind, "verified": verified, "source": source,
                        "url": lyr_url, "rows": rows})
        except Exception as e:
            if log:
                log(f"{town} {kind}: {e}")
        if progress:
            progress((i + 1) / max(len(jobs), 1))
    # Same town, same kind (e.g. Miramichi 2025 + 2026 permits) -> one layer.
    merged = {}
    for p in out:
        k = (p["municipality"], p["kind"])
        if k in merged:
            merged[k]["rows"].extend(p["rows"])
        else:
            merged[k] = p
    return list(merged.values())


def _dedupe(rows):
    seen, out = set(), []
    for r in rows:
        v = r["values"]
        k = (v.get("permit_no"), v.get("description"), v.get("address"), str(r["geometry"])[:80])
        if v.get("permit_no") and k in seen:
            continue
        seen.add(k)
        out.append(r)
    return out


def summary(parts):
    if not parts:
        return "Municipal permits & zoning · no published layers for this area"
    bits = []
    for p in parts:
        n = len(p["rows"])
        what = "permit" if p["kind"] == "permits" else "zoning area"
        bits.append(f"{p['municipality']} {n:,} {what}{'s' * (n != 1)}")
    return "Municipal permits & zoning · " + ", ".join(bits)


def payload_layers(parts):
    """QGIS-free layer specs (see arcgis.py) for special.layers()."""
    out = []
    for p in sorted(parts, key=lambda p: (p["kind"], not p["verified"], p["municipality"])):
        if not p["rows"]:
            continue
        permits = p["kind"] == "permits"
        gtypes = {r["geometry"]["type"] for r in p["rows"]}
        for gt in sorted(gtypes):
            rows = [r for r in p["rows"] if r["geometry"]["type"] == gt]
            geom = "MultiPolygon" if "Polygon" in gt else ("MultiLineString" if "Line" in gt else "MultiPoint")
            name = f"{'Permits' if permits else 'Zoning'} – {p['municipality']}"
            if len(gtypes) > 1:
                name += f" ({'areas' if 'Polygon' in gt else 'points'})"
            style = {"kind": "categorized", "field": "status" if permits else "zone"}
            out.append({"name": name, "geom": geom, "fields": PERMIT_FIELDS if permits else ZONING_FIELDS,
                        "rows": rows, "style": style,
                        "attribution": f"{p['source']} ({'verified publisher' if p['verified'] else 'unverified'})"})
    return out
