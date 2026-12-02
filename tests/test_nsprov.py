import os as _os, sys as _sys, types, math
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path.insert(0, ROOT + "/tests")
pkg = types.ModuleType("globetrotter"); pkg.__path__ = [ROOT + "/globetrotter"]; _sys.modules["globetrotter"] = pkg
from globetrotter import nsprov
from nsprov_fake import NsProvHttp

TRURO = [-63.32, 45.34, -63.24, 45.39]
try:
    from osgeo import gdal, osr
    HAVE_GDAL = True
except ImportError:  # CI runner: pure-Python checks only
    HAVE_GDAL = False
if HAVE_GDAL:  # UTM 20N maths against GDAL/PROJ
    s, t = osr.SpatialReference(), osr.SpatialReference()
    s.ImportFromEPSG(4326); t.ImportFromEPSG(2961)
    s.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER); t.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    ct = osr.CoordinateTransformation(s, t)
    for lon, lat in [(-63.28, 45.37), (-60.0, 46.2), (-66.0, 44.0)]:
        x, y, _ = ct.TransformPoint(lon, lat)
        mx, my = nsprov._ll_to_utm20(lon, lat)
        assert abs(x - mx) < 2 and abs(y - my) < 2, (lon, lat, x - mx, y - my)

out = {}
for k in nsprov.KEYS:
    h = NsProvHttp()
    out[k] = nsprov.fetch(k, h, TRURO)
    assert all("/query?" in c for c in h.calls)
P = {l["name"]: len(l["rows"]) for k in out for l in out[k]["layers"]}
par = out["nsparcels"]
assert P["NS property parcels, addresses & survey control – Property parcels (NSPRD, PID)"] == 2500     # paged 1000s
pr = par["layers"][0]["rows"][0]["values"]
assert pr == {"pid": "20440000", "layer": "CDPIR6", "map_sheet": "mu0402", "source": "", "updated": "2024-10-25"}, pr
hpn = next(l for l in par["layers"] if "High Precision" in l["name"])
v = hpn["rows"][0]["values"]
assert v["station"] == "223915" and v["condition"] == "Intact" and v["status_date"] == "2016-03-24" and v["lon"] == -63.3 and v["lat"] == 45.36
assert not any("not intact" in l["name"].lower() for l in par["layers"])           # off by default
fl = out["nsflood"]
assert [r["part"] for r in fl["rasters"]] == ["high_water", "coast_now", "coast_2050", "coast_2100"]
assert nsprov.summary("nsflood", fl) == "NS flood risk & coastal flooding · Flood risk areas 3; 4 raster maps on Download", nsprov.summary("nsflood", fl)
hy = out["nshydro"]
dw = next(l for l in hy["layers"] if l["part"] == "drinking")["rows"][0]["values"]
assert dw["address"] == "90 Research Dr" and dw["pid"] == "2006785" and dw["source"] == "Ground Water"
ws = next(l for l in hy["layers"] if l["part"] == "ws_tertiary")["rows"][1]["values"]
assert ws["code"] == "1DH-6-B" and ws["name"] == "Salmon R." and ws["hectares"] == 1922.866
assert next(l for l in hy["layers"] if l["part"] == "ws_primary")["rows"][0]["values"]["code"] == "1DH"
topo = out["nstopo"]
names = [l["name"] for l in topo["layers"]]
assert "NS topographic base – Structures – lines" in names and "NS topographic base – Structures – points" in names, names
assert "NS topographic base – Utilities – power lines, towers, pipelines – areas" in names, names
assert P["NS topographic base – Buildings (points)"] == 3 and P["NS topographic base – NS Road Network – highways & roads"] == 3
rd = next(l for l in topo["layers"] if l["part"] == "roads")["rows"][0]["values"]
assert rd["street"] == "Hwy 102" and rd["road_class"] == "Expressway" and rd["revised"] == "2007-12-20"
assert [r["part"] for r in topo["rasters"]] == ["hillshade", "slope"]
assert out["nsground"]["layers"][1]["rows"][0]["values"]["risk"] == "High Risk"
assert nsprov.fetch("nsflood", NsProvHttp(), TRURO, wanted=["flood_risk"])["rasters"] == []

# raster export plan + GeoTIFF
job = fl["rasters"][3]
w, h, res, box, tiles = nsprov.export_plan(job)
assert res == 2 and w == math.ceil((box[2] - box[0]) / 2) and len(tiles) == math.ceil(w / 2048) * math.ceil(h / 2048), (w, h, len(tiles))
big = dict(job, bbox=[-64.0, 44.5, -62.0, 45.8])
bw, bh, bres, _b, bt = nsprov.export_plan(big)
assert max(bw, bh) <= 12000 and bres > 2
if HAVE_GDAL:
    fh = NsProvHttp()
    p = nsprov.export_raster(fh, job, "/tmp/nsprov_coast2100.tif")
    ds = gdal.Open(p)
    gt = ds.GetGeoTransform()
    assert ds.RasterXSize == w and ds.RasterYSize == h and ds.RasterCount == 4 and gt[1] == 2 and gt[5] == -2
    assert "2961" in ds.GetProjection() or "UTM zone 20N" in ds.GetProjection()
    assert abs(gt[0] - box[0]) < 1e-6 and ds.GetRasterBand(3).ReadRaster(0, 0, 1, 1) == bytes([200])
    assert ds.GetRasterBand(4).GetColorInterpretation() == gdal.GCI_AlphaBand
    assert len(fh.exports) == len(tiles) and "layers=show%3A0" in fh.exports[0]
    ds = None
print("nsprov fetch OK")

try:
    from qgis.core import QgsApplication
except ImportError:
    raise SystemExit(0)
app = QgsApplication([], False); app.initQgis()
from globetrotter import special
from globetrotter.categories import SPECIAL
for k in nsprov.KEYS:
    assert k in SPECIAL and special.applies(k, TRURO)[0] and not special.applies(k, [-66.1, 45.9, -66.0, 46.0])[0], k
    pl = special.fetch(k, NsProvHttp(), TRURO, {}, "/tmp")
    ls = special.layers(pl, {})
    assert ls and all(l.isValid() and l.featureCount() > 0 for l in ls), (k, [(l.name(), l.featureCount()) for l in ls])
    fs = special.files(pl, {})
    assert len(fs) == len(pl["rasters"]) and all(r.startswith("NS_raster_maps") and r.endswith(".tif") for _j, r in fs)
fr = special.layers(special.fetch("nsflood", NsProvHttp(), TRURO, {}, "/tmp"), {})[0]
assert fr.renderer().type() == "categorizedSymbol" and len(fr.renderer().categories()) == 2
print("nsprov layers OK")
