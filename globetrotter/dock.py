"""The GlobeTrotter dock: Search, Sources and Satellites tabs plus the shared area, settings and task plumbing."""
import math
import os

from qgis.core import (QgsApplication, QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsGeometry,
                       QgsProject, QgsRectangle, QgsSettings, QgsVectorLayer)
from qgis.gui import QgsMapToolExtent, QgsRubberBand
from qgis.PyQt.QtGui import QColor
from qgis.PyQt.QtWidgets import QDockWidget, QTabWidget

from . import satellites, stac
from .net import QgisHttp
from .sources import SourceStore
from .tab_satellites import SatellitesTab
from .tab_search import SearchTab
from .tab_sources import SourcesTab
from .tasks import FuncTask
from .widgets import POLYGON, SETTINGS, WGS84

# Kept for anything importing these names from the old single-file dock.
from .widgets import CHECKED, UNCHECKED, USER
_REEXPORTED = (CHECKED, UNCHECKED, USER)


class GlobeTrotterDock(SearchTab, SourcesTab, SatellitesTab, QDockWidget):
    def __init__(self, iface):
        QDockWidget.__init__(self, "GlobeTrotter")
        self.setObjectName("GlobeTrotterDock")
        self.iface = iface
        self.canvas = iface.mapCanvas()
        self.http = QgisHttp()
        self.signer = stac.Signer(self.http)
        store_path = os.path.join(QgsApplication.qgisSettingsDirPath(), "globetrotter", "sources.json")
        self.store = SourceStore(store_path)
        self.orbits = satellites.OrbitCache(self.store.data)
        self.stac_results, self.special_results, self.special_skipped = {}, {}, {}
        self.special_settings_used = {}
        self._groups = {}
        self._filling = False
        self.area_rect, self.area_crs = None, None
        self._tasks = set()
        self._prev_tool = None
        self.band = QgsRubberBand(self.canvas, POLYGON)
        self.band.setColor(QColor(255, 120, 0, 60))
        self.band.setStrokeColor(QColor(255, 120, 0))
        self.band.setWidth(2)

        self.tabs = QTabWidget()
        self.search_tab = self._build_search_tab()
        self.sources_tab = self._build_sources_tab()
        self.sat_tab = self._build_satellites_tab()
        self.tabs.addTab(self.search_tab, "Search")
        self.tabs.addTab(self.sources_tab, "Sources")
        self.tabs.addTab(self.sat_tab, "Satellites")
        self.setWidget(self.tabs)

        self._load_settings()
        self._fill_sources_tree()
        self._update_dl_summary()
        self.auto_refresh()

    # ====================================================================== settings
    def _load_settings(self):
        s = QgsSettings()
        crs = s.value(SETTINGS + "out_crs", "")
        if crs:
            self.out_crs.setCrs(QgsCoordinateReferenceSystem(crs))
        self.fmt_cad.setChecked(s.value(SETTINGS + "fmt_cad", False, type=bool))
        self.keep_crs.setChecked(s.value(SETTINGS + "keep_crs", False, type=bool))
        self.max_cloud.setValue(s.value(SETTINGS + "max_cloud", 30, type=int))
        self._dir_overridden = False
        self._apply_default_out_dir()
        QgsProject.instance().homePathChanged.connect(self._project_changed)

    def _save_settings(self):
        s = QgsSettings()
        s.setValue(SETTINGS + "out_crs", self.out_crs.crs().authid() or self.out_crs.crs().toWkt())
        s.setValue(SETTINGS + "fmt_cad", self.fmt_cad.isChecked())
        s.setValue(SETTINGS + "keep_crs", self.keep_crs.isChecked())
        s.setValue(SETTINGS + "max_cloud", self.max_cloud.value())

    @staticmethod
    def default_out_dir():
        """<project folder>/GlobeTrotter; for an unsaved project, ~/GlobeTrotter."""
        home = QgsProject.instance().homePath()
        return os.path.join(home or os.path.expanduser("~"), "GlobeTrotter")

    def _apply_default_out_dir(self):
        self._setting_dir = True
        self.out_dir.setFilePath(self.default_out_dir())
        self._setting_dir = False

    def _out_dir_edited(self, path):
        if not getattr(self, "_setting_dir", False):
            self._dir_overridden = os.path.normpath(path or "") != os.path.normpath(self.default_out_dir())

    def _project_changed(self, *_):
        if not self._dir_overridden:
            self._apply_default_out_dir()

    # ====================================================================== tasks
    def _start(self, desc, fn, done, button=None, label=None):
        """Run fn in the background; if a ProgressButton is given it shows the progress and is locked."""
        def wrapped(ok, result, err):
            self._tasks.discard(task)
            if button is not None:
                button.reset()
                self._lock(False)
            done(ok, result, err)

        task = FuncTask(desc, fn, wrapped)
        if button is not None:
            self._lock(True)
            button.set_progress(0, label(0) if label else None)
            task.progressChanged.connect(lambda p: button.set_progress(p, label(p) if label else None))
        self._tasks.add(task)
        QgsApplication.taskManager().addTask(task)
        return task

    def _lock(self, on):
        self.search_btn.setEnabled(not on)
        self.dl_btn.setEnabled(not on)
        self.cancel_btn.setEnabled(on)

    def cancel_tasks(self):
        for t in list(self._tasks):
            t.cancel()

    def set_status(self, text):
        self.status.setText(text or "")
        self.status.setVisible(bool(text))

    def _fail(self, what, err):
        self.set_status(f"{what} failed. See the GlobeTrotter tab in the Log Messages panel.")
        from qgis.core import QgsMessageLog
        QgsMessageLog.logMessage(err or "cancelled", "GlobeTrotter")

    # ====================================================================== area
    def draw_area(self):
        tool = QgsMapToolExtent(self.canvas)
        self._prev_tool = self.canvas.mapTool()

        def got(rect):
            self.set_area(rect, self.canvas.mapSettings().destinationCrs())
            if self._prev_tool:
                self.canvas.setMapTool(self._prev_tool)
        tool.extentChanged.connect(got)
        self._extent_tool = tool
        self.canvas.setMapTool(tool)
        self.set_status("Drag a rectangle on the map.")

    def area_from_canvas(self):
        self.set_area(self.canvas.extent(), self.canvas.mapSettings().destinationCrs())

    def area_from_layer(self):
        lyr = self.iface.activeLayer()
        if lyr is None:
            self.set_status("Select a layer in the Layers panel first.")
            return
        rect = lyr.boundingBoxOfSelected() if isinstance(lyr, QgsVectorLayer) and lyr.selectedFeatureCount() else lyr.extent()
        self.set_area(rect, lyr.crs())

    def set_area(self, rect, crs):
        if rect is None or rect.isEmpty():
            return
        self.area_rect, self.area_crs = QgsRectangle(rect), QgsCoordinateReferenceSystem(crs)
        self.band.reset(POLYGON)
        tr = QgsCoordinateTransform(self.area_crs, self.canvas.mapSettings().destinationCrs(), QgsProject.instance())
        g = QgsGeometry.fromRect(self.area_rect)
        g.transform(tr)
        self.band.setToGeometry(g, None)
        b = self.bbox_4326()
        km_w = (b[2] - b[0]) * 111.32 * max(0.01, abs(math.cos(math.radians((b[1] + b[3]) / 2))))
        km_h = (b[3] - b[1]) * 110.57
        self.set_status(f"Area set (≈ {km_w:.1f} × {km_h:.1f} km). Press Search." if km_w < 400 else
                        f"Area set (≈ {km_w:.0f} × {km_h:.0f} km). Large areas take longer to search.")

    def bbox_4326(self):
        tr = QgsCoordinateTransform(self.area_crs, WGS84, QgsProject.instance())
        r = tr.transformBoundingBox(self.area_rect)
        return [r.xMinimum(), r.yMinimum(), r.xMaximum(), r.yMaximum()]

    # ====================================================================== cleanup
    def closeEvent(self, e):
        self.band.reset(POLYGON)
        self._save_settings()
        super().closeEvent(e)

    def unload(self):
        self.cancel_tasks()
        self.band.reset(POLYGON)
        self.canvas.scene().removeItem(self.band)
        try:
            QgsProject.instance().homePathChanged.disconnect(self._project_changed)
        except (TypeError, RuntimeError):
            pass
