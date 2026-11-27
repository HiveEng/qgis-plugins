"""Fake NSGI ArcGIS responses (water theme GeoJSON, lidar index Esri JSON) shaped like the live services."""
import urllib.parse


def _ring(x0, y0, d=0.002):
    return [[x0, y0], [x0, y0 + d], [x0 + d, y0 + d], [x0 + d, y0], [x0, y0]]


class NsgiHttp:
    def __init__(self, wet_lines=2500):
        self.n_lines, self.calls = wet_lines, []

    def _water(self, lid, off, n):
        if lid == 4:
            total = self.n_lines
            mk = lambda i: {"type": "LineString", "coordinates": [[-63.6 + i * 1e-5, 44.65], [-63.59 + i * 1e-5, 44.66]]}
            props = lambda i: {"OBJECTID": i, "FEAT_CODE": "WARV50", "FEAT_DESC": "River - Single Line",
                               "RIVNAME_1": "Sackville River" if i % 2 else None, "RIVNAME_2": None,
                               "ZVALUE": 12.5, "FID": i, "SHAPE_Length": 140.123}
        elif lid == 8:
            total = 3
            mk = lambda i: {"type": "Polygon", "coordinates": [_ring(-63.6 + i * 0.01, 44.65)]}
            props = lambda i: {"OBJECTID": i, "FEAT_CODE": "WALK60", "FEAT_DESC": "Lake Water polygon",
                               "ZVALUE": 30.0, "FID": i, "SHAPE_Length": 800, "SHAPE_Area": 40000.0}
        elif lid == 1:
            total = 2
            mk = lambda i: {"type": "Point", "coordinates": [-63.6, 44.65 + i * 0.001]}
            props = lambda i: {"OBJECTID": i, "FEAT_CODE": "WARK10", "FEAT_DESC": "Rocks in water point",
                               "ZVALUE": 0.0, "FID": i}
        else:
            total, mk, props = 0, None, None
        feats = [{"type": "Feature", "geometry": mk(i), "properties": props(i)} for i in range(off, min(off + n, total))]
        doc = {"type": "FeatureCollection", "features": feats}
        if off + n < total:
            doc["exceededTransferLimit"] = True  # ArcGIS puts it at the top level (and sometimes in properties)
        return doc

    def _lidar(self, lid, off, n):
        if lid == 0:
            feats = [{"attributes": {"PROJNUMB": 201415, "PROJNAME": "Halifax_Harbor", "YEARDATE": "2014",
                                     "ACQSTART": 1415232000000, "ACQEND": 1415577600000, "SENSORMAKE": "REIGL Q680i",
                                     "VERDATM": "CGVD28", "PULSDENSRQ": "1.0"}, "geometry": {"rings": [_ring(-63.7, 44.6, 0.2)]}}]
        elif lid == 2:
            feats = [{"attributes": {"LIDAR_Tiles.TILENUMB": f"45{i}_4945", "LIDAR_Tiles_Products.PROJNUMB": 201415,
                                     "LIDAR_Tiles_Products.PRODNAME": f"45{i}_4945_201415.laz",
                                     "LIDAR_Tiles_Products.PRODTYPE": "LAZ", "LIDAR_Projects.YEARDATE": "2014",
                                     "LIDAR_Tiles_Products.LAZ_GB": 0.002},
                      "geometry": {"rings": [_ring(-63.6 + i * 0.013, 44.64, 0.013)]}} for i in range(3)]
        elif lid == 3:
            feats = [{"attributes": {"MapSheets_10K.SHEETNUMB": "1044650063500", "LIDAR_Derived_Products.PROJNUMB": 201415,
                                     "LIDAR_Derived_Products.PRODTYPE": t,
                                     "LIDAR_Derived_Products.PRODNAME": f"1044650063500_201415_{t}.tif",
                                     "LIDAR_Derived_Products.PRODRESLTN": "1", "LIDAR_Projects.YEARDATE": "2014",
                                     "LIDAR_Projects.VERDATM": "CGVD2013"},
                      "geometry": {"rings": [_ring(-63.62, 44.62, 0.1)]}} for t in ("DEM", "DSM", "HILL", "INT")]
        else:
            feats = []
        return {"features": feats[off:off + n]}

    def get_json(self, url):
        self.calls.append(url)
        path, qs = url.split("?", 1)
        q = dict(urllib.parse.parse_qsl(qs))
        lid = int(path.rstrip("/").split("/")[-2])
        off, n = int(q["resultOffset"]), int(q["resultRecordCount"])
        assert q["outSR"] == "4326" and q["inSR"] == "4326"
        if "NSTDB_10k_Water" in url:
            assert q["f"] == "geojson"
            return self._water(lid, off, n)
        if "ELEV_LIDAR_ELEVATION" in url:
            return self._lidar(lid, off, n)
        raise RuntimeError("unexpected " + url)
