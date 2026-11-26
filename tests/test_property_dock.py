"""Property tab end to end in headless QGIS with fake GeoNB / datazONE services."""
import os as _os, sys as _sys, tempfile, time
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path.insert(0, ROOT + "/tests"); _sys.path.insert(0, ROOT)
_os.environ["QT_QPA_PLATFORM"] = "offscreen"; _os.environ["QGIS_CUSTOM_CONFIG_PATH"] = tempfile.mkdtemp()
from qgis.core import QgsApplication, QgsProject, QgsRectangle, QgsCoordinateReferenceSystem, QgsVectorLayer
app = QgsApplication([], True); app.initQgis()
from qgis.gui import QgsMapCanvas
from qgis.PyQt.QtWidgets import QMainWindow, QFileDialog
from property_fake import PropertyHttp
from fake import FakeHttp
import globetrotter.dock as dockmod
PH = PropertyHttp(nb=2500, ns=40); S = FakeHttp()
class Mixed:
    def get_json(self, url): return (PH if ("GeoNB" in url or "thedatazone" in url) else S).get_json(url)
    def post_json(self, url, body): return S.post_json(url, body)
dockmod.QgisHttp = lambda *a, **k: Mixed()
win = QMainWindow(); canvas = QgsMapCanvas()
class Iface:
    def mapCanvas(s): return canvas
    def activeLayer(s): return None
    def mainWindow(s): return win
def pump(d, t=60):
    end = time.time() + t
    while (d._tasks or QgsApplication.taskManager().countActiveTasks()) and time.time() < end:
        app.processEvents(); time.sleep(0.02)
    for _ in range(20): app.processEvents()
proj = tempfile.mkdtemp(); QgsProject.instance().setFileName(_os.path.join(proj, "site.qgz"))
d = dockmod.GlobeTrotterDock(Iface()); pump(d)
print("tabs:", [d.tabs.tabText(i) for i in range(d.tabs.count())])
d.run_property(); print("without area:", d.prop_status.text())
d.set_area(QgsRectangle(-79.5, 43.6, -79.3, 43.7), QgsCoordinateReferenceSystem("EPSG:4326"))
d.run_property(); print("Toronto:", d.prop_status.text())
# Saint John (NB)
d.set_area(QgsRectangle(-66.1, 45.25, -65.9, 45.3), QgsCoordinateReferenceSystem("EPSG:4326"))
print("area line:", d.prop_area.text().split("—")[-1].strip())
d.run_property(); pump(d)
print("NB status:", d.prop_status.text())
nb = d.prop_layers["NB"]
print("NB layer:", nb.featureCount(), nb.geometryType(), "| renderer:", nb.renderer().type(), nb.renderer().classAttribute())
f = list(nb.getFeatures())[1]; print("NB feature:", {k: f[k] for k in ("pan", "location", "assessed_value", "value_per_m2", "last_sale_price", "last_sale_date", "tax_change_pct")})
# Halifax (NS) shaded by change
d.prop_ns_shade.setCurrentIndex(1)
d.set_area(QgsRectangle(-63.6, 44.6, -63.5, 44.7), QgsCoordinateReferenceSystem("EPSG:4326"))
d.run_property(); pump(d)
print("NS status:", d.prop_status.text())
ns = d.prop_layers["NS"]
print("NS layer:", ns.featureCount(), "| renderer on:", ns.renderer().classAttribute(), "| fields:", [x.name() for x in ns.fields()][-6:])
f = next(ns.getFeatures()); print("NS feature:", {k: f[k] for k in ("aan", "address", "assessed_value", "taxable_value", "change_pct", "value_2022", "value_2026")})
print("alias:", ns.attributeAlias(ns.fields().indexOf("taxable_value")))
for key, ext in (("NS", ".csv"), ("NS", ".gpkg"), ("NB", ".dxf")):
    out = _os.path.join(proj, f"prop_{key}{ext}")
    QFileDialog.getSaveFileName = staticmethod(lambda *a, out=out, **k: (out, ""))
    d.out_crs.setCrs(QgsCoordinateReferenceSystem("EPSG:2961"))
    d._save_layer(d.prop_layers[key], d.prop_status)
    print(key, ext, "->", d.prop_status.text()[:5], _os.path.getsize(out) if _os.path.exists(out) else "missing")
print("NS CSV header:", open(_os.path.join(proj, "prop_NS.csv")).readline().strip()[:90])
d.unload(); app.exitQgis()
