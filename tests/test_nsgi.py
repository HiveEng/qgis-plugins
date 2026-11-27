import os as _os, sys as _sys, types
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path.insert(0, ROOT + "/tests")
pkg = types.ModuleType("globetrotter"); pkg.__path__ = [ROOT + "/globetrotter"]; _sys.modules["globetrotter"] = pkg
from globetrotter import nsgi
from nsgi_fake import NsgiHttp

BBOX = [-63.7, 44.6, -63.5, 44.75]
h = NsgiHttp(wet_lines=2500)
w = nsgi.fetch_water(h, BBOX)
assert len(w["wet_lines"]) == 2500, len(w["wet_lines"])                 # 2000 + 500, paged
assert len([c for c in h.calls if "/MapServer/4/" in c]) == 2
assert len(w["wet_polys"]) == 3 and len(w["points"]) == 2 and w["rapids"] == []
v = w["wet_lines"][1]["values"]
assert v["name"] == "Sackville River" and v["z_m"] == 12.5 and v["length_m"] == 140.12 and v["feat_desc"].startswith("River")
assert w["wet_lines"][0]["values"]["name"] == ""
w2 = nsgi.fetch_water(NsgiHttp(10), BBOX, wanted=["wet_polys"])
assert list(w2) == ["wet_polys"]

L = nsgi.fetch_lidar(NsgiHttp(), BBOX)
codes = sorted(r["values"]["product_code"] for r in L["rows"])
assert codes == ["DEM", "DSM", "LAZ", "LAZ", "LAZ"], codes                  # HILL/INT not asked for by default
dem = [r for r in L["rows"] if r["values"]["product_code"] == "DEM"][0]["values"]
assert dem["reference"] == "1044650063500_201415" and dem["resolution"] == "1 m" and dem["project_name"] == "Halifax_Harbor"
assert dem["vertical_datum"] == "CGVD2013" and dem["year"] == "2014" and dem["get_it"] == nsgi.EXPLORER
laz = [r for r in L["rows"] if r["values"]["product_code"] == "LAZ"][0]["values"]
assert laz["reference"] == "450_4945_201415" and laz["size_mb"] == 2.0, laz
assert laz["vertical_datum"] == "CGVD28"                                     # filled from the project record
assert L["projects"]["201415"]["start"] == "2014-11-06"
s = nsgi.lidar_summary(L)
assert s.startswith("NS lidar tiles · 5 (") and "flown 2014" in s, s
L2 = nsgi.fetch_lidar(NsgiHttp(), BBOX, products=["HILL"])
assert [r["values"]["product_code"] for r in L2["rows"]] == ["HILL"]

print("nsgi fetch OK")
# QGIS layers (skipped where QGIS isn't installed, e.g. CI)
try:
    from qgis.core import QgsApplication
except ImportError:
    raise SystemExit(0)
app = QgsApplication([], False); app.initQgis()
from globetrotter import special
from globetrotter.categories import SPECIAL, KEYWORDS
assert SPECIAL["nswater"][0] == "water" and SPECIAL["nslidar"][0] == "elevation" and "lidar" in KEYWORDS["nslidar"]
assert special.applies("nswater", BBOX)[0] and not special.applies("nslidar", [-66.1, 45.2, -66.0, 45.3])[0]
p = special.fetch("nswater", NsgiHttp(2500), BBOX, {}, "/tmp")
assert p["count"] == 2505 and "3 layers" in p["summary"], p["summary"]
lyrs = special.layers(p, {})
assert [l.featureCount() for l in lyrs] == [2500, 3, 2], [l.featureCount() for l in lyrs]
assert all(l.isValid() for l in lyrs) and lyrs[0].name() == "NS water – Rivers, streams & shoreline"
f = next(lyrs[0].getFeatures())
assert f["z_m"] == 12.5 and f.geometry().isMultipart()
pl = special.fetch("nslidar", NsgiHttp(), BBOX, {"products": ["DEM", "LAZ"]}, "/tmp")
ll = special.layers(pl, {})
assert len(ll) == 1 and ll[0].featureCount() == 4 and ll[0].renderer().type() == "categorizedSymbol"
from globetrotter.widgets import write_vector
for lyr in lyrs + ll:
    for ext, drv in ((".gpkg", "GPKG"), (".csv", "CSV")):
        out = f"/tmp/nsgi_test_{lyr.featureCount()}_{abs(hash(lyr.name()))}{ext}"
        ok, msg = write_vector(lyr, out, drv, None)
        assert ok, (lyr.name(), msg)
print("nsgi OK")
