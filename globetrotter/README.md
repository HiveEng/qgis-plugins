# GlobeTrotter (QGIS plugin)

Draw an area → see every image / dataset that covers it → stream it into QGIS or download it clipped,
reprojected and georeferenced for QGIS or AutoCAD.

## Install
Add the Hive plugin repository in QGIS (see the [repository README](../README.md)), or
QGIS → Plugins → Manage and Install Plugins → **Install from ZIP**.
Then click the toolbar icon (or Web → GlobeTrotter). Works on QGIS 3.22 to 3.44 LTR and QGIS 4.x; no extra Python packages.

## Search tab
1. **Catalog** – pick a source (Planetary Computer, Earth Search, NRCan Datacube, or one you added).
2. **Collections** – tick what you want. Type in the filter box (`naip`, `dem`, `lidar`, `sentinel`…).
3. **Area** – *Draw rectangle* on the map, use the *Map extent*, or the selected features / extent of the
   active layer (e.g. a site boundary you imported).
4. **Dates / cloud / limit**, then **Search**. Results show date, cloud %, pixel size and the file (asset)
   to use. Sort by any column.
5. **Footprints** adds the outlines of all results as a layer.
   **Add to map (stream)** opens the checked rows straight from the archive – nothing is downloaded.
   **Download checked** saves them.

### Download options
- **Output CRS** – reprojects to your project / drawing CRS (e.g. NAD83(CSRS) MTM zone 5 or UTM 20N for
  Nova Scotia). *Keep source CRS* skips reprojection.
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
- Double-click a collection to jump to the Search tab with it ticked.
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
