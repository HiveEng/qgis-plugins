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
2. **Dates / cloud / limit**, then **Search**. Every catalog and collection ticked in the Sources tab is
   searched at once (collections whose coverage can't include your area or dates are skipped). The Search
   button fills up as it goes.
3. **Catalog** – tick which catalogs' results to show; each shows how many items it found.
4. Results show date, collection, **type** (optical, radar, elevation, land cover, aerial photo…),
   satellite, cloud %, pixel size and the file (asset) to use. Sort by any column.
5. **Footprints** adds the outlines of all results as a layer.
   **Add to map (stream)** opens the checked rows straight from the archive – nothing is downloaded.
   **Download checked** saves them; the button shows the progress.

### Download options
- **Output CRS** – reprojects to your project / drawing CRS (e.g. NAD83(CSRS) MTM zone 5 or UTM 20N for
  Nova Scotia). *Keep source CRS* skips reprojection.
- **Folder** – defaults to a `GlobeTrotter` folder inside the current project's folder (created when
  needed) and follows the project when you open another one, unless you pick a folder yourself.
- **Clip to area** – only downloads the pixels inside your area (fast: only the needed parts of the
  Cloud-Optimized GeoTIFF are fetched).
- **GeoTIFF** – compressed, tiled. Opens directly in QGIS, AutoCAD Map 3D, Civil 3D, Raster Design
  (they read the GeoTIFF location).
- **JPEG + world file + .scr (AutoCAD)** – 8-bit JPEG with `.jgw` world file and `.prj`. In plain
  AutoCAD, run the `.scr` (SCRIPT command, or drag it onto the drawing) to attach the image at the right
  coordinates and size. Check the first one against known coordinates. The drawing's units must match the
  CRS units (metres for UTM/MTM).
- Files are named `collection_date_item_asset.tif`.

## Sources tab (the full, auto-updated source list)
- Every catalog and every collection in it, with dates, pixel size, licence and description (hover).
- Saved locally and **refreshed automatically** in the background when older than the set number of
  days (default 7). **Refresh now** forces it. Collections that are new since the last refresh are **bold**.
- Search box filters across names, ids, descriptions and keywords for all catalogs at once.
- **Tick or untick** catalogs and collections to choose what Search covers (all ticked by default).
  *Tick shown* / *Untick shown* apply to whatever the search box is showing, e.g. type `landsat` and untick.
- **Add catalog URL…** for any STAC API; **Discover more catalogs…** lists public STAC APIs from
  stacindex.org to tick and add.
- **Export list (CSV)** writes the whole list to a spreadsheet.
- Stored at `<QGIS profile folder>/globetrotter/sources.json`.

## Satellites tab
- Fact sheet for each satellite (or aircraft programme) behind the results: operator, launch date, status,
  purpose, sensors, swath and revisit.
- **Live orbit**: altitude, speed, lap time and inclination computed from today's CelesTrak orbital
  elements (refreshed at most once a day).
- In the Search tab, select a result and press **Satellite info**; the *Satellite* column shows which one
  took each image.

## Census tab (Statistics Canada, 2021)
Population, density, dwellings and any other 2021 Census Profile value for the Search tab's area.
1. Pick a **Geography**: dissemination areas (≈400–700 people, the finest level with full census data),
   aggregate DAs, census tracts, census subdivisions (municipalities) or census divisions.
2. Tick the values you want. Population, population change, dwellings, density, land area, average age,
   household size and median household income are ticked by default; search the list (about 2,600 values)
   for anything else, e.g. `commute`, `car`, `owner`, `language`.
3. **Get census data** adds a layer shaded by population density (or the first value), with one field per
   value (hover a field for its full census name).
4. **Save as…** GeoPackage (everything), CSV (table) or DXF (boundaries only, for AutoCAD), in the
   Download section's output CRS.

Data: Statistics Canada boundary service and Census Profile API, Open Government Licence – Canada.
Suppressed values (small populations) come through as empty.

## Property tab (New Brunswick and Nova Scotia)
Assessed values, value change and sales for every property in the Search tab's area.
- **New Brunswick** – every property account (PAN) as a parcel, from GeoNB's Property Assessment Map:
  assessed value and year, value per m² of parcel, last sale price and date, tax levy and its change.
- **Nova Scotia** – every assessment account as a point, from PVSC's datazONE: assessed value for each of
  the last five tax years, the taxable (capped) value, and % change overall and per year.
  Sale prices aren't published openly in Nova Scotia (PVSC releases bulk sales only on request).
- Pick what to shade by, press **Get property data**, then **Save … as** GeoPackage, CSV (points keep X/Y)
  or DXF (geometry only), in the Download section's output CRS.
- The tab says which province(s) your area is in; areas elsewhere are skipped.

Assessments reflect each province's valuation date and rules (NS caps taxable values for many homes);
they are not sale prices. Data: Service New Brunswick (Open Government Licence – NB) and PVSC (Open Data &
Information Government Licence – PVSC & Participating Municipalities).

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
