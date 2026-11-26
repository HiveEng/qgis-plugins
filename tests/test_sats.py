import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path.insert(0, ROOT + '/tests')
import sys, types
pkg = types.ModuleType("globetrotter"); pkg.__path__ = [ROOT + "/globetrotter"]; sys.modules["globetrotter"] = pkg
from globetrotter import satellites as S
gp = {"OBJECT_NAME": "SENTINEL-2A", "NORAD_CAT_ID": 40697, "EPOCH": "2026-11-25T10:00:00.000", "MEAN_MOTION": 14.30818, "ECCENTRICITY": 0.0001, "INCLINATION": 98.57}
o = S.orbit_from_gp(gp); print({k: round(v, 1) if isinstance(v, float) else v for k, v in o.items()})
assert 780 < o["alt_km"] < 800 and 26000 < o["speed_kmh"] < 28000
rcm = S.orbit_from_gp({"MEAN_MOTION": 14.92, "ECCENTRICITY": 0.0001, "INCLINATION": 97.74})
print("RCM alt", round(rcm["alt_km"]), "km speed", round(rcm["speed_kmh"]), "km/h (CSA says 600 km, 27,200 km/h)")
cases = [("sentinel-2b", "sentinel-2-l2a", "S2B_x"), ("landsat-8", "landsat-c2-l2", "LC08_x"), (None, "landsat-c2-l2", "LC09_L2SP"),
         ("LANDSAT_9", None, None), (None, "naip", "x"), (None, "hrdem-lidar", "x"), (None, "HLSS30_2.0", "HLS.S30"),
         ("RCM-2", "rcm-ard", None), ("sentinel-1a", "sentinel-1-grd", None), (None, "cop-dem-glo-30", None), (None, "landcover", None)]
for c in cases: print(c, "->", S.lookup(*c))
for sid in S.SATELLITES: S.html_card(sid); S.html_card(sid, [o])
print("cards OK")
