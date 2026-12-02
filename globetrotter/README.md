# GlobeTrotter (QGIS plugin)

Draw an area → see every image / dataset that covers it → stream it into QGIS or download it clipped,
reprojected and georeferenced for QGIS or AutoCAD.

## Install
Add the Hive plugin repository in QGIS (see the [repository README](../README.md)), or
QGIS → Plugins → Manage and Install Plugins → **Install from ZIP**.
Then click the toolbar icon (or Web → GlobeTrotter). Works on QGIS 3.22 to 3.44 LTR and QGIS 4.x; no extra Python packages.

## Search tab
1. **Area** – *Draw rectangle* on the map, use the *Map extent*, or the selected features / extent of the
   active layer (e.g. a site boundary you imported).
2. **Dates** and **Limits** (cloud % applies to imagery; the item limit is per collection).
3. **Search categories** – tick what you want: Aerial & satellite imagery, Elevation & terrain, Radar & ground
   movement, Water & flooding, Land cover & environment, Climate & weather, People & communities, Property &
   real estate. After a search each shows how many results it found. ⚙ opens that category's settings
   (census values, shading) on the Sources tab.
4. **Search** searches every ticked source in the ticked categories at once; the button fills as it goes.
5. **Results** are grouped *category → collection → scene*, collapsed so a whole search fits on one screen.
   Collection rows summarise the newest date, lowest cloud, pixel size, satellite and catalogs; the same scene
   offered by several catalogs appears once. Each collection shows its 3 newest scenes, then *Show N more*.
   - Filter box (e.g. `landsat`, `lidar`, `2026-11`), **Newest per collection only**, **Clear only (<10 %)**,
     **Expand all**.
   - Tick a category or collection to tick everything shown in it.
   - **Right-click** a row for *Satellite info*, *Zoom to*, *Show footprint(s)* and *Add to map*.
   - Census and property results are one row each (e.g. "Census 2021 · 142 dissemination areas · 9 values").
6. **Footprints** adds all result outlines; **Add to map (stream)** opens checked rows without downloading.
7. **Download** – collapsed to a one-line summary (folder · CRS · clip · format); *Change…* opens the options.
   **Download N checked** saves images as GeoTIFF (and/or JPEG for AutoCAD) and census/property data as
   GeoPackage + CSV, all in the project's `GlobeTrotter` folder.

### Download options
- **Output CRS** – reprojects to your project / drawing CRS (e.g. NAD83(CSRS) MTM zone 5 or UTM 20N for
  Nova Scotia). *Keep source CRS* skips reprojection.
- **Folder** – defaults to a `GlobeTrotter` folder inside the current project's folder (created when
  needed) and follows the project when you open another one, unless you pick a folder yourself.
- **Clip to area** – only downloads the pixels inside your area (fast: only the needed parts of the
  Cloud-Optimized GeoTIFF are fetched).
- **GeoTIFF** – compressed, tiled. Opens directly in QGIS, AutoCAD Map 3D, Civil 3D, Raster Design.
- **JPEG + world file + .scr (AutoCAD)** – 8-bit JPEG with `.jgw` world file and `.prj`. In plain
  AutoCAD, run the `.scr` (SCRIPT command) to attach the image at the right coordinates and size. Check the
  first one against known coordinates. The drawing's units must match the CRS units (metres for UTM/MTM).

## Sources tab (every source, auto-updated)
- Every source GlobeTrotter can search, grouped by the same eight categories: collections from every STAC
  catalog plus Census 2021, StatCan's median assessed value by municipality, NB parcels and NS assessments.
- **Ticked sources are searched.** Tick a category to tick all its sources; *Tick shown* / *Untick shown*
  apply to whatever the search box is showing (e.g. type `landsat` and untick).
- Census and property sources have their **settings** right under them:
  - **Census 2021** – geography (dissemination areas, aggregate DAs, census tracts, municipalities, census
    divisions), the values to fetch (*Edit values…* lists all ~2,600 Census Profile values; population,
    change, dwellings, density, land area, age, household size and income are ticked by default), and what
    to shade by. Suppressed small-area values come through empty.
  - **Median assessed value by municipality (CHSP)** – StatCan table 46-10-0089-01, residential properties,
    2019–2022 (StatCan has archived the municipal table).
  - **NB assessment parcels** – every property account (PAN) as a parcel: assessed value and year, value per
    m², last sale price and date, tax levy and change (GeoNB).
  - **NS assessment history** – every account as a point: assessed value for the last five tax years,
    taxable (capped) value, % change (PVSC datazONE). No sale prices: PVSC releases bulk sales on request.
  - **NS topographic water** – Nova Scotia Topographic Database 1:10,000: rivers, streams and shoreline;
    lakes, river and coastal water areas and wetlands; dams, wharves, locks and breakwaters; rapids; rocks
    and falls. Pick which types; each is saved as its own GeoPackage + CSV, with names and CGVD2013
    elevations.
  - **Nova Scotia provincial layers (NSGI map services)** – five sources, each with a layer picker:
    *property parcels (NSPRD, PID), civic numbers, building footprints, survey control (NSCRS)*;
    *flood risk areas, plus high-water coastline and projected coastal flooding – current day, worst
    case 2050 and 2100*; *watersheds (primary → sub-tertiary), NS Hydrographic Network, registered public
    drinking-water supplies, wet-areas mapping*; *surficial aquifers, arsenic risk for wells, forest soil
    types, ecodistricts, protected areas, wilderness areas, geoheritage sites*; *NSTDB 1:10,000
    buildings, structures, utilities, land cover, designated areas, spot elevations, NS Road Network,
    and hillshade / slope / aspect*. Layers the province publishes only as map images (coastal flooding,
    coastline, wetness index, hillshade, slope) are rendered for your area and saved as GeoTIFF (UTM 20N)
    under *NS_raster_maps* on Download.
  - **Municipal building permits & zoning** – official public layers from Quispamsis, Halifax (HRM),
    Saint John, Wolfville, the Miramichi region and Cape Breton (permits and zoning), and Moncton,
    Rothesay, Fredericton, Riverview, Edmundston, Kentville, Kings County, East Hants and Summerside
    (zoning). Each town's fields are mapped to common columns (permit number, type, status, dates,
    address, PID, value, zone, description); everything else is kept in *Other fields*. Permits default
    to open + last 12 months. Where no official layer covers the area, ArcGIS Online is searched for other
    towns' public layers, marked *unverified*.
  - **Geology (GSC, via GEO.ca)** – national surficial geology, an index of detailed GSC surficial maps
    with download links, and 1:5,000,000 bedrock geology.
  - **Environmental constraints (ECCC)** – protected and conserved areas (CPCAD), SARA critical
    habitat, and NPRI reporting facilities.
  - **Canadian Hydrospatial Network** – flowlines, waterbodies and catchments with drainage areas.
  - **Hydrometric stations** – Water Survey of Canada gauges with drainage area, plus each station's
    annual peak flows and levels (max and mean added to the station).
  - **Climate stations** – ECCC stations with period of record and whether normals exist.
  - **NRCan flood data** – open-water flood extents mapped from satellites by NRCan's Emergency Geomatics
    Service (archive since 2005 plus the current year), historical flood events (dates, cause, evacuations,
    deaths), and the Canada Flood Map Inventory – NRCan's published National Flood Hazard Data Layer (NFHDL) – (where a flood hazard map exists, its owner and how to get
    it). Pick which layers.
  - **Lidar point clouds (CanElevation)** – NRCan's tiles covering the area, downloaded as .copc.laz into
    *Point_clouds/<project>* and added to the map (QGIS 3.26+). Untick *Download the point-cloud files* to
    save only the tile outlines with their links. Bare-earth and surface DEMs from the same lidar are the
    HRDEM results under Elevation (NRCan Datacube).
  - **NS lidar tiles** – the province's DataLocator Elevation Explorer index: 1 km point-cloud (LAZ) tiles
    and 1:10,000 map-sheet rasters (bare-earth DEM, DSM, hillshade, canopy height, intensity, slope,
    aspect) covering the area, with project, year flown, resolution, vertical datum and file name. The files
    themselves are downloaded from the Elevation Explorer (right-click the result › *Open Elevation
    Explorer*).
- The list is saved locally and **refreshed automatically** when older than the set number of days (default
  7). **Refresh now** forces it; new collections are **bold**.
- **Right-click** a source to turn its whole catalog off or remove the catalog. **Add catalog URL…** for any
  STAC API; **Discover more catalogs…** lists public STAC APIs from stacindex.org.
- **Export list (CSV)** writes every source with its category to a spreadsheet.

Assessments reflect each province's valuation date and rules (NS caps taxable values for many homes); they are
not sale prices. Data: Statistics Canada (Open Government Licence – Canada), Service New Brunswick (Open
Government Licence – NB), PVSC (Open Data & Information Government Licence – PVSC & Participating Municipalities).

## Satellites tab
- Fact sheet for each satellite (or aircraft programme) behind the results: operator, launch date, status,
  purpose, sensors, swath and revisit.
- **Live orbit**: altitude, speed, lap time and inclination from today's CelesTrak orbital elements.
- Right-click a result on the Search tab → *Satellite info* jumps here.

## NASA Earthdata login
NASA downloads (HLS, OPERA, ASTER) need a free account: register at https://urs.earthdata.nasa.gov/users/new.
Then **Sources → NASA Earthdata login…**, enter it once, and press *Save and test*.
- The login is saved in QGIS's encrypted password store (QGIS asks you to set a master password the first time).
- The plugin exchanges it for a NASA token, which is attached only to NASA's data servers.
- Each user enters their own login; nothing is stored in the plugin's code.

## Built-in catalogs
Planetary Computer, Earth Search, NRCan Datacube, NRCan EODMS (RCM and Sentinel-1 radar), NASA Earthdata
LP DAAC (HLS, ASTER, NASADEM) and NASA Earthdata ASF (OPERA ground movement). NASA downloads use
your Earthdata login (above).

## Useful collections
| Need | Catalog | Collection |
|---|---|---|
| US aerial photos, 0.3–1 m | Planetary Computer | `naip` |
| Canada lidar elevation, 1–2 m | NRCan Datacube | `hrdem-lidar`, `hrdem-mosaic-1m`, `hrdem-mosaic-2m` |
| Canada elevation (national) | NRCan Datacube | `cdem`, `cdsm` |
| Satellite colour images, 10 m, every ~5 days | Planetary Computer / Earth Search | `sentinel-2-l2a` / `sentinel-2-c1-l2a` |
| Landsat, 30 m, since 1982 | Planetary Computer | `landsat-c2-l2` (use *RGB composite*) |
| Global elevation, 30 m | either | `cop-dem-glo-30` |
| Land cover | NRCan / Planetary Computer | `landcover`, `esa-worldcover`, `io-lulc-annual-v02` |

## Notes
- Planetary Computer files need a short-lived access token, which the plugin gets automatically.
  Streamed layers from it stop working after about an hour – download anything you want to keep.
- Some providers (e.g. Earth Search's Landsat and NAIP) are "requester pays" on AWS and won't open
  without an AWS account; use the Planetary Computer versions instead.
- Provincial orthophoto programmes are not STAC catalogs. Add their WMS/WMTS services in QGIS
  directly, or add any STAC API they publish with *Add catalog URL…*.
- Problems are logged in View → Panels → Log Messages → *GlobeTrotter*.
