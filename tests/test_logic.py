import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path.insert(0, ROOT + '/tests')
import sys, os, tempfile, time
sys.path.insert(0, ROOT); sys.path.insert(0, ROOT + "/tests")
import importlib.util
# import stac + sources without the qgis-dependent package __init__ side effects
import types
pkg = types.ModuleType("globetrotter"); pkg.__path__ = [ROOT + "/globetrotter"]; sys.modules["globetrotter"] = pkg
from globetrotter import stac, sources
from fake import FakeHttp, PC

h = FakeHttp()
cols = stac.list_collections(h, PC)
assert [c["id"] for c in cols] == ["naip", "sentinel-2-l2a"], cols
s2 = [c for c in cols if c["id"] == "sentinel-2-l2a"][0]
assert s2["gsd"] == 10 and s2["start"] == "2015-06-27" and s2["end"] == "", s2

items, errs = stac.search(h, PC, ["sentinel-2-l2a", "landsat-c2-l2", "fallback"], [-64, 44, -63, 45],
                          "2026-01-01T00:00:00Z/2026-12-31T23:59:59Z", 100, max_cloud=30)
ids = [i["id"] for i in items]
assert ids == ["S2B_MSIL2A_20261101", "S2B_MSIL2A_20261103", "LC09_L2SP_009029", "LC09_L2SP_009029"], ids   # cloud 80 dropped
assert not errs, errs
post2 = [c for c in h.calls if c[0] == "POST"][1]
assert post2[2]["token"] == "n1" and post2[2]["bbox"] == [-64, 44, -63, 45], post2  # merged body kept bbox

a = stac.raster_assets(items[0]); assert a[0] == "visual" and "rendered_preview" not in a and "thumbnail" not in a, a
a = stac.raster_assets(items[2]); assert a[0] == stac.RGB_PSEUDO and stac.rgb_keys(items[2]) == ("red", "green", "blue"), a
r = stac.item_row(items[2]); assert r["gsd"] == 30 and r["datetime"] == "2026-10-31 15:00:00", r
r = stac.item_row(items[0]); assert r["gsd"] == 10 and r["epsg"] == 32620, r   # gsd from asset

sg = stac.Signer(h); cat = {"sign": "planetary_computer"}
u = sg.sign(items[0]["assets"]["visual"]["href"], "sentinel-2-l2a", cat)
assert u.endswith("?st=1&se=2&sig=abc"), u
n_tok = sum(1 for c in h.calls if "sas" in c[1]); sg.sign("https://a.blob.core.windows.net/b.tif", "sentinel-2-l2a", cat)
assert sum(1 for c in h.calls if "sas" in c[1]) == n_tok  # cached
assert sg.sign("https://e84.s3/x.tif", "c", {}) == "https://e84.s3/x.tif"
assert stac.normalise_href("s3://bucket/a/b.tif") == "https://bucket.s3.amazonaws.com/a/b.tif"

d = stac.discover_catalogs(h); assert [c["url"] for c in d] == ["https://good/stac"], d

p = os.path.join(tempfile.mkdtemp(), "s", "sources.json")
st = sources.SourceStore(p)
assert len(st.stale()) == len(stac.DEFAULT_CATALOGS) == 6
errs = st.refresh(h, [PC])
assert not errs and os.path.exists(p) and len(st.collections(PC)) == 2
assert st.stale(PC) == []
assert st.stale(PC, now=time.time() + 8 * 86400) == [PC]
st2 = sources.SourceStore(p); assert len(st2.collections(PC)) == 2
st2.add_catalog("X", "https://x/stac/"); assert st2.catalog("https://x/stac")
st2.remove_catalog("https://x/stac"); assert not st2.catalog("https://x/stac")
# new-collection detection
st2.data["collections"][PC] = [c for c in st2.collections(PC) if c["id"] != "naip"]
st2.refresh(h, [PC]); assert [c["id"] for c in st2.collections(PC) if c["new"]] == ["naip"]
print("logic OK")
