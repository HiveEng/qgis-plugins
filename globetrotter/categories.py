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
            "ns": "property assessment history nova scotia pvsc datazone",
            "nswater": "water hydrography river stream lake wetland coast shoreline dam wharf nova scotia nstdb topographic nsgi",
            "municipal": "building permit permits construction development zoning zone land use bylaw municipal town city",
            "geology": "geology surficial bedrock soil overburden till gsc geoscience aggregate",
            "envcon": "protected area park conservation critical habitat species at risk sara npri pollutant environment",
            "chn": "hydrospatial network chn river stream lake catchment watershed drainage flowline",
            "hydrometric": "hydrometric stream gauge flow discharge peak flood frequency water level hydat wsc",
            "climate_stn": "climate station weather normals precipitation temperature rainfall eccc",
            "nrcanflood": "flood flooding floodplain nfhdl cfm national flood hazard data layer hazard map inventory historical events extent emergency egs nrcan",
            "nrcanpc": "lidar point cloud laz copc canelevation elevation nrcan",
            "nslidar": "lidar elevation dem dsm terrain point cloud laz hillshade canopy nova scotia datalocator nsgi"}

# Sources that aren't STAC catalogs. key -> (category, name, publisher, coverage, unit)
SPECIAL = {
    "census": ("people", "Census 2021 – Census Profile", "Statistics Canada", "2021 · Canada", "areas"),
    "chsp": ("people", "Median assessed value by municipality (CHSP)", "Statistics Canada",
             "2019–2022 · archived table", "municipal"),
    "nb": ("property", "NB assessment parcels – value, last sale, tax", "GeoNB (Service New Brunswick)",
           "current · NB", "parcel"),
    "ns": ("property", "NS assessment history – 5 years", "PVSC datazONE", "last 5 tax years · NS", "account"),
    "nswater": ("water", "NS topographic water – rivers, lakes, wetlands, dams (1:10,000)",
                "Nova Scotia Geomatics Centre (NSTDB)", "current · NS", "feature"),
    "nrcanflood": ("water", "NRCan flood data – flood extents, historical events, flood hazard map inventory (NFHDL)",
                   "Natural Resources Canada", "2005–now · Canada", "feature"),
    "nrcanpc": ("elevation", "Lidar point clouds – CanElevation (download .copc.laz)", "Natural Resources Canada",
                "by lidar project · Canada", "tile"),
    "municipal": ("property", "Municipal building permits & zoning", "Towns, cities & regional service commissions",
                  "current · listed towns + ArcGIS Online search", "permit / zone"),
    "geology": ("landcover", "Geology – surficial & bedrock (GSC)", "Geological Survey of Canada (GEO.ca)",
                "national compilation + detailed map index", "map unit"),
    "envcon": ("landcover", "Environmental constraints – protected areas, critical habitat, NPRI",
               "Environment and Climate Change Canada (GEO.ca)", "current · Canada", "feature"),
    "chn": ("water", "Canadian Hydrospatial Network – flowlines, waterbodies, catchments",
            "Natural Resources Canada (GEO.ca)", "current · Canada (where released)", "feature"),
    "hydrometric": ("water", "Hydrometric stations & annual peak flows (HYDAT)", "Environment Canada – Water Survey",
                    "1900s–now · Canada", "station"),
    "climate_stn": ("climate", "Climate stations – period of record, normals", "Environment and Climate Change Canada",
                    "1840–now · Canada", "station"),
    "nslidar": ("elevation", "NS lidar tiles – DEM, DSM, point cloud (index)",
                "Nova Scotia DataLocator Elevation Explorer", "2007–present · NS", "1 km / 10K tile"),
}


def collection_category(col):
    """Category for a STAC collection summary (id, title, keywords)."""
    t = dataset_type({"collection": col.get("id"), "properties": {}}, col)
    return _TYPE_TO_CAT.get(t, "landcover")


def item_category(item, col=None):
    if col:
        return collection_category(col)
    return _TYPE_TO_CAT.get(dataset_type(item), "imagery")
