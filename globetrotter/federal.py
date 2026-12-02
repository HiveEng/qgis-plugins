"""Federal sources found through GEO.ca (Open Government Licence – Canada).

geology      GSC surficial geology (national compilation + index of detailed maps) and bedrock geology
chn          Canadian Hydrospatial Network: flowlines, waterbodies, catchments (with drainage area)
hydrometric  Water Survey of Canada stations (ECCC) + each station's annual peak flows and water levels
climate_stn  ECCC climate stations: period of record, hourly/daily/monthly data, climate normals
envcon       Protected & conserved areas (CPCAD), SARA critical habitat, NPRI reporting facilities
"""
import urllib.parse

from .arcgis import epoch_date, geometry, get, layer_by_name, number, ogc_items, query, rows_from, text

NR = "https://maps-cartes.services.geo.ca/server_serveur/rest/services/NRCan"
EC = "https://maps-cartes.ec.gc.ca/arcgis/rest/services"
GEOMET = "https://api.weather.gc.ca/collections"
OGL = "Open Government Licence – Canada"


def _s(*n):
    return lambda a: text(get(a, *n))


def _num(*n):
    return lambda a: number(get(a, *n))


# part: (label, layer url, geometry, fields [(name, type, alias, getter)], style, max features)
PARTS = {
    "geology": {
        "surficial": ("Surficial geology (national compilation)", f"{NR}/gsc_surficial_geology_en/MapServer/3",
                      "MultiPolygon", [("unit", str, "Unit", _s("geology")), ("description", str, "Description", _s("description_en")),
                                       ("label", str, "Label", _s("label"))],
                      {"kind": "categorized", "field": "unit"}, 5000),
        "detailed_maps": ("Detailed surficial geology maps available", f"{NR}/gsc_surficial_geology_en/MapServer/0",
                          "MultiPolygon", [("map", str, "Map", _s("label_en", "name")), ("map_no", str, "Map number", _s("map_num_carte")),
                                           ("released", str, "Released", lambda a: epoch_date(get(a, "release_date_diffusion"))),
                                           ("nts", str, "NTS sheet", _s("nts_snrc")), ("link", str, "Download / GEOSCAN", _s("url", "geoscan"))],
                          {"kind": "outline", "color": "150,60,0"}, 2000),
        "bedrock": ("Bedrock geology (national, 1:5,000,000)", f"{NR}/gsc_bedrock_geology_en/MapServer/1",
                    "MultiPolygon", [("unit", str, "Unit", _s("UNIT")), ("symbol", str, "Symbol", _s("SYMBOL")),
                                     ("rock_type", str, "Rock type", _s("RXTP")), ("sub_type", str, "Sub-type", _s("SUBRXTP")),
                                     ("era", str, "Era", _s("ERA")), ("period", str, "Period", _s("PERIOD")),
                                     ("epoch", str, "Epoch", _s("EPOCH")), ("domain", str, "Domain", _s("DOMAIN"))],
                    {"kind": "categorized", "field": "rock_type"}, 5000),
    },
    "chn": {
        "flowlines": ("Flowlines (large scale)", f"{NR}/chn_en/MapServer/5", "MultiLineString",
                      [("feature", str, "Feature", _s("feature_type_en")), ("permanency", str, "Permanency", _s("permanency")),
                       ("name", str, "Name", _s("name_en")), ("flowpath_id", str, "Flowpath", _s("flowpath_id")),
                       ("catchment_id", str, "Catchment", _s("catchment_id")), ("feature_id", str, "Feature id", _s("feature_id"))],
                      {"kind": "line", "color": "31,120,180", "width": "0.35"}, 50000),
        "waterbodies": ("Waterbodies", f"{NR}/chn_en/MapServer/12", "MultiPolygon",
                        [("feature", str, "Feature", _s("feature_type_en")), ("name", str, "Name", _s("name_en")),
                         ("permanency", str, "Permanency", _s("permanency")), ("area_km2", float, "Area (km²)", _num("area_sq_km")),
                         ("feature_id", str, "Feature id", _s("feature_id"))],
                        {"kind": "fill", "color": "166,206,227,170", "outline": "31,120,180"}, 20000),
        "catchments": ("Catchments", f"{NR}/chn_en/MapServer/11", "MultiPolygon",
                       [("catchment_id", str, "Catchment", _s("feature_id")), ("area_km2", float, "Area (km²)", _num("area_sq_km")),
                        ("work_unit", str, "Work unit", _s("work_unit_code")),
                        ("aggregate", str, "Catchment aggregate", _s("catchment_aggregate_code"))],
                       {"kind": "outline", "color": "90,90,90"}, 20000),
    },
    "envcon": {
        "protected": ("Protected & conserved areas (CPCAD)", f"{EC}/CWS_SCF/CPCAD/MapServer/0", "MultiPolygon",
                      [("name", str, "Name", _s("NAME_E")), ("type", str, "Type", _s("TYPE_E")),
                       ("designation", str, "Protected area / OECM", _s("PA_OECM_DF")), ("iucn", str, "IUCN category", _s("IUCN_CAT")),
                       ("status", str, "Status", _s("STATUS")), ("established", str, "Established", _s("ESTYEAR")),
                       ("owner_type", str, "Owner type", _s("OWNER_TYPE")), ("mechanism", str, "Mechanism", _s("MECH_E")),
                       ("area_ha", float, "Area (ha)", _num("O_AREA_HA"))],
                      {"kind": "fill", "color": "77,175,74,90", "outline": "40,120,40"}, 10000),
        "habitat_areas": ("Critical habitat – areas (SARA)", f"{EC}/CWS_SCF/CriticalHabitat/MapServer/3", "MultiPolygon",
                          [("species", str, "Species", _s("CommName_E")), ("scientific", str, "Scientific name", _s("SciName")),
                           ("population", str, "Population", _s("Population_E")), ("sara_status", str, "SARA status", _s("SARA_Status")),
                           ("site", str, "Site", _s("SiteName_E")), ("agency", str, "Agency", _s("SARA_Agency")),
                           ("document", str, "Recovery document", _s("RDoc_Name_E")), ("doc_status", str, "Document status", _s("RD_Status"))],
                          {"kind": "fill", "color": "228,26,28,70", "outline": "228,26,28"}, 10000),
        "habitat_points": ("Critical habitat – points (SARA)", f"{EC}/CWS_SCF/CriticalHabitat/MapServer/1", "MultiPoint",
                           [("species", str, "Species", _s("CommName_E")), ("scientific", str, "Scientific name", _s("SciName")),
                            ("sara_status", str, "SARA status", _s("SARA_Status")), ("site", str, "Site", _s("SiteName_E")),
                            ("document", str, "Recovery document", _s("RDoc_Name_E"))],
                           {"kind": "marker", "color": "228,26,28", "shape": "diamond"}, 5000),
        "npri": ("NPRI reporting facilities (latest year)", (f"{EC}/STB_DGST/NPRI/MapServer", "Location of"), "MultiPoint",
                 [("facility", str, "Facility", _s("FacilityName")), ("company", str, "Company", _s("CompanyName")),
                  ("sector", str, "Sector", _s("SectorDescriptionEn")), ("naics", str, "NAICS", _s("NAICS__Code_SCIAN")),
                  ("address", str, "Address", _s("Address1")), ("city", str, "City", _s("City")),
                  ("year", str, "Report year", _s("ReportYear")), ("npri_id", str, "NPRI id", _s("NpriID"))],
                 {"kind": "marker", "color": "120,60,160", "shape": "square"}, 5000),
    },
}

LABELS = {"geology": "Geology (GSC)", "chn": "Canadian Hydrospatial Network", "envcon": "Environmental constraints",
          "hydrometric": "Hydrometric stations & peak flows", "climate_stn": "Climate stations"}
ATTRIBUTION = {"geology": f"Natural Resources Canada, Geological Survey of Canada ({OGL})",
               "chn": f"Natural Resources Canada, Canadian Hydrospatial Network ({OGL})",
               "envcon": f"Environment and Climate Change Canada ({OGL})",
               "hydrometric": f"Environment and Climate Change Canada, Water Survey of Canada / HYDAT ({OGL})",
               "climate_stn": f"Environment and Climate Change Canada, climate stations ({OGL})"}

HYDRO_PARTS = {"stations": "Hydrometric stations", "peaks": "Annual peak flows & levels"}
CLIMATE_PARTS = {"stations": "Climate stations"}


def part_options(key):
    if key in PARTS:
        return [(k, v[0]) for k, v in PARTS[key].items()]
    if key == "hydrometric":
        return list(HYDRO_PARTS.items())
    return list(CLIMATE_PARTS.items())


DEFAULTS = {"geology": ["surficial", "detailed_maps", "bedrock"], "chn": ["flowlines", "waterbodies", "catchments"],
            "envcon": ["protected", "habitat_areas", "habitat_points", "npri"], "hydrometric": ["stations", "peaks"],
            "climate_stn": ["stations"]}


def _arcgis_parts(http, key, bbox, wanted, cancelled=None, progress=None, log=None):
    out = []
    specs = [(k, v) for k, v in PARTS[key].items() if k in wanted]
    for i, (part, (label, url, geom, fields, style, cap)) in enumerate(specs):
        if cancelled and cancelled():
            break
        try:
            if isinstance(url, tuple):
                url = f"{url[0]}/{layer_by_name(http, url[0], url[1])}"
            feats = query(http, url, bbox, max_features=cap, cancelled=cancelled)
            rows = rows_from(feats, lambda a: {n: g(a) for n, _t, _al, g in fields})
            out.append({"part": part, "name": f"{LABELS[key]} – {label}", "geom": geom,
                        "fields": [(n, t, al) for n, t, al, _g in fields], "rows": rows, "style": style,
                        "attribution": ATTRIBUTION[key], "capped": len(feats) >= cap})
        except Exception as e:
            if log:
                log(f"{label}: {e}")
        if progress:
            progress((i + 1) / len(specs))
    return out


STATION_FIELDS = [("station", str, "Station number"), ("name", str, "Station name"), ("status", str, "Status"),
                  ("real_time", str, "Real-time"), ("drainage_km2", float, "Drainage area gross (km²)"),
                  ("drainage_eff_km2", float, "Drainage area effective (km²)"), ("datum", str, "Vertical datum"),
                  ("years_peaks", float, "Years of annual peaks"), ("max_flow_m3s", float, "Max annual peak flow (m³/s)"),
                  ("max_flow_date", str, "Date of max flow"), ("mean_peak_m3s", float, "Mean annual peak flow (m³/s)"),
                  ("max_level_m", float, "Max annual peak level (m)"), ("link", str, "Station page")]
PEAK_FIELDS = [("station", str, "Station number"), ("name", str, "Station name"), ("date", str, "Date"),
               ("year", float, "Year"), ("type", str, "Flow or level"), ("peak", str, "Maximum / minimum"),
               ("value", float, "Value"), ("units", str, "Units"), ("symbol", str, "Data symbol")]


def fetch_hydrometric(http, bbox, wanted, max_stations=60, cancelled=None, progress=None, log=None):
    feats = ogc_items(http, f"{GEOMET}/hydrometric-stations", bbox, max_features=500, cancelled=cancelled)
    feats.sort(key=lambda f: (f["properties"].get("STATUS_EN") != "Active", -(number(f["properties"].get("DRAINAGE_AREA_GROSS")) or 0)))
    stations, peaks = [], []
    for i, f in enumerate(feats):
        p = f.get("properties") or {}
        g = f.get("geometry")
        if not g:
            continue
        sid = text(p.get("STATION_NUMBER"))
        v = {"station": sid, "name": text(p.get("STATION_NAME")).title(), "status": text(p.get("STATUS_EN")),
             "real_time": "Yes" if p.get("REAL_TIME") in (1, "1", True) else "No",
             "drainage_km2": number(p.get("DRAINAGE_AREA_GROSS")), "drainage_eff_km2": number(p.get("DRAINAGE_AREA_EFFECT")),
             "datum": text(p.get("VERTICAL_DATUM")),
             "link": f"https://wateroffice.ec.gc.ca/report/historical_e.html?stn={urllib.parse.quote(sid)}"}
        if "peaks" in wanted and i < max_stations and not (cancelled and cancelled()):
            try:
                pk = ogc_items(http, f"{GEOMET}/hydrometric-annual-peaks", params={"STATION_NUMBER": sid},
                               max_features=1000, cancelled=cancelled)
            except Exception as e:
                pk = []
                if log:
                    log(f"peaks {sid}: {e}")
            flows = []
            for q in pk:
                a = q.get("properties") or {}
                val = number(a.get("PEAK"))
                date = text(a.get("DATE"))[:10]
                typ = text(a.get("DATA_TYPE_EN"))
                code = text(a.get("PEAK_CODE_EN"))
                peaks.append({"geometry": g, "values": {"station": sid, "name": v["name"], "date": date,
                                                        "year": number(date[:4]), "type": typ, "peak": code, "value": val,
                                                        "units": "m³/s" if typ.lower().startswith("discharge") else "m",
                                                        "symbol": text(a.get("SYMBOL_EN"))}})
                if code == "Maximum" and val is not None:
                    flows.append((typ, val, date))
            q_ = [(val, d) for t, val, d in flows if t.lower().startswith("discharge")]
            h_ = [val for t, val, d in flows if t.lower().startswith("water level")]
            if q_:
                mx = max(q_)
                v.update(years_peaks=float(len(q_)), max_flow_m3s=round(mx[0], 3), max_flow_date=mx[1],
                         mean_peak_m3s=round(sum(x for x, _ in q_) / len(q_), 3))
            if h_:
                v["max_level_m"] = round(max(h_), 3)
        stations.append({"geometry": g, "values": v})
        if progress:
            progress((i + 1) / max(len(feats), 1))
    out = []
    if "stations" in wanted:
        out.append({"part": "stations", "name": f"{LABELS['hydrometric']} – stations", "geom": "Point",
                    "fields": STATION_FIELDS, "rows": stations, "style": {"kind": "categorized", "field": "status"},
                    "attribution": ATTRIBUTION["hydrometric"]})
    if "peaks" in wanted and peaks:
        peaks.sort(key=lambda r: (r["values"]["station"], r["values"]["date"]))
        out.append({"part": "peaks", "name": f"{LABELS['hydrometric']} – annual peaks", "geom": "Point",
                    "fields": PEAK_FIELDS, "rows": peaks, "style": {"kind": "marker", "color": "31,120,180", "shape": "circle"},
                    "attribution": ATTRIBUTION["hydrometric"]})
    return out


CLIMATE_FIELDS = [("climate_id", str, "Climate ID"), ("name", str, "Station name"), ("elevation_m", float, "Elevation (m)"),
                  ("operator", str, "Operator"), ("first_date", str, "First record"), ("last_date", str, "Last record"),
                  ("hourly", str, "Hourly data"), ("daily", str, "Daily data"), ("monthly", str, "Monthly data"),
                  ("normals", str, "Has climate normals"), ("wmo_id", str, "WMO id"), ("tc_id", str, "TC id"),
                  ("link", str, "Data page")]


def _span(a, b):
    a, b = text(a)[:10], text(b)[:10]
    return f"{a} – {b}" if a else ""


def fetch_climate(http, bbox, cancelled=None):
    feats = ogc_items(http, f"{GEOMET}/climate-stations", bbox, max_features=2000, cancelled=cancelled)
    rows = []
    for f in feats:
        p = f.get("properties") or {}
        g = f.get("geometry")
        if not g:
            continue
        stn = text(p.get("STN_ID"))
        rows.append({"geometry": g, "values": {
            "climate_id": text(p.get("CLIMATE_IDENTIFIER")), "name": text(p.get("STATION_NAME")).title(),
            "elevation_m": number(p.get("ELEVATION")), "operator": text(p.get("ENG_STN_OPERATOR_NAME")),
            "first_date": text(p.get("FIRST_DATE"))[:10], "last_date": text(p.get("LAST_DATE"))[:10],
            "hourly": _span(p.get("HLY_FIRST_DATE"), p.get("HLY_LAST_DATE")),
            "daily": _span(p.get("DLY_FIRST_DATE"), p.get("DLY_LAST_DATE")),
            "monthly": _span(p.get("MLY_FIRST_DATE"), p.get("MLY_LAST_DATE")),
            "normals": "Yes" if text(p.get("HAS_NORMALS_DATA")).upper() in ("Y", "YES", "TRUE", "1") else "No",
            "wmo_id": text(p.get("WMO_IDENTIFIER")), "tc_id": text(p.get("TC_IDENTIFIER")),
            "link": (f"https://climate.weather.gc.ca/climate_data/daily_data_e.html?StationID={stn}" if stn else "")}})
    rows.sort(key=lambda r: r["values"]["last_date"], reverse=True)
    return [{"part": "stations", "name": f"{LABELS['climate_stn']}", "geom": "Point", "fields": CLIMATE_FIELDS,
             "rows": rows, "style": {"kind": "categorized", "field": "normals"}, "attribution": ATTRIBUTION["climate_stn"]}]


def fetch(key, http, bbox, wanted=None, cancelled=None, progress=None, log=None):
    wanted = set(DEFAULTS[key] if wanted is None else wanted)
    if key in PARTS:
        layers = _arcgis_parts(http, key, bbox, wanted, cancelled, progress, log)
    elif key == "hydrometric":
        layers = fetch_hydrometric(http, bbox, wanted, cancelled=cancelled, progress=progress, log=log)
    else:
        layers = fetch_climate(http, bbox, cancelled)
    return layers


def summary(key, layers):
    if key == "hydrometric":
        st = next((l for l in layers if l["part"] == "stations"), None)
        pk = next((l for l in layers if l["part"] == "peaks"), None)
        n = len(st["rows"]) if st else 0
        act = sum(1 for r in st["rows"] if r["values"]["status"] == "Active") if st else 0
        with_q = sum(1 for r in st["rows"] if r["values"].get("max_flow_m3s") is not None) if st else 0
        s = f"{LABELS[key]} · {n} station{'s' * (n != 1)} ({act} active)"
        if pk:
            s += f", {with_q} with peak-flow records"
        return s
    if key == "climate_stn":
        rows = layers[0]["rows"] if layers else []
        nn = sum(1 for r in rows if r["values"]["normals"] == "Yes")
        cur = sum(1 for r in rows if r["values"]["last_date"][:4] >= "2025")
        return f"{LABELS[key]} · {len(rows)} stations ({cur} reporting now, {nn} with normals)"
    bits = [f"{len(l['rows']):,} {l['name'].split(' – ', 1)[-1].split(' (')[0].lower()}" + (" (capped)" if l.get("capped") else "")
            for l in layers if l["rows"]]
    return f"{LABELS[key]} · " + (", ".join(bits) if bits else "nothing in this area")
