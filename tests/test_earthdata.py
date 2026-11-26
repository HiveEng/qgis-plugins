import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path.insert(0, ROOT + '/tests')
import os, sys, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QGIS_CUSTOM_CONFIG_PATH"] = tempfile.mkdtemp()
sys.path.insert(0, ROOT)
from qgis.core import QgsApplication
app = QgsApplication([], False); app.initQgis()
am = QgsApplication.authManager()
am.setMasterPassword("test-master", True)
from globetrotter import earthdata as ed
from osgeo import gdal
print("has_login before:", ed.has_login())
assert ed.save_login("someuser", "pw-one")
print("has_login after save:", ed.has_login(), "| user:", ed.username())
cid = ed.authcfg()
# password is in the encrypted db, not in settings
from qgis.core import QgsAuthMethodConfig, QgsSettings
cfg = QgsAuthMethodConfig(); r = am.loadAuthenticationConfig(cid, cfg, True)
cfg = r[1] if isinstance(r, tuple) else cfg
print("stored user:", cfg.config("username"), "| password stored:", bool(cfg.config("password")))
settings_dump = " ".join(str(QgsSettings().value(k)) for k in QgsSettings().allKeys())
assert "pw-one" not in settings_dump, "password leaked into settings!"
assert ed.save_login("someuser", "pw-two") and ed.authcfg() == cid   # update in place
print("is_nasa:", ed.is_nasa("https://data.lpdaac.earthdatacloud.nasa.gov/x/B04.tif"), ed.is_nasa("https://sentinel2l2a01.blob.core.windows.net/x.tif"))
# token cache + GDAL path-specific scoping
calls = []
ed.fetch_token = lambda: (calls.append(1), ("TOKEN123", None))[1]
assert ed.ensure_token() == "TOKEN123" and ed.ensure_token() == "TOKEN123" and len(calls) == 1
print("nasa header:", gdal.GetPathSpecificOption("/vsicurl/https://data.lpdaac.earthdatacloud.nasa.gov/a.tif", "GDAL_HTTP_HEADERS", None))
print("other host header:", gdal.GetPathSpecificOption("/vsicurl/https://sentinel2l2a01.blob.core.windows.net/a.tif", "GDAL_HTTP_HEADERS", None), "| global:", gdal.GetConfigOption("GDAL_HTTP_HEADERS"))
ed.remove_login()
print("after remove:", ed.has_login(), cid in am.configIds(), gdal.GetPathSpecificOption("/vsicurl/https://data.lpdaac.earthdatacloud.nasa.gov/a.tif", "GDAL_HTTP_HEADERS", None))
app.exitQgis()
