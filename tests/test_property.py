import os as _os, sys as _sys, types
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path.insert(0, ROOT + "/tests")
pkg = types.ModuleType("globetrotter"); pkg.__path__ = [ROOT + "/globetrotter"]; _sys.modules["globetrotter"] = pkg
from globetrotter import property as P
from property_fake import PropertyHttp
assert P.provinces_for([-66.1, 45.2, -66.0, 45.3]) == ["NB"]
assert P.provinces_for([-63.6, 44.6, -63.5, 44.7]) == ["NS"]
assert P.provinces_for([-64.5, 45.7, -64.0, 46.0]) == ["NB", "NS"]       # Amherst / Sackville border
assert P.provinces_for([-79.5, 43.6, -79.3, 43.7]) == []
assert P.money("$123,400.50") == 123400.5 and P.money("") is None and P.money(0) == 0.0
assert P.iso_date("20190514") == "2019-05-14" and P.iso_date(1557792000000) == "2019-05-14"
h = PropertyHttp(nb=4500)
nb = P.fetch_nb(h, [-66.1, 45.2, -66.0, 45.3])
assert len(nb) == 4500 and len([c for c in h.calls if "GeoNB" in c]) == 3, len(nb)  # 2000 + 2000 + 500
v = nb[1]["values"]
assert v["assessed_value"] == 201000 and v["value_per_m2"] == 502.5 and v["last_sale_price"] == 189001
assert v["last_sale_date"] == "2019-05-14" and v["tax_change_pct"] == round((3001 - 2900) / 2900 * 100, 2)
assert nb[0]["values"]["last_sale_price"] is None and nb[0]["values"]["last_sale_date"] is None   # no sale
ns = P.fetch_ns(PropertyHttp(ns=30), [-63.6, 44.6, -63.5, 44.7])
assert len(ns) == 30, len(ns)
r = ns[0]
assert r["latest_year"] == "2026" and r["first_year"] == "2022" and r["assessed_value"] == 290000
assert r["change_pct"] == 16.0 and r["change_per_year_pct"] == 4.0 and r["taxable_value"] == 260000, r
assert r["address"] == "100 BARRINGTON ST" and len(r["years"]) == 5
h2 = PropertyHttp(ns=30, within_box_works=False)
ns2 = P.fetch_ns(h2, [-63.6, 44.6, -63.5, 44.7])
assert len(ns2) == 30, len(ns2)   # fallback query, and the outside-the-box account is dropped locally
print("property OK")
