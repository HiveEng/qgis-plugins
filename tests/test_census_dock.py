"""Census tab end to end in headless QGIS with fake StatCan services."""
import os as _os, sys as _sys, tempfile, time
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path.insert(0, ROOT + "/tests"); _sys.path.insert(0, ROOT)
_os.environ["QT_QPA_PLATFORM"] = "offscreen"; _os.environ["QGIS_CUSTOM_CONFIG_PATH"] = tempfile.mkdtemp()
from qgis.core import QgsApplication, QgsProject, QgsRectangle, QgsCoordinateReferenceSystem, QgsVectorLayer
app = QgsApplication([], True); app.initQgis()
from qgis.gui import QgsMapCanvas
from qgis.PyQt.QtWidgets import QMainWindow, QFileDialog
from census_fake import CensusHttp
import globetrotter.dock as dockmod
from fake import FakeHttp
H = CensusHttp(n=50); S = FakeHttp()
class Mixed:  # STAC calls go to the STAC fake, StatCan calls to the census fake
    def get_json(self, url): return (H if "statcan" in url else S).get_json(url)
    def post_json(self, url, body): return S.post_json(url, body)
    def get_text(self, url, accept=None): return H.get_text(url, accept)
dockmod.QgisHttp = lambda *a, **k: Mixed()
win = QMainWindow(); canvas = QgsMapCanvas()
class Iface:
    def mapCanvas(s): return canvas
    def activeLayer(s): return None
    def mainWindow(s): return win
def pump(d, t=30):
    end = time.time() + t
    while (d._tasks or QgsApplication.taskManager().countActiveTasks()) and time.time() < end:
        app.processEvents(); time.sleep(0.02)
    for _ in range(20): app.processEvents()
proj = tempfile.mkdtemp(); QgsProject.instance().setFileName(_os.path.join(proj, "site.qgz"))
d = dockmod.GlobeTrotterDock(Iface()); pump(d)
print("tabs:", [d.tabs.tabText(i) for i in range(d.tabs.count())])
d.tabs.setCurrentIndex(3); pump(d)
ticked = [d.census_list.item(i).text() for i in range(d.census_list.count()) if d.census_list.item(i).checkState() == dockmod.CHECKED]
print("values listed:", d.census_list.count(), "| ticked by default:", ticked)
d.census_filter.setText("car"); print("filter 'car':", [d.census_list.item(i).text() for i in range(d.census_list.count()) if not d.census_list.item(i).isHidden()])
for i in range(d.census_list.count()):
    if d.census_list.item(i).text() == "Car, truck or van": d.census_list.item(i).setCheckState(dockmod.CHECKED)
d.census_filter.setText("")
d.run_census(); print("without area:", d.census_status.text())
d.set_area(QgsRectangle(-63.62, 44.59, -63.0, 44.62), QgsCoordinateReferenceSystem("EPSG:4326"))
print("census tab area line:", d.census_area.text()[:40])
d.run_census(); pump(d)
print("status:", d.census_status.text())
lyr = d.census_layer
print("layer:", lyr.name(), lyr.featureCount(), "features | fields:", [f.name() for f in lyr.fields()])
f0 = next(lyr.getFeatures()); print("first:", dict(zip([f.name() for f in lyr.fields()], f0.attributes())))
print("renderer:", lyr.renderer().type(), "on", getattr(lyr.renderer(), "classAttribute", lambda: "")())
print("alias:", lyr.attributeAlias(lyr.fields().indexOf("density_km2")))
for ext in (".gpkg", ".dxf", ".csv"):
    out = _os.path.join(proj, "census" + ext)
    QFileDialog.getSaveFileName = staticmethod(lambda *a, out=out, **k: (out, ""))
    d.out_crs.setCrs(QgsCoordinateReferenceSystem("EPSG:2961")); d.keep_crs.setChecked(False)
    d.export_census()
    print(ext, "->", d.census_status.text()[:6], _os.path.exists(out), _os.path.getsize(out) if _os.path.exists(out) else 0)
g = QgsVectorLayer(_os.path.join(proj, "census.gpkg"), "g", "ogr")
print("gpkg reopened:", g.featureCount(), g.crs().authid(), [f.name() for f in g.fields()][:5])
d.unload(); app.exitQgis()
