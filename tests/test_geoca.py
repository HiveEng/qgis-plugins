import os as _os, sys as _sys, types, datetime
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path.insert(0, ROOT + "/tests")
pkg = types.ModuleType("globetrotter"); pkg.__path__ = [ROOT + "/globetrotter"]; _sys.modules["globetrotter"] = pkg
from globetrotter import municipal, federal, arcgis
from geoca_fake import GeoHttp

# --- helpers
assert municipal._yymmdd(260303) == "2026-03-03" and municipal._yymmdd(0) == "" and municipal._yymmdd(991231) == "1999-12-31"
assert arcgis.geometry({"paths": [[[1, 2, 9], [3, 4, 9]]]}) == {"type": "MultiLineString", "coordinates": [[[1, 2], [3, 4]]]}
assert arcgis.geometry({"x": 1.0, "y": 2.0}) == {"type": "Point", "coordinates": [1.0, 2.0]}
assert arcgis.geometry({"x": "NaN" and float("nan"), "y": 1}) is None
assert arcgis.number("12,000") == 12000.0 and arcgis.number("") is None
m = municipal.guess_mapping([("OBJECTID", "", "OID"), ("Permit_No", "", "String"), ("Permit_Type", "", "String"),
                             ("Status", "", "String"), ("Issued_Date", "", "Date"), ("Civic_Address", "", "String"),
                             ("Est_Value", "", "String")], "permits")
assert m == {"permit_no": "Permit_No", "permit_type": "Permit_Type", "status": "Status", "issued": "Issued_Date",
             "address": "Civic_Address", "value": "Est_Value"}, m
z = municipal.guess_mapping([("FID", "", "OID"), ("ZONE_TAG", "", "String"), ("ZONES", "", "String")], "zoning")
assert z == {"zone": "ZONE_TAG", "zone_desc": "ZONES"}, z
since = (datetime.date.today() - datetime.timedelta(days=365)).isoformat()
assert municipal.keep_permit({"status": "Issued", "applied": "2015-01-01"}, since)
assert not municipal.keep_permit({"status": "Completed", "closed": "2015-01-01"}, since)
assert municipal.keep_permit({"status": "Completed", "closed": "2099-01-01"}, since)
assert municipal.keep_permit({"status": "", "applied": ""}, since)

# --- Quispamsis + Rothesay + Saint John (all official, no discovery needed)
QR = (-66.0, 45.37, -65.93, 45.46)
h = GeoHttp()
parts = municipal.fetch(h, QR)
names = sorted((p["municipality"], p["kind"], len(p["rows"])) for p in parts)
assert names == [("Quispamsis", "permits", 4), ("Quispamsis", "zoning", 3), ("Rothesay", "zoning", 1),
                 ("Saint John", "permits", 1), ("Saint John", "zoning", 1)], names
assert not any("arcgis.com/sharing" in c for c in h.calls)                 # official layers -> no search
q = next(p for p in parts if p["kind"] == "permits" and p["municipality"] == "Quispamsis")["rows"][0]["values"]
assert q["permit_no"] == "DP26-100" and q["status"] == "Active" and q["link"].startswith("https://") and q["pid"] == "54106"
assert "ActivePermit" not in q["details"] and "PermitNumber" not in q["details"]
assert municipal.summary(parts).startswith("Municipal permits & zoning · ")

# --- HRM: period filter + paging
hp = municipal.fetch(GeoHttp(2300), (-63.7, 44.6, -63.5, 44.7), kinds=["permits"])
assert len(hp) == 1 and len(hp[0]["rows"]) == 1150, len(hp[0]["rows"])     # completed 2015 ones dropped
r = hp[0]["rows"][0]["values"]
assert r["address"] == "18 HARDMAN LANE WINDSOR JUNCTION" and r["value"] == 5000 and r["applied"] == "2026-01-01"
assert len(municipal.fetch(GeoHttp(2300), (-63.7, 44.6, -63.5, 44.7), kinds=["permits"], period="all")[0]["rows"]) == 2300

# --- Saint John: codes, AS/400 dates, duplicate rows collapsed
sj = municipal.fetch(GeoHttp(), (-66.1, 45.25, -66.0, 45.3))
sjp = next(p for p in sj if p["kind"] == "permits" and p["municipality"] == "Saint John")
assert len(sjp["rows"]) == 1, len(sjp["rows"])
v = sjp["rows"][0]["values"]
assert v["permit_no"] == "26-123" and v["applied"] == "2026-02-20" and v["status"].startswith("AP") and v["value"] == 6000
assert "BPAEBY: PH1623" in v["details"] and "BPPCNB" not in v["details"]

# --- Elsewhere: discovery (unverified), local-only, title filter
h2 = GeoHttp()
d = municipal.fetch(h2, (-62.6, 45.55, -62.45, 45.65))
assert [(p["municipality"], p["kind"], p["verified"], len(p["rows"])) for p in d] == [("Building Permits (unverified)", "permits", False, 1)], d
dv = d[0]["rows"][0]["values"]
assert dv["permit_no"] == "X-1" and dv["value"] == 12000 and dv["issued"] == "2026-01-01"
assert not any("nation.example" in c or "burn.example" in c for c in h2.calls)
assert municipal.fetch(GeoHttp(), (-62.6, 45.55, -62.45, 45.65), discover_more=False) == []
specs = municipal.payload_layers(parts)
assert [s["name"] for s in specs] == ["Permits – Quispamsis", "Permits – Saint John", "Zoning – Quispamsis",
                                     "Zoning – Rothesay", "Zoning – Saint John"], [s["name"] for s in specs]

# --- federal
TRURO = (-63.35, 45.33, -63.2, 45.4)
g = federal.fetch("geology", GeoHttp(), TRURO)
assert [l["part"] for l in g] == ["surficial", "detailed_maps", "bedrock"] and g[0]["rows"][0]["values"]["unit"] == "Till"
assert federal.summary("geology", g) == "Geology (GSC) · 1 surficial geology, 1 bedrock geology", federal.summary("geology", g)
c = federal.fetch("chn", GeoHttp(), TRURO)
assert [len(l["rows"]) for l in c] == [5, 1, 1] and c[0]["rows"][0]["geometry"]["type"] == "MultiLineString"
e = federal.fetch("envcon", GeoHttp(), TRURO)
assert [l["part"] for l in e] == ["protected", "habitat_areas", "habitat_points", "npri"]
assert e[3]["rows"][0]["values"]["facility"] == "Truro plant" and e[3]["rows"][0]["values"]["year"] == "2025"
hy = federal.fetch("hydrometric", GeoHttp(), TRURO)
st = hy[0]["rows"]
assert [r["values"]["station"] for r in st] == ["01DG001", "01DG000", "01DG002"]       # active first, largest first
s0 = st[1]["values"]
assert s0["years_peaks"] == 5 and s0["max_flow_m3s"] == 70.0 and s0["max_flow_date"] == "2004-04-05" and s0["mean_peak_m3s"] == 60.0
assert s0["max_level_m"] == 2.8 and s0["real_time"] == "Yes" and "stn=01DG000" in s0["link"]
assert st[2]["values"].get("max_flow_m3s") is None
assert len(hy[1]["rows"]) == 30 and hy[1]["rows"][0]["values"]["units"] in ("m³/s", "m")
assert federal.summary("hydrometric", hy) == "Hydrometric stations & peak flows · 3 stations (2 active), 2 with peak-flow records"
cl = federal.fetch("climate_stn", GeoHttp(), TRURO)
assert cl[0]["rows"][0]["values"]["normals"] == "Yes" and cl[0]["rows"][0]["values"]["daily"] == "1873-01-01 – 2026-11-30"
assert federal.summary("climate_stn", cl) == "Climate stations · 2 stations (1 reporting now, 1 with normals)"
assert federal.fetch("chn", GeoHttp(), TRURO, wanted=[]) == []
print("geoca fetch OK")

try:
    from qgis.core import QgsApplication
except ImportError:
    raise SystemExit(0)
app = QgsApplication([], False); app.initQgis()
from globetrotter import special
from globetrotter.categories import SPECIAL
for k in special.GENERIC:
    assert k in SPECIAL and special.applies(k, TRURO)[0], k
p = special.fetch("municipal", GeoHttp(), QR, {}, "/tmp")
ls = special.layers(p, {})
assert [l.name() for l in ls] == [s["name"] for s in specs]
assert ls[2].renderer().type() == "categorizedSymbol" and len(ls[2].renderer().categories()) == 2
for k in ("geology", "chn", "hydrometric", "climate_stn", "envcon"):
    pl = special.fetch(k, GeoHttp(), TRURO, {}, "/tmp")
    built = special.layers(pl, {})
    assert built and all(l.isValid() and l.featureCount() > 0 for l in built), (k, [(l.name(), l.featureCount()) for l in built])
empty = special.fetch("municipal", GeoHttp(), (-62.6, 45.55, -62.45, 45.65), {"discover": False}, "/tmp")
assert special.layers(empty, {}) == [] and special.layer(empty, {}).featureCount() == 0
from globetrotter.widgets import write_vector
for lyr in ls + special.layers(special.fetch("hydrometric", GeoHttp(), TRURO, {}, "/tmp"), {}):
    for ext, drv in ((".gpkg", "GPKG"), (".csv", "CSV")):
        ok, msg = write_vector(lyr, f"/tmp/geoca_{abs(hash(lyr.name()))}{ext}", drv, None)
        assert ok, (lyr.name(), msg)
print("geoca layers OK")
