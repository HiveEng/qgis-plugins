"""Drives the GlobeTrotter dock headlessly in QGIS against a fake set of catalogs."""
import os as _os, sys as _sys, tempfile, time
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path.insert(0, ROOT + "/tests")
_os.environ["QT_QPA_PLATFORM"] = "offscreen"
_os.environ["QGIS_CUSTOM_CONFIG_PATH"] = tempfile.mkdtemp()
_sys.path.insert(0, ROOT)
from qgis.core import QgsApplication, QgsProject, QgsRectangle, QgsCoordinateReferenceSystem
app = QgsApplication([], True); app.initQgis()
from qgis.gui import QgsMapCanvas
from qgis.PyQt.QtWidgets import QMainWindow
import fake
from fake import FakeHttp
import globetrotter.dock as dockmod

H = FakeHttp()
dockmod.QgisHttp = lambda *a, **k: H

win = QMainWindow(); canvas = QgsMapCanvas(); win.setCentralWidget(canvas)
canvas.setDestinationCrs(QgsCoordinateReferenceSystem("EPSG:3857"))


class Iface:
    def mapCanvas(self): return canvas
    def activeLayer(self): return None
    def mainWindow(self): return win
    def addDockWidget(self, *a): pass


def pump(d, t=30):
    end = time.time() + t
    while (d._tasks or QgsApplication.taskManager().countActiveTasks()) and time.time() < end:
        app.processEvents(); time.sleep(0.02)
    for _ in range(20):
        app.processEvents()


proj_dir = tempfile.mkdtemp()
QgsProject.instance().setFileName(_os.path.join(proj_dir, "site.qgz"))

d = dockmod.GlobeTrotterDock(Iface())
pump(d)
print("default folder:", d.out_dir.filePath() == _os.path.join(proj_dir, "GlobeTrotter"))
print("sources:", d.src_info.text())

# 1 — area at the top of the tab
lay = d.tabs.widget(0).layout()
print("first widget is Area:", lay.itemAt(0).widget().title())

d.set_area(QgsRectangle(-63.55, 44.70, -63.50, 44.74), QgsCoordinateReferenceSystem("EPSG:4326"))
d.max_cloud.setValue(30)

# 2 — search everything (6 catalogs x 2 collections; 'naip' fails in the fake)
seen = []
d.search_btn.set_progress = (lambda orig: (lambda p, text=None: (seen.append(round(p)), orig(p, text))))(d.search_btn.set_progress)
d.run_search(); pump(d)
print("search button showed progress:", len(seen) > 1, "| back to idle:", d.search_btn.text())
print("status:", d.status.text())
# 4 — results grouped by catalog with counts, all ticked
cb = d.result_catalogs
print("result catalogs:", [cb.itemText(i) for i in range(cb.count())])
print("rows (all catalogs):", d.table.rowCount())
# 5 — Type column
hdr = [d.table.horizontalHeaderItem(i).text() for i in range(d.table.columnCount())]
print("columns:", hdr)
print("row0:", [d.table.item(0, c).text() if d.table.item(0, c) else d.table.cellWidget(0, c).currentText()
                for c in range(1, len(hdr))])
cb.setItemCheckState(0, dockmod.UNCHECKED); app.processEvents()
print("rows after unticking one catalog:", d.table.rowCount())

# Sources tab: untick a whole catalog and a collection -> fewer search jobs
top0 = d.tree.topLevelItem(0)
before = len(d.store.search_jobs(d.bbox_4326()))
top0.setCheckState(0, dockmod.UNCHECKED)
top1 = d.tree.topLevelItem(1); top1.child(0).setCheckState(0, dockmod.UNCHECKED)
print("search jobs:", before, "->", len(d.store.search_jobs(d.bbox_4326())), "| children greyed:", top0.child(0).isDisabled())
top0.setCheckState(0, dockmod.CHECKED); top1.child(0).setCheckState(0, dockmod.CHECKED)

# Satellite info still finds its column
d.table.selectRow(0); d.show_selected_satellite(); pump(d)
print("satellite tab:", d.tabs.currentIndex() == 2, "Sentinel-2B" in d.sat_card.toHtml())
d.tabs.setCurrentIndex(0)

# 6 + 7 — download into <project>/GlobeTrotter (created), button shows progress
ns = {"__file__": ROOT + "/tests/test_export.py"}
exec(open(ROOT + "/tests/test_export.py").read().split("info = gdal.Info")[0], ns)
src = ns["src"]
item = fake.s2_item(1, 5); item["assets"]["visual"]["href"] = src
d.results = {d.store.catalogs[0]["url"]: [item]}; d._fill_result_catalogs()
d.table.item(0, dockmod.C_CHK).setCheckState(dockmod.CHECKED)
d.out_crs.setCrs(QgsCoordinateReferenceSystem("EPSG:2961")); d.keep_crs.setChecked(False); d.fmt_cad.setChecked(True)
texts = []
d.dl_btn.set_progress = (lambda orig: (lambda p, text=None: (texts.append(text), orig(p, text))))(d.dl_btn.set_progress)
d.download_checked(); pump(d, 60)
out = _os.path.join(proj_dir, "GlobeTrotter")
print("download status:", d.status.text())
print("files in project/GlobeTrotter:", sorted(_os.listdir(out)) if _os.path.isdir(out) else "missing")
print("download button text while running:", [t for t in texts if t][-1:] , "| idle:", d.dl_btn.text())
d.stream_checked(); pump(d); print("stream:", d.status.text()[:40])
d.add_footprints(); print("layers:", sorted(l.name() for l in QgsProject.instance().mapLayers().values())[:3])

# folder follows the project unless the user picked another one
other = tempfile.mkdtemp(); QgsProject.instance().setFileName(_os.path.join(other, "b.qgz")); app.processEvents()
print("folder follows project:", d.out_dir.filePath() == _os.path.join(other, "GlobeTrotter"))
d.out_dir.setFilePath("/tmp/mine"); QgsProject.instance().setFileName(_os.path.join(proj_dir, "c.qgz")); app.processEvents()
print("user choice kept:", d.out_dir.filePath() == "/tmp/mine")

d.src_filter.setText("naip")
vis = [top0.child(j).text(1) for j in range(top0.childCount()) if not top0.child(j).isHidden()]
print("filter naip ->", vis)
d.unload(); print("unload ok")
app.exitQgis()
