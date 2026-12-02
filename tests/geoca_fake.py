"""Fake municipal ArcGIS layers, ArcGIS Online search, GEO.ca ArcGIS services and ECCC OGC API."""
import json
import urllib.parse


def ring(x0, y0, d=0.01):
    return [[x0, y0], [x0, y0 + d], [x0 + d, y0 + d], [x0 + d, y0], [x0, y0]]


class GeoHttp:
    def __init__(self, hrm_permits=2300):
        self.n_hrm, self.calls = hrm_permits, []

    # ---------------------------------------------------------------- ArcGIS layers
    def _feats(self, url):
        if "ActivePermits" in url:
            return [{"attributes": {"PID_1": 54106 + i, "Street_Address": f"{i} Suffield Court", "ActivePermit": "Yes",
                                    "PermitCategory": "Building - Residential", "PermitType": "Deck", "ProjectType": "Deck",
                                    "PermitNumber": f"DP26-{100 + i}", "Permits": "https://app.laserfiche.ca/x", "Shape__Area": 1},
                     "geometry": {"rings": [ring(-65.95 + i * 0.001, 45.45)]}} for i in range(4)]
        if "ZoningMapPublic" in url:
            return [{"attributes": {"PID": 1, "Street_Address": "50 Leighfield Drive", "Zone": z, "Zone_Description": d,
                                    "Future_Land_Use": "Rural"}, "geometry": {"rings": [ring(-65.95, 45.44 + i * 0.01)]}}
                    for i, (z, d) in enumerate([("RU", "Rural"), ("R1", "Single Family"), ("RU", "Rural")])]
        if "PPLC_Permits_Geolocated" in url:
            out = []
            for i in range(self.n_hrm):
                old = i % 2 == 0
                out.append({"attributes": {"PERMIT_NUMBER": f"BPRES-2024-{i}", "PERMIT_NAME": "Residential Building Permit",
                                           "WORK_TYPE": "Renovation", "WORK_DESCRIPTION": "Deck", "PRIMARY_WORK_SCOPE": "Renovation",
                                           "PERMIT_STATUS": "Completed" if old else "Issued",
                                           "DATE_OF_SUBMISSION": 1420070400000 if old else 1767225600000,
                                           "COMPLETED_DATE": 1420070400000 if old else None, "CIVIC_NUMBER": "18",
                                           "STREET_NAME": "HARDMAN LANE", "COMMUNITY": "WINDSOR JUNCTION",
                                           "ESTIMATED_PROJECT_VALUE": 5000, "TOTAL_END_RESIDENTIAL_UNITS": "1",
                                           "PID": "40123456", "TYPE_OF_STRUCTURE": "Dwelling"},
                            "geometry": {"x": -63.6 + i * 1e-5, "y": 44.65}})
            return out
        if "ZoningBoundaries" in url:
            return [{"attributes": {"ZONE": "MRR-1", "DESCRIPTION": "Mixed Rural Residential", "BYLAW_ID": 20},
                     "geometry": {"rings": [ring(-63.6, 44.64)]}}]
        if "Building_Permits" in url:  # Saint John, duplicated rows like the live layer
            a = {"GISSDE_GISDATA_BLPTB_BPPYER": "26", "GISSDE_GISDATA_BLPTB_BPPCNB": 123,
                 "GISSDE_GISDATA_BLPTB_BPATYP": "B100", "GISSDE_GISDATA_BLPTB_BPASTS": "AP",
                 "GISSDE_GISDATA_BLPTB_BPADAT": 260220, "GISSDE_GISDATA_BLPTB_BPPISD": 260303,
                 "GISSDE_GISDATA_BLPTB_BPAPDS": "Phase 1 - install vinyl siding", "GISSDE_GISDATA_BLPTB_BPEVAL": 6000,
                 "GISSDE_GISDATA_Emergency_Civic_Addresses_ENCIVSTNAM": "12 KING ST", "GISSDE_GISDATA_BLPTB_BPAEBY": "PH1623"}
            return [{"attributes": a, "geometry": {"x": -66.06, "y": 45.27}}] * 2
        if "/Zoning/FeatureServer/0" in url and "DLk7" in url:
            return [{"attributes": {"ZoningCode": "CBP", "Description": "Business Park", "Link": "https://saintjohn.ca/z"},
                     "geometry": {"rings": [ring(-66.06, 45.26)]}}]
        if "Rothesay_Zoning" in url:
            return [{"attributes": {"FID": 1, "Code": "HC", "Zone": "Highway Commercial"},
                     "geometry": {"rings": [ring(-65.99, 45.38)]}}]
        if "found.example" in url:  # discovered (unverified) layer
            return [{"attributes": {"Permit_No": "X-1", "Permit_Type": "Building", "Status": "Issued",
                                    "Issued_Date": 1767225600000, "Civic_Address": "1 Main St", "Est_Value": "12,000"},
                     "geometry": {"x": -62.5, "y": 45.6}}]
        # GEO.ca
        if "gsc_surficial_geology_en/MapServer/3" in url:
            return [{"attributes": {"geology": "Till", "description_en": "Till blanket", "label": "Tb"},
                     "geometry": {"rings": [ring(-63.3, 45.35, 0.5)]}}]
        if "gsc_surficial_geology_en/MapServer/0" in url:
            return []
        if "gsc_bedrock_geology_en/MapServer/1" in url:
            return [{"attributes": {"UNIT": "Windsor Group", "RXTP": "sedimentary", "ERA": "Paleozoic", "PERIOD": "Carboniferous"},
                     "geometry": {"rings": [ring(-63.3, 45.35, 0.5)]}}]
        if "chn_en/MapServer/5" in url:
            return [{"attributes": {"feature_type_en": "Watercourse", "permanency": "Permanent", "feature_id": f"f{i}"},
                     "geometry": {"paths": [[[-63.3 + i * 1e-3, 45.35], [-63.29, 45.36]]]}} for i in range(5)]
        if "chn_en/MapServer/12" in url:
            return [{"attributes": {"feature_type_en": "Lake", "name_en": "Lake X", "area_sq_km": 0.5},
                     "geometry": {"rings": [ring(-63.28, 45.35)]}}]
        if "chn_en/MapServer/11" in url:
            return [{"attributes": {"feature_id": "c1", "area_sq_km": 3.2}, "geometry": {"rings": [ring(-63.3, 45.34, 0.05)]}}]
        if "CPCAD" in url:
            return [{"attributes": {"NAME_E": "Victoria Park", "TYPE_E": "Municipal Park", "O_AREA_HA": 12.5},
                     "geometry": {"rings": [ring(-63.27, 45.36)]}}]
        if "CriticalHabitat/MapServer/3" in url:
            return [{"attributes": {"CommName_E": "Wood Turtle", "SciName": "Glyptemys insculpta", "SARA_Status": "Threatened"},
                     "geometry": {"rings": [ring(-63.25, 45.36)]}}]
        if "CriticalHabitat/MapServer/1" in url:
            return []
        if "NPRI/MapServer/0" in url:
            return [{"attributes": {"FacilityName": "Truro plant", "CompanyName": "Acme", "ReportYear": 2025},
                     "geometry": {"x": -63.27, "y": 45.37}}]
        raise RuntimeError("unexpected " + url)

    def _layer_info(self, url):
        if "found.example" in url:
            return {"geometryType": "esriGeometryPoint", "fields": [
                {"name": n, "alias": n, "type": t} for n, t in [("OBJECTID", "esriFieldTypeOID"),
                ("Permit_No", "esriFieldTypeString"), ("Permit_Type", "esriFieldTypeString"), ("Status", "esriFieldTypeString"),
                ("Issued_Date", "esriFieldTypeDate"), ("Civic_Address", "esriFieldTypeString"), ("Est_Value", "esriFieldTypeString")]]}
        return {}

    def get_json(self, url):
        self.calls.append(url)
        if url.startswith("https://www.arcgis.com/sharing/rest/search"):
            q = dict(urllib.parse.parse_qsl(url.split("?", 1)[1]))
            if "permit" in q["q"]:
                return {"results": [
                    {"title": "Building Permits", "owner": "townx", "url": "https://found.example/arcgis/rest/services/P/FeatureServer",
                     "extent": [[-62.6, 45.5], [-62.4, 45.7]]},
                    {"title": "Nationwide permits", "owner": "big", "url": "https://nation.example/FeatureServer",
                     "extent": [[-140, 42], [-52, 70]]},
                    {"title": "Burning Permits", "owner": "townx", "url": "https://burn.example/FeatureServer",
                     "extent": [[-62.6, 45.5], [-62.4, 45.7]]}]}
            return {"results": []}
        if "NPRI/MapServer?f=json" in url:
            return {"layers": [{"id": 0, "name": "Location of 2025 NPRI facilities"}, {"id": 1, "name": "Reported releases"}]}
        if url.endswith("/FeatureServer?f=json") and "found.example" in url:
            return {"layers": [{"id": 0, "name": "Permits", "geometryType": "esriGeometryPoint"}]}
        if url.endswith("?f=json"):
            return self._layer_info(url)
        if "api.weather.gc.ca" in url:
            return self._ogc(url)
        q = dict(urllib.parse.parse_qsl(url.split("?", 1)[1]))
        assert q["outSR"] == "4326" and q["f"] == "json", url
        off, n = int(q["resultOffset"]), int(q["resultRecordCount"])
        feats = self._feats(url)
        doc = {"features": feats[off:off + n]}
        if off + n < len(feats):
            doc["exceededTransferLimit"] = True
        return doc

    def _ogc(self, url):
        q = dict(urllib.parse.parse_qsl(url.split("?", 1)[1]))
        off, lim = int(q["offset"]), int(q["limit"])
        if "hydrometric-stations" in url:
            feats = [{"geometry": {"type": "Point", "coordinates": [-63.3 + i * 0.01, 45.36]},
                      "properties": {"STATION_NUMBER": f"01DG00{i}", "STATION_NAME": f"SALMON RIVER {i}",
                                     "STATUS_EN": "Active" if i < 2 else "Discontinued", "REAL_TIME": 1 if i == 0 else 0,
                                     "DRAINAGE_AREA_GROSS": 100.0 * (i + 1), "VERTICAL_DATUM": "ASSUMED DATUM"}}
                     for i in range(3)]
        elif "hydrometric-annual-peaks" in url:
            sid = q["STATION_NUMBER"]
            feats = [] if sid.endswith("2") else [
                {"geometry": None, "properties": {"STATION_NUMBER": sid, "DATE": f"{2000 + y}-04-0{1 + y % 8}T06:00",
                                                  "DATA_TYPE_EN": t, "PEAK_CODE_EN": code, "PEAK": v * (1 + y / 10)}}
                for y in range(5) for t, code, v in [("Discharge", "Maximum", 50.0), ("Discharge", "Minimum", 1.0),
                                                     ("Water Level", "Maximum", 2.0)]]
        elif "climate-stations" in url:
            feats = [{"geometry": {"type": "Point", "coordinates": [-63.28, 45.37]},
                      "properties": {"STN_ID": 6500 + i, "CLIMATE_IDENTIFIER": f"820551{i}", "STATION_NAME": "TRURO",
                                     "ELEVATION": 40, "FIRST_DATE": "1873-01-01 00:00:00", "LAST_DATE": f"{2026 - i * 20}-11-30",
                                     "DLY_FIRST_DATE": "1873-01-01", "DLY_LAST_DATE": "2026-11-30",
                                     "HAS_NORMALS_DATA": "Y" if i == 0 else "N", "ENG_STN_OPERATOR_NAME": "ECCC"}}
                     for i in range(2)]
        else:
            raise RuntimeError("unexpected " + url)
        page = feats[off:off + lim]
        return {"type": "FeatureCollection", "features": page, "numberMatched": len(feats), "numberReturned": len(page)}
