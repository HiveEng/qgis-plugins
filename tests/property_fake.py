"""Fake GeoNB (ArcGIS) and datazONE (Socrata) responses shaped like the live services."""
import urllib.parse


def nb_feature(i):
    x0, y0 = -66.05 + i * 0.001, 45.27
    ring = [[x0, y0], [x0, y0 + 0.0005], [x0 + 0.0008, y0 + 0.0005], [x0 + 0.0008, y0], [x0, y0]]
    return {"attributes": {"OBJECTID": i, "Pan": f"0{1000000 + i}", "Location": f"{10 + i} MAIN ST SAINT JOHN",
                           "Descript": "SINGLE FAMILY", "TA_Code": "0100", "TA_Desc": "SAINT JOHN",
                           "Assess_Yr": "2026", "Trans_Date": "2019-05-14" if i % 3 else "",
                           "Sale_Val": 189000 + i if i % 3 else 0, "Assess_Val": f"{200000 + i * 1000}",
                           "Tax_Levy": f"{3000 + i}.00", "Tax_Levy_Prev": "2900.00", "Pan_Int": 1000000 + i,
                           "Shape_Area": 400.0, "Shape_Length": 80.0},
            "geometry": {"rings": [ring]}}


def ns_rows(n, years=("2022", "2023", "2024", "2025", "2026")):
    rows = []
    for i in range(n):
        for k, y in enumerate(years):
            rows.append({"aan": f"{10000000 + i}", "tax_year": y, "assessed_value": str(250000 + k * 10000 + i),
                         "taxable_assessed_value": str(240000 + k * 5000), "address_num": str(100 + i),
                         "address_street": "BARRINGTON", "address_suffix": "ST", "address_city": "HALIFAX",
                         "municipal_unit": "HALIFAX REGIONAL MUNICIPALITY",
                         "location": {"latitude": str(44.645 + i * 0.0001), "longitude": str(-63.575 + i * 0.0001)},
                         "x_coord": str(-63.575 + i * 0.0001), "y_coord": str(44.645 + i * 0.0001)})
    return rows


class PropertyHttp:
    def __init__(self, nb=4500, ns=30, within_box_works=True):
        self.nb, self.ns_n, self.wb, self.calls = nb, ns, within_box_works, []
        self._ns = ns_rows(ns) + [dict(r, aan="99999999", location={"latitude": "46.2", "longitude": "-60.3"},
                                       x_coord="-60.3", y_coord="46.2") for r in ns_rows(1)]  # outside the box

    def get_json(self, url):
        self.calls.append(url)
        q = dict(urllib.parse.parse_qsl(url.split("?", 1)[1]))
        if "GeoNB_SNB_Pan" in url:
            off, n = int(q["resultOffset"]), int(q["resultRecordCount"])
            feats = [nb_feature(i) for i in range(off, min(off + n, self.nb))]
            return {"features": feats, "exceededTransferLimit": off + n < self.nb}
        if "thedatazone" in url:
            if "within_box" in q["$where"] and not self.wb:
                return {"error": True, "message": "function within_box not supported on this column"}
            off, lim = int(q["$offset"]), int(q["$limit"])
            box = [r for r in self._ns if r["aan"] != "99999999"] if "within_box" in q["$where"] else self._ns
            return box[off:off + lim]
        raise RuntimeError("unexpected " + url)
