import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path.insert(0, ROOT + '/tests')
import os, sys, tempfile, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QGIS_CUSTOM_CONFIG_PATH"] = tempfile.mkdtemp()
sys.path.insert(0, ROOT); sys.path.insert(0, ROOT + "/tests")
from qgis.core import QgsApplication, QgsProject, QgsRectangle, QgsCoordinateReferenceSystem
app = QgsApplication([], True); app.initQgis()
from qgis.gui import QgsMapCanvas
from qgis.PyQt.QtWidgets import QMainWindow
import fake
from fake import FakeHttp, PC
import globetrotter.dock as dockmod
import globetrotter.net as net
H = FakeHttp()
dockmod.QgisHttp = lambda *a, **k: H

win = QMainWindow(); canvas = QgsMapCanvas(); win.setCentralWidget(canvas)
canvas.setDestinationCrs(QgsCoordinateReferenceSystem("EPSG:3857"))
class Iface:
    def mapCanvas(self): return canvas
    def activeLayer(self): return None
    def mainWindow(self): return win
    def addDockWidget(self, *a): pass
def pump(d, t=20):
    end = time.time() + t
    while (d._tasks or QgsApplication.taskManager().countActiveTasks()) and time.time() < end:
        app.processEvents(); time.sleep(0.02)
    for _ in range(20): app.processEvents()

d = dockmod.GlobeTrotterDock(Iface())
pump(d)
print("catalog combo:", [d.catalog_combo.itemText(i) for i in range(d.catalog_combo.count())])
print("sources info:", d.src_info.text())   # NRCan/E84 hit FakeHttp too -> same fake list
print("collections listed:", d.col_list.count())
# area: Halifax-ish in 4326
d.set_area(QgsRectangle(-63.55, 44.70, -63.50, 44.74), QgsCoordinateReferenceSystem("EPSG:4326"))
print("area:", d.area_label.text())
for i in range(d.col_list.count()):
    if d.col_list.item(i).data(dockmod.USER) == "sentinel-2-l2a": d.col_list.item(i).setCheckState(dockmod.CHECKED)
d.max_cloud.setValue(30)
d.run_search(); pump(d)
print("status:", d.status.text(), "rows:", d.table.rowCount())
print("row0:", [d.table.item(0, c).text() if d.table.item(0, c) else d.table.cellWidget(0, c).currentText() for c in range(1, 8)])
d.table.selectRow(0); d.show_selected_satellite(); pump(d)
print("sat tab:", d.tabs.currentIndex(), "card has live orbit:", "Orbit now" in d.sat_card.toHtml(), "| sentinel name:", "Sentinel-2B" in d.sat_card.toHtml())
d.tabs.setCurrentIndex(0)
d.add_footprints(); print("layers:", [l.name() for l in QgsProject.instance().mapLayers().values()])

# Download path with a local source file standing in for a COG
ns = {"__file__": ROOT + "/tests/test_export.py"}; exec(open(ROOT + "/tests/test_export.py").read().split("info = gdal.Info")[0], ns); src = ns["src"]
d.items = [fake.s2_item(1, 5)]; d.items[0]["assets"]["visual"]["href"] = src
d._fill_table(); d.table.item(0, 0).setCheckState(dockmod.CHECKED)
out = tempfile.mkdtemp(); d.out_dir.setFilePath(out)
d.out_crs.setCrs(QgsCoordinateReferenceSystem("EPSG:2961")); d.keep_crs.setChecked(False)
d.fmt_cad.setChecked(True)
d.download_checked(); pump(d, 60)
print("download status:", d.status.text()); print(sorted(os.listdir(out)))
d.keep_crs.setChecked(True); out2 = tempfile.mkdtemp(); d.out_dir.setFilePath(out2); d.fmt_cad.setChecked(False)
d.download_checked(); pump(d, 60); print("keep-crs:", d.status.text(), os.listdir(out2))
d.stream_checked(); pump(d); print("stream:", d.status.text()[:40])
# sources tab: filter + double-click to search
d.src_filter.setText("naip")
vis = [d.tree.topLevelItem(0).child(j).text(1) for j in range(d.tree.topLevelItem(0).childCount()) if not d.tree.topLevelItem(0).child(j).isHidden()]
print("filter naip ->", vis)
d._use_collection(d.tree.topLevelItem(0).child([d.tree.topLevelItem(0).child(j).text(1) for j in range(2)].index("naip")), 0)
print("checked after dbl-click:", d.checked_collections())
d.unload(); print("unload ok")
app.exitQgis()
