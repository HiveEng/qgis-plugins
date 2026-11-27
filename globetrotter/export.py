"""GDAL work: open remote COGs, clip/reproject, and write CAD-friendly copies.
Only uses osgeo.gdal/osr, which ship with QGIS."""
import os
import re
import urllib.parse

from osgeo import gdal, osr

gdal.UseExceptions()

# Read remote Cloud-Optimized GeoTIFFs efficiently.
for k, v in {
    "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
    "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".tif,.tiff,.TIF,.TIFF,.vrt,.jp2",
    "GDAL_HTTP_MULTIRANGE": "YES",
    "GDAL_HTTP_MERGE_CONSECUTIVE_RANGES": "YES",
    "GDAL_HTTP_MAX_RETRY": "4",
    "GDAL_HTTP_RETRY_DELAY": "2",
    "VSI_CACHE": "TRUE",
}.items():
    gdal.SetConfigOption(k, v)


def vsi(href):
    if href.startswith(("/vsi", "/")) or re.match(r"^[A-Za-z]:\\", href):
        return href
    return "/vsicurl/" + href


def safe_name(s):
    return re.sub(r"[^A-Za-z0-9._-]+", "_", s).strip("_")[:120]


def build_rgb_vrt(hrefs, path):
    """Stack three single-band rasters (red, green, blue) into one VRT."""
    try:
        ds = gdal.BuildVRT(path, [vsi(h) for h in hrefs], separate=True)
    except RuntimeError as e:
        raise RuntimeError(f"Could not open the red/green/blue files: {e}")
    if ds is None:
        raise RuntimeError("Could not build RGB composite: " + (gdal.GetLastErrorMsg() or "files not readable"))
    ds = None
    return path


def clip_to_geotiff(src, out_tif, bounds=None, dst_wkt=None, resample="bilinear", cancelled=None,
                    bounds_srs=None, progress=None):
    """Clip (bounds: minx, miny, maxx, maxy, in dst CRS unless bounds_srs is given) and reproject to a
    compressed tiled GeoTIFF. Keeps the source's native pixel size."""
    def cb(pct, _msg, _data):
        if progress:
            progress(pct)  # 0..1
        return 0 if (cancelled and cancelled()) else 1

    opts = dict(
        format="GTiff",
        resampleAlg=resample,
        multithread=True,
        warpOptions=["NUM_THREADS=ALL_CPUS"],
        creationOptions=["COMPRESS=DEFLATE", "PREDICTOR=2", "TILED=YES", "BIGTIFF=IF_SAFER"],
        callback=cb,
    )
    if dst_wkt:
        opts["dstSRS"] = dst_wkt
    if bounds:
        opts["outputBounds"] = tuple(bounds)
        if bounds_srs:
            opts["outputBoundsSRS"] = bounds_srs
    ds = gdal.Warp(out_tif, vsi(src) if isinstance(src, str) else src, **opts)
    if ds is None:
        raise RuntimeError("GDAL Warp failed for " + str(src))
    ds = None
    return out_tif


def _stretch_params(ds, bands):
    """Per-band 2 % / 98 %-ish stretch from statistics (mean +/- 2.5 sd, clipped to min/max)."""
    params = []
    for b in bands:
        band = ds.GetRasterBand(b)
        mn, mx, mean, sd = band.ComputeStatistics(True)
        lo, hi = max(mn, mean - 2.5 * sd), min(mx, mean + 2.5 * sd)
        if hi <= lo:
            lo, hi = mn, mx if mx > mn else mn + 1
        params.append([lo, hi, 1, 255])
    return params


def to_cad_jpeg(tif, out_jpg, quality=92):
    """8-bit JPEG + .jgw world file + .prj, for AutoCAD / Map 3D / Civil 3D / Raster Design.
    Also writes a .scr script for plain AutoCAD that attaches the image at the right place and size."""
    old_pam = gdal.GetConfigOption("GDAL_PAM_ENABLED")
    gdal.SetConfigOption("GDAL_PAM_ENABLED", "NO")  # no .aux.xml clutter next to CAD files
    try:
        return _to_cad_jpeg(tif, out_jpg, quality)
    finally:
        gdal.SetConfigOption("GDAL_PAM_ENABLED", old_pam)


def _to_cad_jpeg(tif, out_jpg, quality):
    ds = gdal.Open(tif)
    n = ds.RasterCount
    bands = [1, 2, 3] if n >= 3 else [1]
    is_byte = all(ds.GetRasterBand(b).DataType == gdal.GDT_Byte for b in bands)
    kw = dict(format="JPEG", bandList=bands, creationOptions=["WORLDFILE=YES", f"QUALITY={quality}"])
    if not is_byte:
        kw["outputType"] = gdal.GDT_Byte
        kw["scaleParams"] = _stretch_params(ds, bands)
    out = gdal.Translate(out_jpg, ds, **kw)
    if out is None:
        raise RuntimeError("JPEG export failed")
    out = None

    gt = ds.GetGeoTransform()
    w, h = ds.RasterXSize, ds.RasterYSize
    srs = osr.SpatialReference(wkt=ds.GetProjection())
    base = os.path.splitext(out_jpg)[0]
    srs_esri = srs.Clone()
    srs_esri.MorphToESRI()
    with open(base + ".prj", "w") as f:
        f.write(srs_esri.ExportToWkt())
    # GDAL may name the world file .wld; AutoCAD tools look for .jgw.
    for ext in (".wld",):
        if os.path.exists(base + ext) and not os.path.exists(base + ".jgw"):
            os.rename(base + ext, base + ".jgw")

    # Plain AutoCAD: -IMAGEATTACH path, insertion point (lower-left), scale (= width in drawing units), rotation.
    if abs(gt[2]) < 1e-12 and abs(gt[4]) < 1e-12:
        llx, lly = gt[0], gt[3] + gt[5] * h
        width = gt[1] * w
        with open(base + ".scr", "w") as f:
            f.write(f'-IMAGEATTACH\n"{os.path.abspath(out_jpg)}"\n{llx:.4f},{lly:.4f}\n{width:.4f}\n0\n')
    ds = None
    return out_jpg


def raster_info(path):
    ds = gdal.Open(path)
    gt = ds.GetGeoTransform()
    info = {"size": (ds.RasterXSize, ds.RasterYSize), "bands": ds.RasterCount,
            "pixel": (gt[1], -gt[5]), "wkt": ds.GetProjection()}
    ds = None
    return info


def download_file(url, path, progress=None, cancelled=None, chunk=8 * 1024 * 1024):
    """Stream any file over HTTP(S) to disk through GDAL (same network settings as the COG reads).
    Writes to path + '.part' and renames when complete, so a cancelled download leaves no half file."""
    ext = os.path.splitext(urllib.parse.urlparse(url).path)[1]
    allowed = gdal.GetConfigOption("CPL_VSIL_CURL_ALLOWED_EXTENSIONS") or ""
    if ext and allowed:  # the global list (set above for COG reads) would refuse e.g. .laz
        gdal.SetThreadLocalConfigOption("CPL_VSIL_CURL_ALLOWED_EXTENSIONS", f"{allowed},{ext},{ext.upper()}")
    gdal.SetThreadLocalConfigOption("CPL_VSIL_CURL_CHUNK_SIZE", str(chunk))
    gdal.SetThreadLocalConfigOption("VSI_CACHE", "FALSE")
    src = "/vsicurl/" + url.replace(" ", "%20")
    try:
        st = gdal.VSIStatL(src)
        total = st.size if st else 0
        f = gdal.VSIFOpenL(src, "rb")
        if f is None:
            raise RuntimeError(gdal.GetLastErrorMsg() or "could not open")
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        part, got = path + ".part", 0
        try:
            with open(part, "wb") as out:
                while True:
                    if cancelled and cancelled():
                        raise RuntimeError("cancelled")
                    data = gdal.VSIFReadL(1, chunk, f)
                    if not data:
                        break
                    out.write(data)
                    got += len(data)
                    if progress and total:
                        progress(got / total)
        finally:
            gdal.VSIFCloseL(f)
        if total and got != total:
            os.remove(part)
            raise RuntimeError(f"incomplete download ({got} of {total} bytes)")
        os.replace(part, path)
        return got
    except Exception:
        if os.path.exists(path + ".part"):
            os.remove(path + ".part")
        raise
    finally:
        for k in ("CPL_VSIL_CURL_ALLOWED_EXTENSIONS", "CPL_VSIL_CURL_CHUNK_SIZE", "VSI_CACHE"):
            gdal.SetThreadLocalConfigOption(k, None)
