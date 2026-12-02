"""Nova Scotia provincial map services (NSGI: nsgiwa / nsgiwa2.novascotia.ca), Open Government Licence – Nova Scotia.

Five sources, each a set of parts (vector layers queried for the area; some raster map layers exported
as clipped GeoTIFF images on Download):

nsparcels   property parcels (NSPRD, PID outlines), civic numbers, building footprints, survey control (NSCRS)
nsflood     flood risk areas (Flood Damage Reduction); rasters: high-water coastline, projected coastal
            flooding (current day, worst case 2050 and 2100)
nshydro     watersheds (primary → sub-tertiary), NS Hydrographic Network, registered public drinking-water
            supplies, wet-areas mapping (flow lines + wetness index raster)
nsground    surficial aquifers, arsenic risk for wells, forest soil types, ecodistricts, protected areas,
            wilderness areas & nature reserves, geoheritage sites
nstopo      NSTDB 1:10,000 buildings, structures, utilities, land cover, designated areas, spot elevations and
            breaklines, NS Road Network, plus hillshade / slope / aspect rasters
"""
import math
import urllib.parse

from .arcgis import geometry, get, number, query, rows_from, text

W = "https://nsgiwa.novascotia.ca/arcgis/rest/services"
W2 = "https://nsgiwa2.novascotia.ca/arcgis/rest/services"
ATTRIBUTION = "Province of Nova Scotia, NSGI map services (Open Government Licence – Nova Scotia)"
UTM20 = "EPSG:2961"  # NAD83(CSRS) / UTM zone 20N, the services' native system


def _s(*n):
    return lambda a: text(get(a, *n))


def _n(*n):
    return lambda a: number(get(a, *n))


def _yyyymmdd(*n):
    def f(a):
        v = text(get(a, *n))
        return f"{v[:4]}-{v[4:6]}-{v[6:8]}" if len(v) == 8 and v.isdigit() else v
    return f


def _epoch(*n):
    from .arcgis import epoch_date
    return lambda a: epoch_date(get(a, *n))


TDB = [("feature", str, "Feature", _s("FEAT_DESC")), ("code", str, "Feature code", _s("FEAT_CODE")),
       ("z_m", float, "Elevation (m, CGVD2013)", _n("ZVALUE"))]
NSCRS = [("station", str, "Station number", _s("STATIONNUM")), ("name", str, "Station name", _s("STATIONNAM")),
         ("network", str, "Network", _s("STATIONTYP")), ("description", str, "Description", _s("STATIONDES")),
         ("monument", str, "Monument", _s("MONTYPEDES")), ("condition", str, "Condition", _s("MONSTATDES")),
         ("status_date", str, "Status date", _epoch("STATUSDATE")), ("built", str, "Constructed", _epoch("CONSTDATE")),
         ("gps", str, "GPS suitability", _s("GPSDES")), ("replaced_by", str, "Replaced by", _s("REPLACE_BY")),
         ("comments", str, "Comments", _s("COMMENTS"))]
ROADS = [("street", str, "Street", _s("STREET")), ("route", str, "Route", _s("RTE_NO")),
         ("feature", str, "Feature", _s("FEAT_DESC")), ("road_class", str, "Class", _s("ROADC_DESC", "ROADCLASS")),
         ("traffic", str, "Traffic", _s("TRAFF_DESC")), ("owner", str, "Owner", _s("OWNER_DESC", "OWNER")),
         ("structure_id", str, "Structure id", _s("STRUCTID")), ("segment_id", str, "Segment id", _s("SEGID")),
         ("revised", str, "Revised", _yyyymmdd("DATE_REV"))]
WATERSHED = [("code", str, "Code", _s("SUB_TERT_CODE_1", "TERT_CODE", "SEC_CODE", "PRIMARY_CO")),
             ("name", str, "Name", _s("SEC_NAME", "RIVER")), ("primary", str, "Primary", _s("PRIMARY", "PRIMARY_CO")),
             ("secondary", str, "Secondary", _s("SECONDARY", "MAIN_SEC_C")), ("tertiary", str, "Tertiary", _s("TERTIARY_1")),
             ("sub_tertiary", str, "Sub-tertiary", _s("SUB_TERTIA")), ("flow_to", str, "Flows to", _s("FLOW_DIR", "FLOW_DIREC")),
             ("hectares", float, "Area (ha)", _n("Hectares", "HECTARES"))]
GEOHERITAGE = [("site", str, "Site", _s("Site")), ("type", str, "Type", _s("Site_type")),
               ("category", str, "Category", _s("Category", "gcode_desc")), ("age", str, "Age", _s("Age_txt")),
               ("significance", str, "Significance", _s("Sig_txt", "Sig")), ("description", str, "Description", _s("Descriptn")),
               ("link", str, "Link", _s("hotlink"))]


def L(label, url, geom, fields, style, cap=50000, default=True):
    return {"label": label, "url": url, "geom": geom, "fields": fields, "style": style, "cap": cap, "default": default}


def R(label, service, layer, res_m, default=True):
    """Raster map layer: exported (rendered) and clipped on Download."""
    return {"label": label, "raster": service, "layer": layer, "res": res_m, "default": default}


SOURCES = {
    "nsparcels": ("NS property parcels, addresses & survey control", {
        "parcels": L("Property parcels (NSPRD, PID)", f"{W2}/PLAN/PLAN_NSPRD_UT83/MapServer/0", "MultiPolygon",
                     [("pid", str, "PID", _s("PID")), ("layer", str, "Parcel type", _s("DXF_LAYER")),
                      ("map_sheet", str, "Map sheet", _s("FILENAME")), ("source", str, "Source", _s("SOURCE_ID")),
                      ("updated", str, "Updated", _yyyymmdd("UPDAT_DATE"))],
                     {"kind": "outline", "color": "200,0,0"}),
        "civic": L("Civic numbers", f"{W2}/BASE/BASE_Civic_Address_Finder_UT83/MapServer/0", "Point",
                   [("civic_no", str, "Civic number", _s("CIVNUM")), ("point_id", str, "Point id", _s("PNTID")),
                    ("municipality_id", str, "Municipality id", _s("MUN_ID")), ("verified", str, "Verified", _s("VERIFIED")),
                    ("retired", str, "Retired", _s("RETIRED"))],
                   {"kind": "marker", "color": "60,60,60", "shape": "circle"}),
        "footprints": L("Building footprints", f"{W2}/BASE/BASE_Civic_Address_Finder_UT83/MapServer/5", "MultiPolygon",
                        [("captured", str, "Captured", _yyyymmdd("AGE")), ("method", str, "Method", _s("METHOD")),
                         ("accuracy", str, "Accuracy", _s("RESOLUTION")), ("code", str, "Feature code", _s("FCODE")),
                         ("community", str, "Community", _s("COMMUNITY"))],
                        {"kind": "fill", "color": "120,120,120,140", "outline": "60,60,60"}),
        "nscrs_hpn": L("Survey control – High Precision Network (intact)", f"{W}/LOC/LOC_NSCRS_Stations_UT83/MapServer/4",
                       "Point", NSCRS, {"kind": "marker", "color": "0,0,0", "shape": "triangle"}),
        "nscrs_acs": L("Survey control – NSACS/CACS (intact)", f"{W}/LOC/LOC_NSCRS_Stations_UT83/MapServer/1",
                       "Point", NSCRS, {"kind": "marker", "color": "40,40,200", "shape": "triangle"}),
        "nscrs_ccs": L("Survey control – NSCCS ATS77 (intact)", f"{W}/LOC/LOC_NSCRS_Stations_UT83/MapServer/11",
                       "Point", NSCRS, {"kind": "marker", "color": "120,120,120", "shape": "triangle"}),
        "nscrs_lost": L("Survey control – not intact (HPN + NSACS)", [f"{W}/LOC/LOC_NSCRS_Stations_UT83/MapServer/5",
                                                                      f"{W}/LOC/LOC_NSCRS_Stations_UT83/MapServer/2"],
                        "Point", NSCRS, {"kind": "marker", "color": "200,0,0", "shape": "cross"}, default=False),
    }),
    "nsflood": ("NS flood risk & coastal flooding", {
        "flood_risk": L("Flood risk areas (Flood Damage Reduction Program)", f"{W}/WTR/WTR_FloodDamageReduction_UT83/MapServer/0",
                        "MultiPolygon", [("flood_zone", str, "Flood zone (study, return period)", _s("FLOOD_YEAR"))],
                        {"kind": "categorized", "field": "flood_zone"}),
        # One province-wide line the service won't return as a feature, so it is rendered like the rasters.
        "high_water": R("High-water coastline (raster)", f"{W}/OCN/OCN_High_Water_Coastline_UT83/MapServer", 0, 2),
        "coast_now": R("Projected coastal flooding – current day (raster)", f"{W}/OCN/OCN_Projected_Current_Day_Flooding_UT83/MapServer", 0, 2),
        "coast_2050": R("Projected coastal flooding – worst case 2050 (raster)", f"{W}/OCN/OCN_Projected_Worst_Case_Flooding_2050_UT83/MapServer", 0, 2),
        "coast_2100": R("Projected coastal flooding – worst case 2100 (raster)", f"{W}/OCN/OCN_Projected_Worst_Case_Flooding_2100_UT83/MapServer", 0, 2),
    }),
    "nshydro": ("NS watersheds, hydrography & drinking water", {
        "ws_primary": L("Primary watersheds", f"{W}/WTR/WTR_Watersheds_UT83/MapServer/0", "MultiPolygon", WATERSHED,
                        {"kind": "outline", "color": "0,60,160"}),
        "ws_secondary": L("Secondary watersheds", f"{W}/WTR/WTR_Watersheds_UT83/MapServer/1", "MultiPolygon", WATERSHED,
                          {"kind": "outline", "color": "31,120,180"}),
        "ws_tertiary": L("Tertiary watersheds", f"{W}/WTR/WTR_Watersheds_UT83/MapServer/2", "MultiPolygon", WATERSHED,
                         {"kind": "outline", "color": "100,160,220"}),
        "ws_sub": L("Sub-tertiary watersheds", f"{W}/WTR/WTR_Watersheds_UT83/MapServer/3", "MultiPolygon", WATERSHED,
                    {"kind": "outline", "color": "150,190,230"}),
        "drinking": L("Registered public drinking-water supplies", f"{W}/WTR/WTR_PublicRegisteredDrinkingWaterSupplies_UT83/MapServer/0",
                      "Point", [("site", str, "Site", _s("SITE")), ("company", str, "Company / owner", _s("COMPANY", "WATER_AUTH", "APPLICANT")),
                                ("source", str, "Source", _s("SOURCE_TYP")), ("supply", str, "Supply", _s("SUPPLY")),
                                ("address", str, "Address", lambda a: " ".join(x for x in (text(get(a, "CIVIC_DES")), text(get(a, "STREET")),
                                                                                           text(get(a, "STREET_TYP"))) if x)),
                                ("community", str, "Community", _s("COMMUNITY")), ("county", str, "County", _s("COUNTY")),
                                ("pid", str, "PID", _s("PID")), ("district", str, "District", _s("DISTRICT"))],
                      {"kind": "marker", "color": "0,120,255", "shape": "circle"}),
        "nshn_lines": L("NS Hydrographic Network – lines", f"{W}/WTR/WTR_NSHN_UT83/MapServer/1", "MultiLineString",
                        [("code", str, "Feature code", _s("FEAT_CODE")), ("class", str, "Line class", _s("LINE_CLASS")),
                         ("river", str, "River", _s("RIVNAME_1")), ("lake", str, "Lake", _s("LAKENAME_1")),
                         ("flow_dir", str, "Flow direction", _s("FLOWDIR")), ("z_m", float, "Elevation (m)", _n("ZVALUE")),
                         ("length_m", float, "Length (m)", _n("PLANLENGTH"))],
                        {"kind": "line", "color": "31,120,180", "width": "0.3"}, default=False),
        "nshn_polys": L("NS Hydrographic Network – polygons", f"{W}/WTR/WTR_NSHN_UT83/MapServer/2", "MultiPolygon",
                        [("feature", str, "Feature", _s("FEAT_DESC")), ("class", str, "Class", _s("POLY_CLASS")),
                         ("name", str, "Name", _s("NAME_1")), ("z_m", float, "Elevation (m)", _n("ZVALUE"))],
                        {"kind": "fill", "color": "166,206,227,150", "outline": "31,120,180"}, default=False),
        "wam_flow": L("Wet-areas mapping – predicted flow lines", f"{W}/FOR/FOR_WetAreasMapping_UT83/MapServer/0", "MultiLineString",
                      [("flow_class", str, "Flow class", _s("GRID_CODE")), ("arc_id", str, "Arc id", _s("ARCID"))],
                      {"kind": "line", "color": "0,150,200", "width": "0.3"}, default=False),
        "wam_index": R("Wet-areas mapping – wetness index (raster)", f"{W}/FOR/FOR_WetAreasMapping_UT83/MapServer", 1, 2, default=False),
    }),
    "nsground": ("NS ground, soils & protected areas", {
        "aquifers": L("Surficial aquifers", f"{W}/GEOL/GEOL_hg_SurficialAquifers_h490ns_UT83/MapServer/0", "MultiPolygon",
                      [("aquifer_id", str, "Aquifer id", _s("AQ_ID")), ("area_m2", float, "Area (m²)", _n("area_m2")),
                       ("study", str, "Study", _s("STUDY_REF"))], {"kind": "fill", "color": "0,150,200,90", "outline": "0,100,160"}),
        "arsenic": L("Arsenic risk for water wells", f"{W}/GEOL/GEOL_hg_ArsenicRiskWaterWells_h499ns_UT83/MapServer/0", "MultiPolygon",
                     [("risk", str, "Relative risk", _s("Risk"))], {"kind": "categorized", "field": "risk"}),
        "soils": L("Forest soil types (FEC)", f"{W}/FOR/FOR_FEC_SoilType_UT83/MapServer/2", "MultiPolygon",
                   [("soil_type", str, "Soil type", _s("SoilType")), ("soil_group", str, "Soil group", _s("STGroup")),
                    ("hectares", float, "Area (ha)", _n("HECTARES"))], {"kind": "categorized", "field": "soil_group"}),
        "ecodistricts": L("Ecodistricts (Ecological Land Classification)", f"{W}/FOR/FOR_EcologicalLandClassification_2015_UT83/MapServer/1",
                          "MultiPolygon", [("ecodistrict", str, "Ecodistrict", _s("ELARPTNAME", "ECODISTRIC")),
                                           ("ecoregion", str, "Ecoregion", _s("ECOREGION")), ("hectares", float, "Area (ha)", _n("HECTARES"))],
                          {"kind": "outline", "color": "60,130,60"}),
        "protected": L("Protected areas system", f"{W}/ENV/ENV_NS_Prot_Area_Sys_UT83/MapServer/0", "MultiPolygon",
                       [("name", str, "Name", _s("Pro_Name")), ("designation", str, "Designation", _s("Protect1")),
                        ("designation_2", str, "Designation 2", _s("Protect2")), ("owner", str, "Owner", _s("Owner")),
                        ("authority", str, "Authority", _s("Authority")), ("status", str, "Status", _s("Status")),
                        ("legal_effect", str, "Legal effect", _s("Lgl_Effect")), ("link", str, "Link", _s("Web_URL"))],
                       {"kind": "fill", "color": "77,175,74,90", "outline": "40,120,40"}),
        "wilderness": L("Wilderness areas & nature reserves", f"{W}/ENV/ENVWAandNRUT83V1/MapServer/0", "MultiPolygon",
                        [("pid", str, "PID", _s("PGPI")), ("code", str, "Code", _s("FCode")), ("hectares", float, "Area (ha)", _n("Hectares"))],
                        {"kind": "fill", "color": "30,120,30,90", "outline": "20,90,20"}),
        "geoheritage": L("Geoheritage sites", [f"{W}/GEOL/GEOL_gh_d477ns_Geoheritage_Sites_UT83/MapServer/{i}" for i in (1, 3, 4)],
                         "Point", GEOHERITAGE, {"kind": "marker", "color": "160,90,30", "shape": "star"}),
    }),
    "nstopo": ("NS topographic base (NSTDB 1:10,000) & roads", {
        "buildings": L("Buildings (areas)", f"{W}/BASE/BASE_NSTDB_10k_Buildings_UT83/MapServer/4", "MultiPolygon", TDB,
                       {"kind": "fill", "color": "110,110,110,160", "outline": "50,50,50"}),
        "building_pts": L("Buildings (points)", [f"{W}/BASE/BASE_NSTDB_10k_Buildings_UT83/MapServer/{i}" for i in (2, 3)], "Point", TDB,
                          {"kind": "categorized", "field": "feature"}),
        "structures": L("Structures (points, lines, areas)", [f"{W}/BASE/BASE_NSTDB_10k_Structures_UT83/MapServer/{i}" for i in (1, 2, 3)],
                        "mixed", TDB, {"kind": "categorized", "field": "feature"}),
        "utilities": L("Utilities – power lines, towers, pipelines", [f"{W}/BASE/BASE_NSTDB_10k_Utilities_UT83/MapServer/{i}" for i in (1, 2, 3)],
                       "mixed", TDB, {"kind": "categorized", "field": "feature"}),
        "land_cover": L("Land cover (areas)", f"{W}/BASE/BASE_NSTDB_10k_Land_Cover_UT83/MapServer/3", "MultiPolygon", TDB,
                        {"kind": "categorized", "field": "feature"}),
        "land_cover_lp": L("Land cover (lines, points)", [f"{W}/BASE/BASE_NSTDB_10k_Land_Cover_UT83/MapServer/{i}" for i in (1, 2)],
                           "mixed", TDB, {"kind": "categorized", "field": "feature"}, default=False),
        "designated": L("Designated areas (parks, cemeteries, reserves…)", f"{W}/BASE/BASE_NSTDB_10k_Designated_Areas_UT83/MapServer/1",
                        "MultiPolygon", TDB, {"kind": "categorized", "field": "feature"}),
        "spot_heights": L("Spot elevations (DTM)", f"{W}/BASE/BASE_NSTDB_10k_DTM_UT83/MapServer/0", "Point", TDB,
                          {"kind": "marker", "color": "120,80,40", "shape": "cross"}),
        "breaklines": L("Breaklines (DTM)", f"{W}/BASE/BASE_NSTDB_10k_DTM_UT83/MapServer/1", "MultiLineString", TDB,
                        {"kind": "line", "color": "150,100,50", "width": "0.3"}, default=False),
        "roads": L("NS Road Network – highways & roads", [f"{W}/TRNS/TRNS_NSRN_Roads_UT83/MapServer/{i}" for i in (6, 7)],
                   "MultiLineString", ROADS, {"kind": "categorized", "field": "road_class"}),
        "bridges": L("NS Road Network – bridges", f"{W}/TRNS/TRNS_NSRN_Roads_UT83/MapServer/4", "MultiLineString", ROADS,
                     {"kind": "line", "color": "200,0,0", "width": "0.8"}),
        "railways": L("Railways", f"{W}/TRNS/TRNS_NSRN_Roads_UT83/MapServer/5", "MultiLineString", ROADS,
                      {"kind": "line", "color": "40,40,40", "width": "0.6"}),
        "trails": L("Trails & non-vehicle features", f"{W}/TRNS/TRNS_NSRN_Roads_UT83/MapServer/9", "MultiLineString", ROADS,
                    {"kind": "line", "color": "120,80,40", "width": "0.3"}, default=False),
        "hillshade": R("Hillshade (raster)", f"{W}/ELEV/ELEV_NSTDB_Elevation_UT83/MapServer", 0, 5),
        "relief": R("Colour shaded relief (raster)", f"{W}/ELEV/ELEV_NSTDB_Elevation_UT83/MapServer", 1, 5, default=False),
        "slope": R("Slope, degrees (raster)", f"{W}/ELEV/ELEV_NSTDB_Elevation_UT83/MapServer", 2, 5),
        "aspect": R("Aspect (raster)", f"{W}/ELEV/ELEV_NSTDB_Elevation_UT83/MapServer", 3, 5, default=False),
    }),
}
KEYS = tuple(SOURCES)


def part_options(key):
    return [(k, v["label"]) for k, v in SOURCES[key][1].items()]


def defaults(key):
    return [k for k, v in SOURCES[key][1].items() if v["default"]]


def _geom_kind(g):
    t = g["type"]
    return "MultiPolygon" if "Polygon" in t else ("MultiLineString" if "Line" in t else ("Point" if t == "Point" else "MultiPoint"))


def fetch(key, http, bbox, wanted=None, cancelled=None, progress=None, log=None):
    """{'layers': [layer specs], 'rasters': [raster jobs]} for the wanted parts."""
    title, parts = SOURCES[key]
    wanted = set(defaults(key) if wanted is None else wanted)
    specs, rasters = [], []
    todo = [(k, p) for k, p in parts.items() if k in wanted]
    for i, (part, p) in enumerate(todo):
        if cancelled and cancelled():
            break
        if "raster" in p:
            rasters.append({"part": part, "name": f"{title.split(' (')[0]} – {p['label'].replace(' (raster)', '')}",
                            "service": p["raster"], "layer": p["layer"], "res": p["res"], "bbox": list(bbox)})
            continue
        urls = p["url"] if isinstance(p["url"], list) else [p["url"]]
        rows = []
        try:
            for u in urls:
                feats = query(http, u, bbox, page=1000, max_features=p["cap"], cancelled=cancelled)
                rows += rows_from(feats, lambda a: {n: g(a) for n, _t, _al, g in p["fields"]})
        except Exception as e:
            if log:
                log(f"{p['label']}: {e}")
        fields = [(n, t, al) for n, t, al, _g in p["fields"]]
        if part.startswith("nscrs"):
            fields += [("lon", float, "Longitude"), ("lat", float, "Latitude")]
            for r in rows:
                x, y = r["geometry"]["coordinates"][:2] if r["geometry"]["type"] == "Point" else r["geometry"]["coordinates"][0][:2]
                r["values"].update(lon=round(x, 7), lat=round(y, 7))
        if not fields:
            fields = [("feature", str, "Feature")]
            for r in rows:
                r["values"]["feature"] = p["label"]
        kinds = sorted({_geom_kind(r["geometry"]) for r in rows}) if p["geom"] == "mixed" else [p["geom"]]
        for gk in kinds:
            sub = rows if p["geom"] != "mixed" else [r for r in rows if _geom_kind(r["geometry"]) == gk]
            suffix = "" if len(kinds) == 1 else {"MultiPolygon": " – areas", "MultiLineString": " – lines"}.get(gk, " – points")
            label = p["label"].split(" (points, lines")[0]
            specs.append({"part": part, "name": f"{title.split(' (')[0]} – {label}{suffix}", "geom": gk, "fields": fields,
                          "rows": sub, "style": p["style"], "attribution": ATTRIBUTION,
                          "capped": len(rows) >= p["cap"]})
        if progress:
            progress((i + 1) / len(todo))
    return {"layers": specs, "rasters": rasters}


def summary(key, res):
    title = SOURCES[key][0]
    bits = []
    for l in res["layers"]:
        if l["rows"]:
            label = l["name"].split(" – ", 1)[-1].split(" (")[0]
            bits.append(f"{label} {len(l['rows']):,}" + (" (capped)" if l.get("capped") else ""))
    if res["rasters"]:
        bits.append(f"{len(res['rasters'])} raster map{'s' * (len(res['rasters']) != 1)} on Download")
    return f"{title} · " + ("; ".join(bits) if bits else "nothing in this area")


# ----------------------------------------------------------------------------- raster export
def utm_box(bbox):
    """lon/lat box -> NAD83(CSRS) UTM 20N box (pure maths, NAD83 ≈ WGS84 at this scale for the request)."""
    pts = [_ll_to_utm20(x, y) for x in (bbox[0], bbox[2]) for y in (bbox[1], bbox[3])]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def _ll_to_utm20(lon, lat):
    a, f, k0 = 6378137.0, 1 / 298.257222101, 0.9996
    e2 = f * (2 - f)
    ep2 = e2 / (1 - e2)
    lon0 = math.radians(-63.0)
    phi, lam = math.radians(lat), math.radians(lon)
    n = a / math.sqrt(1 - e2 * math.sin(phi) ** 2)
    t, c = math.tan(phi) ** 2, ep2 * math.cos(phi) ** 2
    A = math.cos(phi) * (lam - lon0)
    m = a * ((1 - e2 / 4 - 3 * e2 ** 2 / 64 - 5 * e2 ** 3 / 256) * phi
             - (3 * e2 / 8 + 3 * e2 ** 2 / 32 + 45 * e2 ** 3 / 1024) * math.sin(2 * phi)
             + (15 * e2 ** 2 / 256 + 45 * e2 ** 3 / 1024) * math.sin(4 * phi) - (35 * e2 ** 3 / 3072) * math.sin(6 * phi))
    x = k0 * n * (A + (1 - t + c) * A ** 3 / 6 + (5 - 18 * t + t ** 2 + 72 * c - 58 * ep2) * A ** 5 / 120) + 500000
    y = k0 * (m + n * math.tan(phi) * (A ** 2 / 2 + (5 - t + 9 * c + 4 * c ** 2) * A ** 4 / 24
                                        + (61 - 58 * t + t ** 2 + 600 * c - 330 * ep2) * A ** 6 / 720))
    return x, y


def export_plan(job, max_px=12000, tile=2048):
    """Pixel grid and tile requests for a raster job: (width, height, res, box, [(col, row, w, h, url)])."""
    x0, y0, x1, y1 = utm_box(job["bbox"])
    res = max(job["res"], (x1 - x0) / max_px, (y1 - y0) / max_px)
    w, h = max(1, int(math.ceil((x1 - x0) / res))), max(1, int(math.ceil((y1 - y0) / res)))
    x1, y1 = x0 + w * res, y0 + h * res
    tiles = []
    for r in range(0, h, tile):
        for c in range(0, w, tile):
            tw, th = min(tile, w - c), min(tile, h - r)
            bx0, by1 = x0 + c * res, y1 - r * res
            q = {"bbox": f"{bx0},{by1 - th * res},{bx0 + tw * res},{by1}", "bboxSR": "2961", "imageSR": "2961",
                 "size": f"{tw},{th}", "format": "png32", "transparent": "true", "dpi": "96",
                 "layers": f"show:{job['layer']}", "f": "image"}
            tiles.append((c, r, tw, th, f"{job['service']}/export?" + urllib.parse.urlencode(q)))
    return w, h, res, (x0, y0, x1, y1), tiles


def export_raster(http, job, path, progress=None, cancelled=None):
    """Render a map-service raster layer for the job's area into a GeoTIFF (RGBA, UTM 20N)."""
    from osgeo import gdal, osr
    w, h, res, (x0, _y0, _x1, y1), tiles = export_plan(job)
    drv = gdal.GetDriverByName("GTiff")
    ds = drv.Create(path, w, h, 4, gdal.GDT_Byte, ["COMPRESS=DEFLATE", "TILED=YES", "PHOTOMETRIC=RGB", "ALPHA=YES"])
    ds.SetGeoTransform((x0, res, 0, y1, 0, -res))
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(2961)
    ds.SetProjection(srs.ExportToWkt())
    try:
        for i, (c, r, tw, th, url) in enumerate(tiles):
            if cancelled and cancelled():
                raise RuntimeError("cancelled")
            data = http.get_bytes(url)
            mem = f"/vsimem/gt_{id(job)}_{i}.png"
            gdal.FileFromMemBuffer(mem, data)
            try:
                src = gdal.Open(mem)
                if src is None:
                    raise RuntimeError("map service did not return an image: " + data[:120].decode("latin-1", "replace"))
                for b in range(1, 5):
                    sb = src.GetRasterBand(min(b, src.RasterCount))
                    buf = sb.ReadRaster(0, 0, src.RasterXSize, src.RasterYSize, tw, th)
                    if b == 4 and src.RasterCount < 4:
                        buf = bytes([255]) * (tw * th)
                    ds.GetRasterBand(b).WriteRaster(c, r, tw, th, buf)
                src = None
            finally:
                gdal.Unlink(mem)
            if progress:
                progress((i + 1) / len(tiles))
        ds.GetRasterBand(4).SetColorInterpretation(gdal.GCI_AlphaBand)
    finally:
        ds = None
    return path
