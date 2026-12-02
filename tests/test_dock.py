"""Drives the redesigned GlobeTrotter dock headlessly in QGIS against fake catalogs and data services."""
import os as _os, sys as _sys, tempfile, time
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_sys.path.insert(0, ROOT + "/tests"); _sys.path.insert(0, ROOT)
_os.environ["QT_QPA_PLATFORM"] = "offscreen"
_os.environ["QGIS_CUSTOM_CONFIG_PATH"] = tempfile.mkdtemp()
from qgis.core import QgsApplication, QgsProject, QgsRectangle, QgsCoordinateReferenceSystem, QgsVectorLayer
app = QgsApplication([], True); app.initQgis()
from qgis.gui import QgsMapCanvas
from qgis.PyQt.QtWidgets import QMainWindow
import fake
from fake import FakeHttp
from census_fake import CensusHttp, chsp_zip
from property_fake import PropertyHttp
from nsgi_fake import NsgiHttp
from nrcan_fake import NrcanHttp
from geoca_fake import GeoHttp
from nsprov_fake import NsProvHttp
import functools, http.server, threading
from osgeo import gdal
_pc = tempfile.mkdtemp()
_d = _os.path.join(_pc, "pointclouds_nuagespoints/HC/Halifax_County_Inland_2018")
_os.makedirs(_d)
for _i in range(3):
    open(_os.path.join(_d, f"CF1114{_i}_2018_PointCloud_CGVD2013.copc.laz"), "wb").write(_os.urandom(300000 + _i))
_srv = http.server.ThreadingHTTPServer(("127.0.0.1", 8766), functools.partial(http.server.SimpleHTTPRequestHandler, directory=_pc))
_srv.RequestHandlerClass.log_message = lambda *a: None
threading.Thread(target=_srv.serve_forever, daemon=True).start()
import globetrotter.dock as dockmod
import globetrotter.tab_search as searchmod
import globetrotter.tab_sources as sourcesmod
from globetrotter.widgets import CHECKED, UNCHECKED, USER

S, C, P, N = FakeHttp(), CensusHttp(n=40), PropertyHttp(nb=300, ns=25), NsgiHttp(wet_lines=50)
R = NrcanHttp(extents=12, tiles=3)
G = GeoHttp(hrm_permits=40)
V = NsProvHttp()


class Mixed:  # routes each request to the right fake service
    def get_json(self, url):
        if "statcan" in url:
            return C.get_json(url)
        if "GeoNB" in url or "thedatazone" in url:
            return P.get_json(url)
        if "nsgiwa" in url and ("NSTDB_10k_Water" in url or "LIDAR_ELEVATION" in url):
            return N.get_json(url)
        if "nsgiwa" in url:
            return V.get_json(url)
        if any(k in url for k in ("gsc_", "chn_en", "maps-cartes.ec.gc.ca", "api.weather.gc.ca", "arcgis.com/sharing",
                                  "services2.arcgis.com/11XBiaBYA9Ep0yNJ", "found.example")):
            return G.get_json(url)
        if "maps-cartes.services.geo.ca" in url:
            return R.get_json(url)
        return S.get_json(url)

    def post_json(self, url, body): return S.post_json(url, body)
    def get_text(self, url, accept=None): return C.get_text(url, accept)
    def get_bytes(self, url): return V.get_bytes(url) if "nsgiwa" in url else chsp_zip()


for mod in (dockmod, searchmod, sourcesmod):
    mod.QgisHttp = lambda *a, **k: Mixed()

win = QMainWindow(); canvas = QgsMapCanvas(); win.setCentralWidget(canvas)
canvas.setDestinationCrs(QgsCoordinateReferenceSystem("EPSG:3857"))


class Iface:
    def mapCanvas(self): return canvas
    def activeLayer(self): return None
    def mainWindow(self): return win


def pump(d, t=60):
    end = time.time() + t
    while (d._tasks or QgsApplication.taskManager().countActiveTasks()) and time.time() < end:
        app.processEvents(); time.sleep(0.02)
    for _ in range(20):
        app.processEvents()


def walk(tree):
    out = []
    def rec(it, depth):
        out.append((depth, it))
        for j in range(it.childCount()):
            rec(it.child(j), depth + 1)
    for i in range(tree.topLevelItemCount()):
        rec(tree.topLevelItem(i), 0)
    return out


proj = tempfile.mkdtemp(); QgsProject.instance().setFileName(_os.path.join(proj, "site.qgz"))
d = dockmod.GlobeTrotterDock(Iface()); pump(d)
print("tabs:", [d.tabs.tabText(i) for i in range(d.tabs.count())])
print("category boxes:", list(d.cat_boxes), "| gears:", list(d.cat_gears))
print("download collapsed:", not d.dl_options.isVisibleTo(d), "| summary:", d.dl_summary.text()[:60])

# ---------------- Sources tab: grouped by category, census/property inside
tops = [d.tree.topLevelItem(i).text(0) for i in range(d.tree.topLevelItemCount())]
print("sources categories:", tops)
people = d.tree.topLevelItem(6)
print("people sources:", [people.child(j).text(0) for j in range(people.childCount())])
print("census panel present:", d.tree.itemWidget(people.child(0).child(0), 0) is not None)

# ---------------- search everything around Halifax
d.set_area(QgsRectangle(-63.6, 44.6, -63.5, 44.7), QgsCoordinateReferenceSystem("EPSG:4326"))
d.max_cloud.setValue(100)
d.run_search(); pump(d)
print("status:", d.status.text())
rows = walk(d.results)
for depth, it in rows:
    if depth <= 1:
        print("  " * depth + "-", it.text(0), "|", " | ".join(it.text(c) for c in range(1, 7) if it.text(c)))
print("category counts:", [cb.text() for cb in d.cat_boxes.values()])

# collection row: scenes deduplicated across the 6 fake catalogs, collapsed to 3 + "Show N more"
s2 = next(it for depth, it in rows if depth == 1 and it.text(0).startswith("Sentinel-2"))
kids = [s2.child(j) for j in range(s2.childCount())]
print("S2 children:", [(k.text(0), k.text(5), k.isHidden()) for k in kids])
d.newest_only.setChecked(True)
print("newest only visible:", [k.text(0) for k in kids if not k.isHidden()])
d.newest_only.setChecked(False)
d.res_filter.setText("20261103"); print("filter '20261103':", [k.text(0) for k in kids if not k.isHidden()]); d.res_filter.setText("")

# checking a collection checks its visible scenes; button counts them
s2.setCheckState(0, CHECKED); app.processEvents()
print("checked:", len(d._checked_rows()), "|", d.dl_btn.text(), "| parent state:", s2.parent().checkState(0))
s2.setCheckState(0, UNCHECKED)

# right-click actions
first = kids[0]
d._zoom_to([d._entry(first)["item"]]); print("zoomed:", round(canvas.extent().width()) > 0)
d.open_satellite(first.data(4, USER)); print("satellite tab:", d.tabs.currentWidget() is d.sat_tab, "Sentinel-2B" in d.sat_card.toHtml()); d.tabs.setCurrentIndex(0)
d.open_category("people"); print("gear opens Sources:", d.tabs.currentWidget() is d.sources_tab); d.tabs.setCurrentIndex(0)

# ---------------- download: one scene (local file standing in for a COG) + census + CHSP + NS property
ns = {"__file__": ROOT + "/tests/test_export.py"}
exec(open(ROOT + "/tests/test_export.py").read().split("info = gdal.Info")[0], ns)
d._entry(first)["item"]["assets"]["visual"]["href"] = ns["src"]
first.setCheckState(0, CHECKED)
for depth, it in walk(d.results):
    if (it.data(0, USER) or ("",))[0] == "special":
        it.setCheckState(0, CHECKED)
d.out_crs.setCrs(QgsCoordinateReferenceSystem("EPSG:2961"))
print("about to download:", d.dl_btn.text())
d.download_checked(); pump(d, 90)
out = _os.path.join(proj, "GlobeTrotter")
print("download status:", d.status.text())
print("files:", sorted(_os.listdir(out)))
g = QgsVectorLayer(_os.path.join(out, "Census_2021_Dissemination_areas.gpkg"), "g", "ogr")
print("census gpkg:", g.featureCount(), g.crs().authid(), [f.name() for f in g.fields()][:6])
c = QgsVectorLayer(_os.path.join(out, "Median_assessed_value_by_municipality_CHSP.gpkg"), "c", "ogr")
print("chsp gpkg:", [(f["name"], f["median_latest"], f["change_pct"]) for f in c.getFeatures()])
w = QgsVectorLayer(_os.path.join(out, "NS_water_Rivers_streams_shoreline.gpkg"), "w", "ogr")
print("ns water gpkg:", w.isValid(), w.featureCount(), w.crs().authid())
li = QgsVectorLayer(_os.path.join(out, "NS_lidar_tiles_DataLocator_index.gpkg"), "li", "ogr")
print("ns lidar gpkg:", li.isValid(), sorted({f["product_code"] for f in li.getFeatures()}))
pcs = sorted(_os.listdir(_os.path.join(out, "Point_clouds", "Halifax_County_Inland_2018")))
print("point clouds:", pcs, [_os.path.getsize(_os.path.join(out, "Point_clouds", "Halifax_County_Inland_2018", f)) for f in pcs])
fe = QgsVectorLayer(_os.path.join(out, "NRCan_flood_Flood_extents_mapped_from_satellite_2005_now.gpkg"), "fe", "ogr")
print("flood extents gpkg:", fe.isValid(), fe.featureCount())
print("nfhdl gpkg:", _os.path.exists(_os.path.join(out, "NRCan_flood_Flood_hazard_map_inventory_NFHDL.gpkg")))
print("hrm permits gpkg:", QgsVectorLayer(_os.path.join(out, "Permits_Halifax_HRM.gpkg"), "p", "ogr").featureCount(),
      "| hrm zoning:", QgsVectorLayer(_os.path.join(out, "Zoning_Halifax_HRM.gpkg"), "z", "ogr").featureCount())
print("hydro gpkg:", QgsVectorLayer(_os.path.join(out, "Hydrometric_stations_peak_flows_stations.gpkg"), "h", "ogr").featureCount())
nsr = sorted(_os.listdir(_os.path.join(out, "NS_raster_maps")))
print("ns rasters:", nsr, [gdal.Open(_os.path.join(out, "NS_raster_maps", f)).RasterXSize for f in nsr])
print("ns parcels gpkg:", QgsVectorLayer(_os.path.join(out, "NS_property_parcels_addresses_survey_control_Property_parcels_NSPRD_PID.gpkg"), "p", "ogr").featureCount())
print("layers on map:", sorted(l.name() for l in QgsProject.instance().mapLayers().values()))

# ---------------- untick categories: only imagery searched
for k, cb in d.cat_boxes.items():
    cb.setChecked(k == "imagery")
d.run_search(); pump(d)
print("imagery only ->", [d.results.topLevelItem(i).text(0) for i in range(d.results.topLevelItemCount())])
print("select-all box:", d.cat_all.isChecked())

# ---------------- Sources tab: untick a source, its category shows partial; untick property category
prop = d.tree.topLevelItem(7)
prop.setCheckState(0, UNCHECKED); app.processEvents()
print("property sources off:", not d.store.special_included("nb"), not d.store.special_included("ns"))
d.src_filter.setText("census"); vis = [t for depth, t in walk(d.tree) if depth == 1 and not t.isHidden()]
print("filter 'census':", [t.text(0) for t in vis])
# "Show N more": 8 scenes -> 3 shown, then all after clicking
d.stac_results = {d.store.catalogs[0]["url"]: [fake.s2_item(i, 5) for i in range(1, 9)]}
d.special_results, d.special_skipped = {}, {}
d._build_results()
col = d.results.topLevelItem(0).child(0)
kids = [col.child(j) for j in range(col.childCount())]
more = kids[-1]
print("before:", sum(not k.isHidden() for k in kids[:-1]), "shown |", more.text(0), "| hidden:", more.isHidden())
d._results_clicked(more, 0)
print("after:", sum(not k.isHidden() for k in kids[:-1]), "shown | more hidden:", more.isHidden())
for k in ("nswater", "nslidar", "municipal", "hydrometric"):
    w = d._special_panel(k); boxes = w.findChildren(sourcesmod.QCheckBox)
    boxes[-1].setChecked(not boxes[-1].isChecked())
    print(k, "panel:", len(boxes), "options, saved:", d.store.special_settings(k))
d.unload(); print("unload ok")
app.exitQgis()
