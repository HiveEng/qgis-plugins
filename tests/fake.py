import copy, json
PC = "https://planetarycomputer.microsoft.com/api/stac/v1"

def s2_item(i, cloud):
    return {"type": "Feature", "id": f"S2B_MSIL2A_2026110{i}", "collection": "sentinel-2-l2a",
            "geometry": {"type": "Polygon", "coordinates": [[[-63.7, 44.5], [-63.4, 44.5], [-63.4, 44.8], [-63.7, 44.8], [-63.7, 44.5]]]},
            "properties": {"datetime": f"2026-11-0{i}T15:21:01.024000Z", "eo:cloud_cover": cloud, "platform": "sentinel-2b", "proj:epsg": 32620},
            "assets": {"visual": {"href": f"https://sentinel2l2a01.blob.core.windows.net/x/{i}_TCI.tif", "type": "image/tiff; application=geotiff; profile=cloud-optimized", "roles": ["data"]},
                       "B04": {"href": "https://x.blob.core.windows.net/B04.tif", "type": "image/tiff; application=geotiff", "gsd": 10},
                       "rendered_preview": {"href": "https://x/preview.png", "type": "image/png"},
                       "thumbnail": {"href": "https://x/t.tif", "type": "image/tiff", "roles": ["thumbnail"]}}}

def ls_item():
    return {"id": "LC09_L2SP_009029", "collection": "landsat-c2-l2", "geometry": None,
            "properties": {"datetime": "2026-10-31T15:00:00Z", "eo:cloud_cover": 5, "gsd": 30},
            "assets": {k: {"href": f"https://landsateuwest.blob.core.windows.net/{k}.TIF", "type": "image/tiff; application=geotiff; profile=cloud-optimized"} for k in ("red", "green", "blue", "nir08")}}

class FakeHttp:
    def __init__(self):
        self.calls = []
    def get_json(self, url):
        self.calls.append(("GET", url))
        if url.endswith("/collections"):
            return {"collections": [{"id": "sentinel-2-l2a", "title": "Sentinel-2 Level-2A", "description": "S2", "license": "proprietary",
                                     "extent": {"spatial": {"bbox": [[-180, -90, 180, 90]]}, "temporal": {"interval": [["2015-06-27T10:25:31Z", None]]}},
                                     "summaries": {"gsd": [10, 20, 60]}}],
                    "links": [{"rel": "next", "href": url + "?page=2"}]}
        if url.endswith("?page=2"):
            return {"collections": [{"id": "naip", "title": "NAIP", "description": "aerial", "extent": {}}], "links": []}
        if "/sas/v1/token/" in url:
            return {"token": "st=1&se=2&sig=abc", "msft:expiry": "2026-11-26T03:00:00Z"}
        if "celestrak" in url:
            return [{"OBJECT_NAME": "SENTINEL-2B", "NORAD_CAT_ID": 42063, "EPOCH": "2026-11-25T10:00:00", "MEAN_MOTION": 14.30818, "ECCENTRICITY": 0.0001, "INCLINATION": 98.57}]
        if "stacindex" in url:
            return [{"title": "Good API", "url": "https://good/stac/", "isApi": True, "access": "public"},
                    {"title": "Static", "url": "https://static", "isApi": False},
                    {"title": "Private", "url": "https://p", "isApi": True, "isPrivate": True}]
        if "/collections/fallback/items?" in url:
            assert "bbox=-64%2C44%2C-63%2C45" in url, url
            return {"features": [ls_item()], "links": []}
        if "page=next" in url:
            return {"features": [s2_item(3, 10)], "links": []}
        raise RuntimeError("unexpected GET " + url)
    def post_json(self, url, body):
        self.calls.append(("POST", url, copy.deepcopy(body)))
        c = body["collections"][0]
        if c == "sentinel-2-l2a":
            if body.get("token") == "n1":
                return {"features": [s2_item(2, 80)], "links": [{"rel": "next", "href": PC + "/search?page=next"}]}
            return {"features": [s2_item(1, 5)], "links": [{"rel": "next", "href": url, "method": "POST", "body": {"token": "n1"}, "merge": True}]}
        if c == "landsat-c2-l2":
            return {"features": [ls_item()], "links": []}
        raise RuntimeError("boom")
