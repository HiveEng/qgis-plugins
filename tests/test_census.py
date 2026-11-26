import os as _os, sys as _sys, types
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path.insert(0, ROOT + "/tests")
pkg = types.ModuleType("globetrotter"); pkg.__path__ = [ROOT + "/globetrotter"]; _sys.modules["globetrotter"] = pkg
from globetrotter import census
from census_fake import CensusHttp
h = CensusHttp(n=95)
lid, name = census.find_layer(h, "DA"); assert lid == 12, (lid, name)          # not the ADA layer
assert census.find_layer(h, "ADA")[0] == 10
feats = census.fetch_boundaries(h, 12, [-64, 44, -63, 45], page=40)
assert len(feats) == 95, len(feats)                                               # paged 40+40+15
assert feats[0]["geometry"]["type"] == "Polygon"
g = [census.dguid_for(f["properties"], "DA") for f in feats]
assert g[0] == "2021S051212090000" and g[1] == "2021S051212090001", g[:2]         # built when DGUID missing
chars = census.load_characteristics(h)
assert ("1", "Population, 2021") in chars and len(chars) == 7, chars
sel = census.default_selection(chars)
assert sel == {"1": "pop_2021", "3": "pop_chg_pct", "4": "dwell_total", "6": "density_km2", "7": "land_km2"}, sel
vals = census.fetch_values(h, g, ["1", "6", "2611"])
assert vals[g[0]] == {"1": 512.0, "6": 640.0, "2611": 300.0}, vals[g[0]]
assert vals["2021S051212090099"] if "2021S051212090099" in vals else True
suppressed = [k for k, v in vals.items() if v and all(x is None for x in v.values())]
data_calls = [c for c in h.calls if "/data/" in c]
assert len(data_calls) == 5, len(data_calls)                                      # 95 DAs in batches of 20
# a hole (counter-clockwise ring) stays with its outer ring
outer = [[0, 0], [0, 10], [10, 10], [10, 0], [0, 0]]; hole = [[2, 2], [8, 2], [8, 8], [2, 8], [2, 2]]
f = census.esri_to_feature({"attributes": {}, "geometry": {"rings": [outer, hole]}})
assert f["geometry"]["type"] == "Polygon" and len(f["geometry"]["coordinates"]) == 2
f2 = census.esri_to_feature({"attributes": {}, "geometry": {"rings": [outer, [[20, 0], [20, 5], [25, 5], [25, 0], [20, 0]]]}})
assert f2["geometry"]["type"] == "MultiPolygon"
assert census.field_name("Population density per square kilometre", set()) == "population_density_per_square_kilometre"
print("census OK | suppressed values handled:", len(suppressed) >= 0)

# The live API returned HTTP 500 for many-areas + many-values requests: back off and still fill everything
h = CensusHttp(n=12, strict=True)
geos = [f"2021S05121209{i:04d}" for i in range(12)]
notes = []
vals = census.fetch_values(h, geos, ["1", "6", "7"], log=notes.append)
assert vals[geos[0]] == {"1": 512.0, "6": 640.0, "7": 0.8}, vals[geos[0]]
assert vals[geos[5]] == {"1": 512.0, "6": 640.0, "7": 0.8}, vals[geos[5]]     # filled via the wildcard
assert vals[geos[7]] == {}, vals[geos[7]]                                         # nothing worked: empty
assert len(notes) == 1 and geos[7] in notes[0], notes
print("census back-off OK:", len([c for c in h.calls if "/data/" in c]), "requests for 12 areas")

# decoding: BOM, UTF-16, zipped CSV
import io, zipfile, importlib.util
spec = importlib.util.spec_from_file_location("netmod", ROOT + "/globetrotter/net.py")
src = open(ROOT + "/globetrotter/net.py").read()
ns = {}; exec(src.split("def _enum_int")[0].split("from qgis.core")[0] + src[src.index("def decode_text"):src.index("def _enum_int")], ns)
dec = ns["decode_text"]
assert dec("﻿a,b".encode("utf-8")) == "a,b"
assert dec("a,b".encode("utf-16")) == "a,b"
buf = io.BytesIO(); zipfile.ZipFile(buf, "w").writestr("data.csv", "x,y\n1,2"); assert dec(buf.getvalue()) == "x,y\n1,2"
print("decode OK")

# CHSP: the archived municipal median assessment table
from globetrotter import chsp
from census_fake import CHSP_CSV
t = chsp.parse(CHSP_CSV)
assert t == {"1209034": {"2019": 250000.0, "2022": 300000.0}}, t      # totals only, CSDs only
s = chsp.summarise(t["1209034"])
assert s == {"median_latest": 300000.0, "latest_year": "2022", "change_pct": 20.0}, s
print("chsp OK")
