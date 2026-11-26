"""The eight categories every GlobeTrotter source belongs to, and the non-STAC ("special") sources."""
from .stac import dataset_type

CATEGORIES = [
    ("imagery", "Aerial & satellite imagery"),
    ("elevation", "Elevation & terrain"),
    ("radar", "Radar & ground movement"),
    ("water", "Water & flooding"),
    ("landcover", "Land cover & environment"),
    ("climate", "Climate & weather"),
    ("people", "People & communities"),
    ("property", "Property & real estate"),
]
LABEL = dict(CATEGORIES)

_TYPE_TO_CAT = {
    "Optical imagery": "imagery", "Aerial photo": "imagery",
    "Elevation": "elevation", "Lidar points": "elevation",
    "Radar": "radar", "Ground movement": "radar",
    "Water": "water", "Land cover": "landcover", "Thermal / climate": "climate",
}

# Words the Sources tab search box matches for each non-STAC source.
KEYWORDS = {"census": "census population density dwellings income statcan statistics canada",
            "chsp": "property assessment median value municipality housing chsp statcan statistics canada",
            "nb": "property assessment parcel sale tax new brunswick geonb",
            "ns": "property assessment history nova scotia pvsc datazone"}

# Sources that aren't STAC catalogs. key -> (category, name, publisher, coverage, unit)
SPECIAL = {
    "census": ("people", "Census 2021 – Census Profile", "Statistics Canada", "2021 · Canada", "areas"),
    "chsp": ("people", "Median assessed value by municipality (CHSP)", "Statistics Canada",
             "2019–2022 · archived table", "municipal"),
    "nb": ("property", "NB assessment parcels – value, last sale, tax", "GeoNB (Service New Brunswick)",
           "current · NB", "parcel"),
    "ns": ("property", "NS assessment history – 5 years", "PVSC datazONE", "last 5 tax years · NS", "account"),
}


def collection_category(col):
    """Category for a STAC collection summary (id, title, keywords)."""
    t = dataset_type({"collection": col.get("id"), "properties": {}}, col)
    return _TYPE_TO_CAT.get(t, "landcover")


def item_category(item, col=None):
    if col:
        return collection_category(col)
    return _TYPE_TO_CAT.get(dataset_type(item), "imagery")
