import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path.insert(0, ROOT + '/tests')
import sys, os, tempfile, types
import numpy as np
pkg = types.ModuleType("globetrotter"); pkg.__path__ = [ROOT + "/globetrotter"]; sys.modules["globetrotter"] = pkg
from globetrotter import export
from osgeo import gdal, osr
d = tempfile.mkdtemp()
src = os.path.join(d, "src.tif")
drv = gdal.GetDriverByName("GTiff")
ds = drv.Create(src, 1000, 1000, 4, gdal.GDT_UInt16, ["TILED=YES", "COPY_SRC_OVERVIEWS=NO"])
ds.SetGeoTransform((450000, 10, 0, 4960000, 0, -10))  # UTM 20N near Halifax
s = osr.SpatialReference(); s.ImportFromEPSG(32620); ds.SetProjection(s.ExportToWkt())
rng = np.random.default_rng(0)
for b in range(4):
    ds.GetRasterBand(b + 1).WriteArray((rng.random((1000, 1000)) * 3000 + 500).astype("uint16"))
ds = None
info = gdal.Info(src, format="json"); ll = info["wgs84Extent"]["coordinates"][0]
print("src wgs84 corners", ll[0], ll[2])
# bbox in 4326 inside the image
bb = (-63.55, 44.70, -63.50, 44.74)
out1 = os.path.join(d, "keep.tif")
export.clip_to_geotiff(src, out1, bb, None, "bilinear", None, "EPSG:4326")
i1 = export.raster_info(out1); print("keep CRS:", i1["size"], i1["pixel"], osr.SpatialReference(wkt=i1["wkt"]).GetAuthorityCode(None))
crs = osr.SpatialReference(); crs.ImportFromEPSG(2961); crs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER); print("EPSG:2961 =", crs.GetName())
# bounds in dst CRS (compute)
w=osr.SpatialReference(); w.ImportFromEPSG(4326); w.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER); t = osr.CoordinateTransformation(w, crs)
x0, y0, _ = t.TransformPoint(bb[0], bb[1]); x1, y1, _ = t.TransformPoint(bb[2], bb[3])
out2 = os.path.join(d, "mtm.tif")
export.clip_to_geotiff(src, out2, (x0, y0, x1, y1), "EPSG:2961", "bilinear")
i2 = export.raster_info(out2); print("MTM:", i2["size"], [round(p, 3) for p in i2["pixel"]])
jpg = os.path.join(d, "mtm.jpg"); export.to_cad_jpeg(out2, jpg)
print(sorted(f for f in os.listdir(d) if f.startswith("mtm")))
print(open(os.path.join(d, "mtm.jgw")).read().split())
print(open(os.path.join(d, "mtm.scr")).read())
j = gdal.Open(jpg); a = j.GetRasterBand(1).ReadAsArray(); print("jpg bands", j.RasterCount, "range", a.min(), a.max(), "mean", round(a.mean(), 1))
# RGB VRT from three single-band files
singles = []
for k, b in (("r", 1), ("g", 2), ("b", 3)):
    p = os.path.join(d, k + ".tif"); gdal.Translate(p, src, bandList=[b]); singles.append(p)
v = export.build_rgb_vrt(singles, os.path.join(d, "rgb.vrt")); print("vrt bands", gdal.Open(v).RasterCount)
# cancel works
try:
    export.clip_to_geotiff(src, os.path.join(d, "c.tif"), None, "EPSG:3857", cancelled=lambda: True); print("cancel NOT honoured")
except Exception as e:
    print("cancel ok:", type(e).__name__)
print("vsi:", export.vsi("https://a/b.tif"), export.vsi("/tmp/x.vrt"))
