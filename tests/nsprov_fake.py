"""Fake NSGI provincial map services: feature queries by service/layer, and /export returning PNG tiles."""
import re
import urllib.parse


def ring(x0, y0, d=0.002):
    return [[x0, y0], [x0, y0 + d], [x0 + d, y0 + d], [x0 + d, y0], [x0, y0]]


def png(w, h, rgba=(255, 0, 0, 255)):
    from osgeo import gdal
    mem = gdal.GetDriverByName("MEM").Create("", w, h, 4, gdal.GDT_Byte)
    for b in range(4):
        mem.GetRasterBand(b + 1).Fill(rgba[b])
    gdal.GetDriverByName("PNG").CreateCopy("/vsimem/fake_tile.png", mem)
    f = gdal.VSIFOpenL("/vsimem/fake_tile.png", "rb")
    gdal.VSIFSeekL(f, 0, 2)
    n = gdal.VSIFTellL(f)
    gdal.VSIFSeekL(f, 0, 0)
    data = gdal.VSIFReadL(1, n, f)
    gdal.VSIFCloseL(f)
    gdal.Unlink("/vsimem/fake_tile.png")
    return data


POLY = lambda i: {"rings": [ring(-63.3 + i * 0.003, 45.35)]}
LINE = lambda i: {"paths": [[[-63.3 + i * 0.001, 45.35], [-63.29, 45.36]]]}
PT = lambda i: {"x": -63.3 + i * 0.001, "y": 45.36}

DATA = {
    ("PLAN_NSPRD", 0): (POLY, 2500, lambda i: {"PID": f"2044{i:04d}", "DXF_LAYER": "CDPIR6", "FILENAME": "mu0402", "UPDAT_DATE": "20241025"}),
    ("Civic_Address_Finder", 0): (PT, 3, lambda i: {"CIVNUM": 1451 + i, "PNTID": 267800833, "VERIFIED": "Y", "RETIRED": "N"}),
    ("Civic_Address_Finder", 5): (POLY, 2, lambda i: {"AGE": "20141020", "METHOD": "Google Earth Imagery", "FCODE": "BLDG40"}),
    ("NSCRS", 4): (PT, 2, lambda i: {"STATIONNUM": 223915 + i, "STATIONNAM": "Truro - Centennial", "STATIONTYP": "NS High Precision Network",
                                     "MONSTATDES": "Intact", "STATUSDATE": 1458777600000, "GPSDES": "Very Good"}),
    ("NSCRS", 1): (PT, 0, None), ("NSCRS", 11): (PT, 1, lambda i: {"STATIONNUM": 1, "MONSTATDES": "Intact"}),
    ("FloodDamageReduction", 0): (POLY, 3, lambda i: {"FLOOD_YEAR": ["Truro 100", "Truro 20", "Truro 100"][i]}),
    ("High_Water_Coastline", 0): (LINE, 1, lambda i: {}),
    ("Watersheds", 0): (POLY, 1, lambda i: {"RIVER": "Salmon", "PRIMARY_CO": "1DH", "HECTARES": 50000}),
    ("Watersheds", 1): (POLY, 1, lambda i: {"SEC_CODE": "1DH-6", "SEC_NAME": "Salmon R.", "Hectares": 9000}),
    ("Watersheds", 2): (POLY, 2, lambda i: {"SEC_CODE": "1DH-6", "SEC_NAME": "Salmon R.", "TERT_CODE": f"1DH-6-{'AB'[i]}", "Hectares": 1922.866}),
    ("Watersheds", 3): (POLY, 0, None),
    ("DrinkingWater", 0): (PT, 1, lambda i: {"SITE": "Agritech Park", "COMPANY": "N. S. Dept. of Agriculture", "CIVIC_DES": "90",
                                            "STREET": "Research", "STREET_TYP": "Dr", "SOURCE_TYP": "Ground Water", "PID": 2006785}),
    ("SurficialAquifers", 0): (POLY, 1, lambda i: {"AQ_ID": 75, "area_m2": 80785.2}),
    ("ArsenicRisk", 0): (POLY, 2, lambda i: {"Risk": ["High Risk", "Low Risk"][i]}),
    ("SoilType", 2): (POLY, 3, lambda i: {"SoilType": "3", "STGroup": "3", "HECTARES": 0.02}),
    ("EcologicalLand", 1): (POLY, 1, lambda i: {"ECODISTRIC": 380, "ELARPTNAME": "380 Central Lowlands", "ECOREGION": 3}),
    ("Prot_Area_Sys", 0): (POLY, 1, lambda i: {"Pro_Name": "Victoria Park", "Protect1": "Municipal Park", "Web_URL": "https://x"}),
    ("ENVWAandNR", 0): (POLY, 0, None),
    ("Geoheritage", 1): (PT, 0, None), ("Geoheritage", 3): (PT, 0, None),
    ("Geoheritage", 4): (PT, 1, lambda i: {"Site": "Joggins", "Site_type": "Natural", "Sig_txt": "International"}),
    ("Buildings", 4): (POLY, 4, lambda i: {"FEAT_CODE": "BLBD40", "FEAT_DESC": "Building polygon", "ZVALUE": 20.5}),
    ("Buildings", 2): (PT, 1, lambda i: {"FEAT_CODE": "BLSC50", "FEAT_DESC": "School", "ZVALUE": 18}),
    ("Buildings", 3): (PT, 2, lambda i: {"FEAT_CODE": "BLBD50", "FEAT_DESC": "Building point", "ZVALUE": 18}),
    ("Structures", 1): (PT, 1, lambda i: {"FEAT_CODE": "STTW50", "FEAT_DESC": "Tower", "ZVALUE": 30}),
    ("Structures", 2): (LINE, 2, lambda i: {"FEAT_CODE": "STFN10", "FEAT_DESC": "Fence", "ZVALUE": 30}),
    ("Structures", 3): (POLY, 0, None),
    ("Utilities", 1): (PT, 3, lambda i: {"FEAT_CODE": "UTPL50", "FEAT_DESC": "Power pole", "ZVALUE": 0}),
    ("Utilities", 2): (LINE, 1, lambda i: {"FEAT_CODE": "UTPW10", "FEAT_DESC": "Power line", "ZVALUE": 0}),
    ("Utilities", 3): (POLY, 1, lambda i: {"FEAT_CODE": "UTSS40", "FEAT_DESC": "Substation", "ZVALUE": 0}),
    ("Land_Cover", 3): (POLY, 2, lambda i: {"FEAT_CODE": "LCWD40", "FEAT_DESC": ["Wooded area", "Cleared"][i], "ZVALUE": 0}),
    ("Designated_Areas", 1): (POLY, 1, lambda i: {"FEAT_CODE": "DACM40", "FEAT_DESC": "Cemetery", "ZVALUE": 0}),
    ("DTM", 0): (PT, 5, lambda i: {"FEAT_CODE": "DTSE50", "FEAT_DESC": "Spot elevation", "ZVALUE": 20.0 + i}),
    ("NSRN", 6): (LINE, 1, lambda i: {"STREET": "Hwy 102", "RTE_NO": "102", "ROADC_DESC": "Expressway", "DATE_REV": "20071220"}),
    ("NSRN", 7): (LINE, 2, lambda i: {"STREET": "Alana Dr", "RTE_NO": "0", "ROADC_DESC": "Local", "TRAFF_DESC": "Two-Way"}),
    ("NSRN", 4): (LINE, 1, lambda i: {"STREET": "Bridge St", "STRUCTID": "B-12", "FEAT_DESC": "Bridge"}),
    ("NSRN", 5): (LINE, 1, lambda i: {"FEAT_DESC": "Railway"}),
}
KEYS = [("NSPRD", "PLAN_NSPRD"), ("Civic_Address_Finder", "Civic_Address_Finder"), ("NSCRS", "NSCRS"),
        ("FloodDamageReduction", "FloodDamageReduction"), ("High_Water_Coastline", "High_Water_Coastline"),
        ("Watersheds", "Watersheds"), ("DrinkingWater", "DrinkingWater"), ("SurficialAquifers", "SurficialAquifers"),
        ("ArsenicRisk", "ArsenicRisk"), ("SoilType", "SoilType"), ("EcologicalLand", "EcologicalLand"),
        ("Prot_Area_Sys", "Prot_Area_Sys"), ("ENVWAandNR", "ENVWAandNR"), ("Geoheritage", "Geoheritage"),
        ("Buildings", "Buildings"), ("Structures", "Structures"), ("Utilities", "Utilities"), ("Land_Cover", "Land_Cover"),
        ("Designated_Areas", "Designated_Areas"), ("DTM", "DTM"), ("NSRN", "NSRN")]


class NsProvHttp:
    def __init__(self):
        self.calls, self.exports = [], []

    def get_json(self, url):
        self.calls.append(url)
        path, qs = url.split("?", 1)
        q = dict(urllib.parse.parse_qsl(qs))
        m = re.search(r"/MapServer/(\d+)/query$", path)
        assert m and q["outSR"] == "4326" and q["f"] == "json", url
        lid = int(m.group(1))
        name = next(k for frag, k in KEYS if frag in path)
        geom, n, attrs = DATA.get((name, lid), (None, 0, None))
        off, cnt = int(q["resultOffset"]), int(q["resultRecordCount"])
        feats = [{"attributes": attrs(i), "geometry": geom(i)} for i in range(off, min(off + cnt, n))] if n else []
        doc = {"features": feats}
        if off + cnt < n:
            doc["exceededTransferLimit"] = True
        return doc

    def get_bytes(self, url):
        self.exports.append(url)
        q = dict(urllib.parse.parse_qsl(url.split("?", 1)[1]))
        assert url.split("?")[0].endswith("/MapServer/export") and q["bboxSR"] == "2961" and q["format"] == "png32"
        w, h = (int(v) for v in q["size"].split(","))
        return png(w, h, (0, 90, 200, 160))
