import os as _os, sys as _sys, types
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path.insert(0, ROOT + "/tests")
pkg = types.ModuleType("globetrotter"); pkg.__path__ = [ROOT + "/globetrotter"]; _sys.modules["globetrotter"] = pkg
from globetrotter import nrcan
from nrcan_fake import NrcanHttp

BBOX = [-66.8, 45.8, -66.4, 46.1]
h = NrcanHttp(extents=2300)
parts = nrcan.fetch_flood(h, BBOX)
assert list(parts) == ["extents", "events", "maps"], list(parts)
assert len(parts["extents"]) == 2301, len(parts["extents"])   # archive paged 2000 + 300, plus current year
assert len([c for c in h.calls if "Archive" in c]) == 2
top = parts["extents"][0]["values"]
assert top["period"] == "current year" and top["flood_date"] == "2026-04-20" and top["river_or_area"] == "Saint John River", top
ev = parts["events"]
assert ev[0]["values"]["event_name"] == "Saint John River spring flood" and ev[0]["values"]["start_date"] == "2018-04-26"
assert ev[0]["geometry"]["type"] == "MultiPoint" and len(ev[0]["geometry"]["coordinates"]) == 2
assert ev[1]["geometry"]["coordinates"] == [[-66.6, 45.95]] and ev[1]["values"]["year"] == "1973"
m = parts["maps"][0]["values"]
assert m["owner"] == "City of Fredericton" and m["availability"] == "Available on request" and m["link"].startswith("https://")
s = nrcan.flood_summary(parts)
assert s == "NRCan flood data · 2301 mapped flood extents (2018–2026), 2 historical events, 1 flood hazard map on record (NFHDL)", s
only = nrcan.fetch_flood(NrcanHttp(5), BBOX, wanted=["maps"])
assert list(only) == ["maps"]
tiles = nrcan.fetch_pointclouds(NrcanHttp(tiles=3), [-63.62, 44.63, -63.55, 44.67])
assert len(tiles) == 3 and tiles[0]["values"]["file_name"] == "CF11140_2018_PointCloud_CGVD2013.copc.laz", tiles[0]
assert nrcan.pointcloud_summary(tiles) == "Lidar point clouds (CanElevation) · 3 tiles from 1 project"
print("nrcan fetch OK")

try:
    from qgis.core import QgsApplication
except ImportError:
    raise SystemExit(0)
app = QgsApplication([], False); app.initQgis()
from globetrotter import special
from globetrotter.categories import SPECIAL
assert SPECIAL["nrcanflood"][0] == "water" and "NFHDL" in SPECIAL["nrcanflood"][1] and SPECIAL["nrcanpc"][0] == "elevation"
assert special.applies("nrcanflood", BBOX)[0] and not special.applies("nrcanpc", [2.2, 48.8, 2.4, 48.9])[0]
p = special.fetch("nrcanflood", NrcanHttp(50), BBOX, {}, "/tmp")
ls = special.layers(p, {})
assert [l.featureCount() for l in ls] == [51, 2, 1] and all(l.isValid() for l in ls), [l.featureCount() for l in ls]
assert ls[1].geometryType() == 0 or "Point" in str(ls[1].geometryType())
pc = special.fetch("nrcanpc", NrcanHttp(tiles=3), [-63.62, 44.63, -63.55, 44.67], {}, "/tmp")
pl = special.layers(pc, {})
assert len(pl) == 1 and pl[0].featureCount() == 3
fl = special.files(pc, {})
assert len(fl) == 3 and fl[0][1] == _os.path.join("Point_clouds", "Halifax_County_Inland_2018", "CF11140_2018_PointCloud_CGVD2013.copc.laz")
assert special.files(pc, {"download_files": False}) == []
assert special.files(p, {}) == []
print("nrcan layers OK")
