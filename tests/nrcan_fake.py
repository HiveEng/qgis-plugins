"""Fake NRCan ArcGIS responses (flood services, CanElevation point-cloud index), Esri JSON as the live services send."""
import urllib.parse

PC_BASE = "http://127.0.0.1:8766/pointclouds_nuagespoints/HC/Halifax_County_Inland_2018/"


def _ring(x0, y0, d=0.01):
    return [[x0, y0], [x0, y0 + d], [x0 + d, y0 + d], [x0 + d, y0], [x0, y0]]


class NrcanHttp:
    def __init__(self, extents=2300, tiles=3):
        self.n_ext, self.n_tiles, self.calls = extents, tiles, []

    def _feats(self, url):
        if "EGS_Flood_Product_Archive" in url:
            return [{"attributes": {"product_file_name": f"Flood_CAN_NB_StJohn_2018050{i % 9 + 1}_102507.shp",
                                    "date_utc": 1525132800000 + i * 86400000, "sensor_name": "RADARSAT-2",
                                    "confidence_level": "Moderate", "target_name": "Saint John River | Rivière Saint-Jean",
                                    "product_notes": None, "package_url": "https://data.example/pkg.zip"},
                     "geometry": {"rings": [_ring(-66.6 + i * 1e-4, 45.9)]}} for i in range(self.n_ext)]
        if "EGS_Flood_Product_Current" in url:
            return [{"attributes": {"product_file_name": "Flood_CAN_NB_StJohn_20260420.shp", "date_utc": 1776643200000,
                                    "sensor_name": "RCM", "confidence_level": "High",
                                    "target_name": "Saint John River | Rivière Saint-Jean"},
                     "geometry": {"rings": [_ring(-66.6, 45.95)]}}]
        if "historical_flood_event" in url:
            return [{"attributes": {"event_name": "Saint John River spring flood", "year": 2018,
                                    "start_date": 1524700800000, "end_date": 1526256000000, "season": "Spring",
                                    "flood_cause_description": "Snowmelt and rain", "evacuation": "Yes", "death": "0",
                                    "province_territory_description": "New Brunswick", "event_summary": "Record levels."},
                     "geometry": {"points": [[-66.64, 45.96], [-66.5, 45.9]]}},
                    {"attributes": {"event_name": "Point-only event", "year": 1973},
                     "geometry": {"x": -66.6, "y": 45.95}}]
        if "canada_flood_map_inventory" in url:
            return [{"attributes": {"study_name": "Fredericton flood risk study", "study_date": "2021",
                                    "study_status_en": "Completed", "availability_status_en_1": "Available on request",
                                    "availability_status_description_en_1": "Contact the city", "data_owner_en": "City of Fredericton",
                                    "public_link": "https://example.org/fredericton", "description_en": "Presence of mapped flood areas",
                                    "province_or_territory_description_en_1": "New Brunswick"},
                     "geometry": {"rings": [_ring(-66.7, 45.9, 0.1)]}}]
        if "lidar_point_cloud_canelevation" in url:
            return [{"attributes": {"provider": "Halifax County", "project": "Halifax_County_Inland_2018",
                                    "tile_name": f"CF1114{i}_2018_PointCloud_CGVD2013",
                                    "url": PC_BASE + f"CF1114{i}_2018_PointCloud_CGVD2013.copc.laz"},
                     "geometry": {"rings": [_ring(-63.6 + i * 0.01, 44.64)]}} for i in range(self.n_tiles)]
        raise RuntimeError("unexpected " + url)

    def get_json(self, url):
        self.calls.append(url)
        q = dict(urllib.parse.parse_qsl(url.split("?", 1)[1]))
        assert q["outSR"] == "4326" and q["where"] == "1=1" and q["f"] == "json"
        off, n = int(q["resultOffset"]), int(q["resultRecordCount"])
        feats = self._feats(url)
        doc = {"features": feats[off:off + n]}
        if off + n < len(feats):
            doc["exceededTransferLimit"] = True
        return doc
