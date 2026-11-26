import csv
import json
import os
import tempfile
import time

from osgeo import ogr
from qgis.core import (
    Qgis, QgsApplication, QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsFeature, QgsField,
    QgsFillSymbol, QgsGeometry, QgsProject, QgsRasterLayer, QgsRectangle, QgsSettings, QgsVectorLayer,
    QgsWkbTypes,
)
from qgis.gui import (QgsCheckableComboBox, QgsFileWidget, QgsMapToolExtent, QgsProjectionSelectionWidget,
                      QgsRubberBand)
from qgis.PyQt.QtCore import QDate, Qt
from qgis.PyQt.QtGui import QColor, QFont, QPainter
from qgis.PyQt.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDateEdit, QDialog, QDialogButtonBox, QDockWidget,
    QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMessageBox, QPushButton, QSpinBox, QSplitter,
    QTableWidget, QTableWidgetItem, QTabWidget, QTextBrowser, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from . import earthdata, export, satellites, stac
from .net import QgisHttp, qt_map
from .sources import SourceStore
from .tasks import FuncTask


def _e(owner, *names):
    """Qt5/Qt6-safe enum lookup: _e(Qt, 'UserRole', 'ItemDataRole.UserRole')."""
    for n in names:
        obj = owner
        try:
            for part in n.split("."):
                obj = getattr(obj, part)
            return obj
        except AttributeError:
            continue
    raise AttributeError(names)


USER = _e(Qt, "UserRole", "ItemDataRole.UserRole")
CHECKED = _e(Qt, "Checked", "CheckState.Checked")
UNCHECKED = _e(Qt, "Unchecked", "CheckState.Unchecked")
CHECKABLE = _e(Qt, "ItemIsUserCheckable", "ItemFlag.ItemIsUserCheckable")
VERTICAL = _e(Qt, "Vertical", "Orientation.Vertical")
SELECT_ROWS = _e(QAbstractItemView, "SelectRows", "SelectionBehavior.SelectRows")
NO_EDIT = _e(QAbstractItemView, "NoEditTriggers", "EditTrigger.NoEditTriggers")
STRETCH = _e(QHeaderView, "Stretch", "ResizeMode.Stretch")
TO_CONTENTS = _e(QHeaderView, "ResizeToContents", "ResizeMode.ResizeToContents")
# QGIS 3.30+ and 4.x use Qgis.GeometryType; older 3.x only has QgsWkbTypes.
POLYGON = Qgis.GeometryType.Polygon if hasattr(Qgis, "GeometryType") else QgsWkbTypes.PolygonGeometry
# QGIS 3.36+ and 4.x use Qgis.CrsWktVariant; older 3.x has the enum on the CRS class.
WKT_GDAL = (Qgis.CrsWktVariant.PreferredGdal if hasattr(Qgis, "CrsWktVariant")
            else QgsCoordinateReferenceSystem.WKT_PREFERRED_GDAL)
DIR_MODE = _e(QgsFileWidget, "GetDirectory", "StorageMode.GetDirectory")
WGS84 = QgsCoordinateReferenceSystem("EPSG:4326")
SETTINGS = "globetrotter/"


def _field(name, kind):
    """QgsField that works on QGIS 3.22+ (QVariant types) and QGIS 3.38+/4.x (QMetaType types)."""
    if Qgis.QGIS_VERSION_INT >= 33800:
        from qgis.PyQt.QtCore import QMetaType
        t = QMetaType.Type
        return QgsField(name, t.QString if kind is str else t.Double)
    from qgis.PyQt.QtCore import QVariant
    return QgsField(name, QVariant.String if kind is str else QVariant.Double)


def _num_item(value, fmt="{:.1f}"):
    it = QTableWidgetItem()
    if isinstance(value, (int, float)):
        it.setData(_e(Qt, "DisplayRole", "ItemDataRole.DisplayRole"), float(fmt.format(value)))
    return it


COLS = ["", "Date", "Collection", "Type", "Satellite", "Cloud %", "Pixel m", "Asset", "Item"]
C_CHK, C_DATE, C_COL, C_TYPE, C_SAT, C_CLOUD, C_GSD, C_ASSET, C_ITEM = range(len(COLS))
ALIGN_CENTER = _e(Qt, "AlignCenter", "AlignmentFlag.AlignCenter")


class ProgressButton(QPushButton):
    """A button that fills from left to right while its job runs, showing the percentage."""

    def __init__(self, idle_text):
        super().__init__(idle_text)
        self.idle_text = idle_text
        self._pct = None
        self.setMinimumHeight(26)

    def set_progress(self, pct, text=None):
        self._pct = max(0.0, min(100.0, float(pct)))
        self.setText(text or f"{self.idle_text}… {self._pct:.0f}%")
        self.update()

    def reset(self):
        self._pct = None
        self.setText(self.idle_text)
        self.update()

    def busy(self):
        return self._pct is not None

    def paintEvent(self, e):
        super().paintEvent(e)
        if self._pct is None:
            return
        p = QPainter(self)
        r = self.rect().adjusted(2, 2, -2, -2)
        fill = QColor(self.palette().highlight().color())
        fill.setAlpha(170)
        p.fillRect(r.x(), r.y(), int(r.width() * self._pct / 100), r.height(), fill)
        p.setPen(self.palette().buttonText().color())
        p.drawText(self.rect(), ALIGN_CENTER, self.text())
        p.end()


class GlobeTrotterDock(QDockWidget):
    def __init__(self, iface):
        super().__init__("GlobeTrotter")
        self.setObjectName("GlobeTrotterDock")
        self.iface = iface
        self.canvas = iface.mapCanvas()
        self.http = QgisHttp()
        self.signer = stac.Signer(self.http)
        store_path = os.path.join(QgsApplication.qgisSettingsDirPath(), "globetrotter", "sources.json")
        self.store = SourceStore(store_path)
        self.rows = []      # [(catalog_url, item)] from the last search
        self.results = {}   # {catalog_url: [items]}
        self._filling = False
        self.area_rect, self.area_crs = None, None
        self._tasks = set()
        self._prev_tool = None
        self.band = QgsRubberBand(self.canvas, POLYGON)
        self.band.setColor(QColor(255, 120, 0, 60))
        self.band.setStrokeColor(QColor(255, 120, 0))
        self.band.setWidth(2)

        tabs = QTabWidget()
        tabs.addTab(self._build_search_tab(), "Search")
        tabs.addTab(self._build_sources_tab(), "Sources")
        tabs.addTab(self._build_satellites_tab(), "Satellites")
        self.orbits = satellites.OrbitCache(self.store.data)
        self.tabs = tabs
        self.setWidget(tabs)

        self._load_settings()
        self._fill_sources_tree()
        self.auto_refresh()

    # ====================================================================== UI: search tab
    def _build_search_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)

        # 1 — Area first
        area = QGroupBox("Area")
        al = QVBoxLayout(area)
        self.area_label = QLabel("No area set")
        self.area_label.setWordWrap(True)
        al.addWidget(self.area_label)
        ab = QHBoxLayout()
        for text, fn in (("Draw rectangle", self.draw_area), ("Map extent", self.area_from_canvas),
                         ("Layer / selection", self.area_from_layer)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            ab.addWidget(b)
        al.addLayout(ab)
        lay.addWidget(area)

        filt = QFormLayout()
        dates = QHBoxLayout()
        self.any_date = QCheckBox("Any date")
        self.date_from = QDateEdit(QDate.currentDate().addMonths(-1))
        self.date_to = QDateEdit(QDate.currentDate())
        for d in (self.date_from, self.date_to):
            d.setCalendarPopup(True)
            d.setDisplayFormat("yyyy-MM-dd")
        self.any_date.toggled.connect(lambda on: (self.date_from.setEnabled(not on), self.date_to.setEnabled(not on)))
        dates.addWidget(self.date_from, 1)
        dates.addWidget(QLabel("to"))
        dates.addWidget(self.date_to, 1)
        dates.addWidget(self.any_date)
        filt.addRow("Dates", dates)
        nums = QHBoxLayout()
        self.max_cloud = QSpinBox()
        self.max_cloud.setRange(0, 100)
        self.max_cloud.setValue(30)
        self.max_cloud.setSuffix(" % cloud max")
        self.max_items = QSpinBox()
        self.max_items.setRange(1, 2000)
        self.max_items.setValue(100)
        self.max_items.setSuffix(" per collection")
        nums.addWidget(self.max_cloud, 1)
        nums.addWidget(self.max_items, 1)
        filt.addRow("Limits", nums)
        lay.addLayout(filt)

        # 2 + 3 — one Search button that is also the progress bar; searches every ticked source
        sb = QHBoxLayout()
        self.search_btn = ProgressButton("Search")
        self.search_btn.setToolTip("Searches every catalog and collection ticked in the Sources tab")
        self.search_btn.clicked.connect(self.run_search)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self.cancel_tasks)
        sb.addWidget(self.search_btn, 1)
        sb.addWidget(self.cancel_btn)
        lay.addLayout(sb)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setVisible(False)
        lay.addWidget(self.status)

        # 4 — which catalogs' results to show
        cr = QHBoxLayout()
        cr.addWidget(QLabel("Catalog"))
        self.result_catalogs = QgsCheckableComboBox()
        self.result_catalogs.setDefaultText("Search to see which catalogs have data here")
        # dataChanged also fires for programmatic changes (checkedItemsChanged doesn't on every QGIS version)
        self.result_catalogs.model().dataChanged.connect(self._result_catalogs_changed)
        cr.addWidget(self.result_catalogs, 1)
        lay.addLayout(cr)

        split = QSplitter(VERTICAL)
        # 5 — Type column
        self.table = QTableWidget(0, len(COLS))
        self.table.setHorizontalHeaderLabels(COLS)
        self.table.setSelectionBehavior(SELECT_ROWS)
        self.table.setEditTriggers(NO_EDIT)
        self.table.verticalHeader().setVisible(False)
        hh = self.table.horizontalHeader()
        for i in range(len(COLS) - 1):
            hh.setSectionResizeMode(i, TO_CONTENTS)
        hh.setSectionResizeMode(len(COLS) - 1, STRETCH)
        split.addWidget(self.table)

        bottom = QWidget()
        bl = QVBoxLayout(bottom)
        bl.setContentsMargins(0, 0, 0, 0)
        acts = QHBoxLayout()
        for text, fn in (("Check all", lambda: self._check_all(True)), ("None", lambda: self._check_all(False)),
                         ("Footprints", self.add_footprints), ("Satellite info", self.show_selected_satellite),
                         ("Add to map (stream)", self.stream_checked)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            acts.addWidget(b)
        bl.addLayout(acts)

        dl = QGroupBox("Download")
        dlf = QFormLayout(dl)
        self.out_dir = QgsFileWidget()
        self.out_dir.setStorageMode(DIR_MODE)
        self.out_dir.setToolTip("Defaults to a GlobeTrotter folder inside the current project's folder")
        self.out_dir.fileChanged.connect(self._out_dir_edited)
        dlf.addRow("Folder", self.out_dir)
        self.out_crs = QgsProjectionSelectionWidget()
        self.out_crs.setCrs(QgsProject.instance().crs())
        dlf.addRow("Output CRS", self.out_crs)
        opts = QHBoxLayout()
        self.keep_crs = QCheckBox("Keep source CRS")
        self.keep_crs.toggled.connect(lambda on: self.out_crs.setEnabled(not on))
        self.clip = QCheckBox("Clip to area")
        self.clip.setChecked(True)
        self.resample = QComboBox()
        self.resample.addItems(["bilinear", "cubic", "near", "lanczos", "average"])
        opts.addWidget(self.keep_crs)
        opts.addWidget(self.clip)
        opts.addStretch(1)
        opts.addWidget(QLabel("Resample"))
        opts.addWidget(self.resample)
        dlf.addRow(opts)
        fmts = QHBoxLayout()
        self.fmt_tif = QCheckBox("GeoTIFF (QGIS, Civil 3D, Map 3D)")
        self.fmt_tif.setChecked(True)
        self.fmt_cad = QCheckBox("JPEG + world file + .scr (AutoCAD)")
        self.add_dl = QCheckBox("Add to map")
        self.add_dl.setChecked(True)
        fmts.addWidget(self.fmt_tif)
        fmts.addWidget(self.fmt_cad)
        fmts.addWidget(self.add_dl)
        dlf.addRow(fmts)
        # 7 — Download button that is also the progress bar
        self.dl_btn = ProgressButton("Download checked")
        self.dl_btn.clicked.connect(self.download_checked)
        dlf.addRow(self.dl_btn)
        bl.addWidget(dl)
        split.addWidget(bottom)
        lay.addWidget(split, 1)
        return w

    # ====================================================================== UI: sources tab
    def _build_sources_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        self.src_info = QLabel("")
        self.src_info.setWordWrap(True)
        lay.addWidget(self.src_info)
        self.src_filter = QLineEdit()
        self.src_filter.setPlaceholderText("Search all sources: name, id, description, keyword")
        self.src_filter.textChanged.connect(self._filter_sources_tree)
        lay.addWidget(self.src_filter)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Source / collection", "ID", "From", "To", "Pixel m", "License"])
        self.tree.setSortingEnabled(True)
        self.tree.itemChanged.connect(self._tree_check_changed)
        lay.addWidget(self.tree, 1)
        tick = QHBoxLayout()
        tick.addWidget(QLabel("Ticked sources are searched. Bold = new since last refresh."), 1)
        for text, on in (("Tick shown", True), ("Untick shown", False)):
            b = QPushButton(text)
            b.setToolTip("Applies to the collections the search box is showing")
            b.clicked.connect(lambda _=False, on=on: self._tick_shown(on))
            tick.addWidget(b)
        lay.addLayout(tick)

        r1 = QHBoxLayout()
        for text, fn in (("Refresh now", lambda: self.refresh_sources(force=True)),
                         ("Add catalog URL…", self.add_catalog),
                         ("Remove catalog", self.remove_catalog)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            r1.addWidget(b)
        lay.addLayout(r1)
        r2 = QHBoxLayout()
        b = QPushButton("Discover more catalogs…")
        b.setToolTip("Lists public STAC APIs from stacindex.org so you can add them")
        b.clicked.connect(self.discover)
        r2.addWidget(b)
        b = QPushButton("Export list (CSV)")
        b.clicked.connect(self.export_sources_csv)
        r2.addWidget(b)
        self.nasa_btn = QPushButton()
        self.nasa_btn.clicked.connect(self.nasa_login_dialog)
        r2.addWidget(self.nasa_btn)
        self._update_nasa_btn()
        self.refresh_days = QSpinBox()
        self.refresh_days.setRange(1, 90)
        self.refresh_days.setValue(int(self.store.data.get("refresh_days", 7)))
        self.refresh_days.setPrefix("Auto-refresh every ")
        self.refresh_days.setSuffix(" days")
        self.refresh_days.valueChanged.connect(self._set_refresh_days)
        r2.addWidget(self.refresh_days)
        lay.addLayout(r2)
        return w

    # ====================================================================== UI: satellites tab
    def _build_satellites_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        split = QSplitter(VERTICAL)
        self.sat_list = QListWidget()
        for sid, s in satellites.SATELLITES.items():
            it = QListWidgetItem(s["name"] + ("" if not s.get("aerial") else "  (aircraft / product)"))
            it.setData(USER, sid)
            self.sat_list.addItem(it)
        self.sat_list.currentItemChanged.connect(lambda cur, _prev: cur and self.show_satellite(cur.data(USER)))
        split.addWidget(self.sat_list)
        self.sat_card = QTextBrowser()
        self.sat_card.setOpenExternalLinks(True)
        split.addWidget(self.sat_card)
        split.setSizes([160, 400])
        lay.addWidget(split, 1)
        row = QHBoxLayout()
        b = QPushButton("Refresh live orbits")
        b.setToolTip("Fetch today's orbital elements from CelesTrak for every satellite in the list")
        b.clicked.connect(lambda: self._load_orbits(list(satellites.SATELLITES), force=True))
        row.addWidget(b)
        row.addWidget(QLabel("Live orbit data: CelesTrak. Refreshed at most daily."), 1)
        lay.addLayout(row)
        return w

    def show_selected_satellite(self):
        rows = sorted({i.row() for i in self.table.selectedItems()})
        if not rows:
            self.set_status("Select a result row first.")
            return
        sid = self.table.item(rows[0], C_SAT).data(USER)
        if not sid:
            self.set_status("No fact sheet for this platform yet.")
            return
        self.tabs.setCurrentIndex(2)
        for i in range(self.sat_list.count()):
            if self.sat_list.item(i).data(USER) == sid:
                self.sat_list.setCurrentRow(i)

    def show_satellite(self, sid):
        self._shown_sat = sid
        self.sat_card.setHtml(satellites.html_card(sid, self.orbits.get(sid)))
        members = satellites.SATELLITES[sid].get("members") or [sid]
        if any(self.orbits.needs(m) for m in members if satellites.SATELLITES[m].get("norad")
               or satellites.SATELLITES[m].get("celestrak_name")):
            self._load_orbits([sid])

    def _load_orbits(self, sat_ids, force=False):
        ids = [s for s in sat_ids if satellites.SATELLITES[s].get("norad") or satellites.SATELLITES[s].get("celestrak_name")]
        if force:
            for s in ids:
                self.orbits.data.pop(s, None)
        if not ids:
            return

        def work(task):
            return self.orbits.update(QgisHttp(), ids)

        def done(ok, errors, err):
            self.store.save()
            if errors or not ok:
                from qgis.core import QgsMessageLog
                for k, e in (errors or {}).items():
                    QgsMessageLog.logMessage(f"orbit {k}: {e}", "GlobeTrotter")
            sid = getattr(self, "_shown_sat", None)
            if sid:
                self.sat_card.setHtml(satellites.html_card(sid, self.orbits.get(sid)))

        self._start("GlobeTrotter: satellite orbits", work, done)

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

    # ---------------------------------------------------------------- 6: default output folder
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
            button.set_progress(0)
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

    # ====================================================================== sources tab logic
    def auto_refresh(self):
        stale = self.store.stale()
        if stale:
            self.refresh_sources(urls=stale)

    def refresh_sources(self, urls=None, force=False):
        urls = urls or (self.store.stale() if not force else [c["url"] for c in self.store.catalogs])
        if not urls:
            return
        self.src_info.setText(f"Refreshing {len(urls)} catalog(s)…")

        def work(task):
            http = QgisHttp()
            return self.store.refresh(http, urls, progress=lambda i, n, u: task.setProgress(100 * i / max(n, 1)),
                                      cancelled=task.isCanceled)

        def done(ok, errors, err):
            if not ok and err:
                self._fail("Refresh", err)
            elif errors:
                from qgis.core import QgsMessageLog
                for u, e in errors.items():
                    QgsMessageLog.logMessage(f"{u}: {e}", "GlobeTrotter")
            self._fill_sources_tree()

        self._start("GlobeTrotter: refresh sources", work, done)

    def _fill_sources_tree(self):
        self._filling = True
        self.tree.clear()
        bold = QFont()
        bold.setBold(True)
        total, new = 0, 0
        for cat in self.store.catalogs:
            cols = self.store.collections(cat["url"])
            when = self.store.data["refreshed"].get(cat["url"])
            when_s = time.strftime("%Y-%m-%d %H:%M", time.localtime(when)) if when else "never"
            top = QTreeWidgetItem([f"{cat['name']}  ({len(cols)})", cat["url"], "", "", "", f"refreshed {when_s}"])
            top.setToolTip(0, cat.get("note", ""))
            top.setFont(0, bold)
            top.setData(0, USER, ("catalog", cat["url"], None))
            top.setFlags(top.flags() | CHECKABLE)
            cat_on = self.store.is_included(cat["url"])
            top.setCheckState(0, CHECKED if cat_on else UNCHECKED)
            for c in cols:
                gsd = c.get("gsd")
                ch = QTreeWidgetItem([c["title"], c["id"], c["start"], c["end"] or "present",
                                      "" if gsd is None else f"{gsd:g}", c["license"]])
                ch.setToolTip(0, c["description"][:800])
                ch.setData(0, USER, ("collection", cat["url"], c["id"]))
                ch.setFlags(ch.flags() | CHECKABLE)
                ch.setCheckState(0, CHECKED if self.store.is_included(cat["url"], c["id"]) else UNCHECKED)
                ch.setDisabled(not cat_on)
                ch.setData(1, USER, " ".join([c["description"], " ".join(map(str, c.get("keywords", [])))]).lower())
                if c.get("new"):
                    ch.setFont(0, bold)
                    new += 1
                top.addChild(ch)
            total += len(cols)
            self.tree.addTopLevelItem(top)
        self.tree.resizeColumnToContents(0)
        nd = len(self.store.data.get("discovered", []))
        self.src_info.setText(f"{len(self.store.catalogs)} catalogs, {total} collections"
                              + (f", {new} new" if new else "")
                              + (f". {nd} more public catalogs known from STAC Index." if nd else "."))
        self._filter_sources_tree(self.src_filter.text())
        self._filling = False

    def _tree_check_changed(self, item, col):
        if self._filling or col != 0:
            return
        kind, url, cid = item.data(0, USER) or (None, None, None)
        on = item.checkState(0) == CHECKED
        if kind == "catalog":
            self.store.set_included(url, None, on)
            for j in range(item.childCount()):
                item.child(j).setDisabled(not on)
        elif kind == "collection":
            self.store.set_included(url, cid, on)

    def _tick_shown(self, on):
        self._filling = True
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            url = top.data(0, USER)[1]
            for j in range(top.childCount()):
                ch = top.child(j)
                if not ch.isHidden():
                    ch.setCheckState(0, CHECKED if on else UNCHECKED)
                    self.store.set_included(url, ch.data(0, USER)[2], on, save=False)
        self.store.save()
        self._filling = False

    def _filter_sources_tree(self, text):
        t = (text or "").lower()
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            any_vis = False
            for j in range(top.childCount()):
                ch = top.child(j)
                hay = " ".join([ch.text(0), ch.text(1), ch.data(1, USER) or ""]).lower()
                vis = not t or t in hay
                ch.setHidden(not vis)
                any_vis |= vis
            top.setHidden(bool(t) and not any_vis and t not in top.text(0).lower())
            top.setExpanded(bool(t))

    def _set_refresh_days(self, v):
        self.store.data["refresh_days"] = v
        self.store.save()

    def add_catalog(self, _=False, url=None, name=None):
        if url is None:
            url, ok = QInputDialog.getText(self, "Add STAC catalog", "STAC API root URL:")
            if not ok or not url.strip():
                return
            name, ok = QInputDialog.getText(self, "Add STAC catalog", "Name:", text=url.strip())
        self.store.add_catalog(name, url.strip())
        self.refresh_sources(urls=[url.strip().rstrip("/")], force=True)

    def remove_catalog(self):
        it = self.tree.currentItem()
        data = it.data(0, USER) if it else None
        if not data:
            return
        url = data[1]
        if QMessageBox.question(self, "Remove catalog", f"Remove {url} from your sources?") \
                != _e(QMessageBox, "Yes", "StandardButton.Yes"):
            return
        self.store.remove_catalog(url)
        self._fill_sources_tree()

    def discover(self):
        def work(task):
            return self.store.refresh_discovered(QgisHttp())

        def done(ok, found, err):
            if not ok:
                QMessageBox.warning(self, "STAC Index", "Could not reach stacindex.org.")
                return
            self._fill_sources_tree()
            self._discover_dialog(found)

        cached = self.store.data.get("discovered") or []
        if cached and time.time() - self.store.data.get("discovered_at", 0) < 7 * 86400:
            self._discover_dialog(cached)
        else:
            self._start("GlobeTrotter: discover catalogs", work, done)

    def _discover_dialog(self, found):
        have = {c["url"] for c in self.store.catalogs}
        dlg = QDialog(self)
        dlg.setWindowTitle(f"Public STAC APIs ({len(found)}) — tick to add")
        dlg.resize(640, 520)
        lay = QVBoxLayout(dlg)
        flt = QLineEdit()
        flt.setPlaceholderText("Filter")
        lay.addWidget(flt)
        lst = QListWidget()
        for c in found:
            it = QListWidgetItem(f"{c['name']} — {c['url']}")
            it.setFlags(it.flags() | CHECKABLE)
            it.setCheckState(CHECKED if c["url"] in have else UNCHECKED)
            it.setToolTip(c.get("note", ""))
            it.setData(USER, c)
            lst.addItem(it)
        flt.textChanged.connect(lambda t: [lst.item(i).setHidden(t.lower() not in (lst.item(i).text() + lst.item(i).toolTip()).lower())
                                           for i in range(lst.count())])
        lay.addWidget(lst)
        bb = QDialogButtonBox(_e(QDialogButtonBox, "Ok", "StandardButton.Ok") | _e(QDialogButtonBox, "Cancel", "StandardButton.Cancel"))
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        lay.addWidget(bb)
        if not dlg.exec():
            return
        added = []
        for i in range(lst.count()):
            it = lst.item(i)
            c = it.data(USER)
            if it.checkState() == CHECKED and c["url"] not in have:
                self.store.add_catalog(c["name"], c["url"], c.get("note", ""))
                added.append(c["url"])
        if added:
                self.refresh_sources(urls=added, force=True)

    def export_sources_csv(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export source list", os.path.expanduser("~/stac_sources.csv"), "CSV (*.csv)")
        if not path:
            return
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["catalog", "catalog_url", "collection_id", "title", "from", "to", "pixel_m", "license", "description"])
            for cat in self.store.catalogs:
                for c in self.store.collections(cat["url"]):
                    w.writerow([cat["name"], cat["url"], c["id"], c["title"], c["start"], c["end"], c.get("gsd") or "",
                                c["license"], c["description"].replace("\n", " ")[:1000]])
        self.src_info.setText(f"Saved {path}")

    # ====================================================================== NASA login
    def _update_nasa_btn(self):
        if earthdata.has_login():
            self.nasa_btn.setText(f"NASA login: {earthdata.username()}")
        else:
            self.nasa_btn.setText("NASA Earthdata login…")

    def nasa_login_dialog(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("NASA Earthdata login")
        lay = QVBoxLayout(dlg)
        info = QLabel(f"Needed to download NASA data (HLS, OPERA, ASTER). Saved in QGIS's encrypted password "
                      f"store and sent only to NASA. No account? "
                      f"<a href='{earthdata.REGISTER_URL}'>Register free</a>.")
        info.setOpenExternalLinks(True)
        info.setWordWrap(True)
        lay.addWidget(info)
        form = QFormLayout()
        user = QLineEdit(earthdata.username())
        pw = QLineEdit()
        pw.setEchoMode(_e(QLineEdit, "Password", "EchoMode.Password"))
        pw.setPlaceholderText("unchanged" if earthdata.has_login() else "")
        form.addRow("Username", user)
        form.addRow("Password", pw)
        lay.addLayout(form)
        result = QLabel("")
        result.setWordWrap(True)
        lay.addWidget(result)
        row = QHBoxLayout()
        save = QPushButton("Save and test")
        remove = QPushButton("Remove login")
        close = QPushButton("Close")
        for b in (save, remove, close):
            row.addWidget(b)
        lay.addLayout(row)
        remove.setEnabled(earthdata.has_login())

        def test():
            result.setText("Testing with NASA…")

            def done(ok, _r, err):
                if ok:
                    result.setText("✔ Login works. NASA downloads are ready.")
                else:
                    result.setText("✖ " + ((err or "").strip().splitlines() or ["Login failed"])[-1])
            self._start("GlobeTrotter: test NASA login", lambda t: (earthdata.forget_token(), earthdata.ensure_token()),
                        done)

        def do_save():
            if not user.text().strip():
                result.setText("Enter your Earthdata username.")
                return
            if pw.text():
                if not earthdata.save_login(user.text().strip(), pw.text()):
                    result.setText("Could not save to the QGIS password store (master password needed).")
                    return
            elif not earthdata.has_login():
                result.setText("Enter your password.")
                return
            pw.clear()
            self._update_nasa_btn()
            remove.setEnabled(True)
            test()

        def do_remove():
            earthdata.remove_login()
            self._update_nasa_btn()
            remove.setEnabled(False)
            result.setText("Login removed from QGIS.")

        save.clicked.connect(do_save)
        remove.clicked.connect(do_remove)
        close.clicked.connect(dlg.accept)
        dlg.exec()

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
        b = self.bbox_4326()
        km_w = (b[2] - b[0]) * 111.32 * max(0.01, abs(__import__("math").cos(__import__("math").radians((b[1] + b[3]) / 2))))
        km_h = (b[3] - b[1]) * 110.57
        self.area_label.setText(f"{b[1]:.5f}, {b[0]:.5f} → {b[3]:.5f}, {b[2]:.5f}  (≈ {km_w:.1f} × {km_h:.1f} km)")
        self.band.reset(POLYGON)
        tr = QgsCoordinateTransform(self.area_crs, self.canvas.mapSettings().destinationCrs(), QgsProject.instance())
        g = QgsGeometry.fromRect(self.area_rect)
        g.transform(tr)
        self.band.setToGeometry(g, None)
        self.set_status("")

    def bbox_4326(self):
        tr = QgsCoordinateTransform(self.area_crs, WGS84, QgsProject.instance())
        r = tr.transformBoundingBox(self.area_rect)
        return [r.xMinimum(), r.yMinimum(), r.xMaximum(), r.yMaximum()]

    # ====================================================================== search
    def run_search(self):
        if self.area_rect is None:
            self.set_status("Set an area first.")
            return
        self._save_settings()
        bbox = self.bbox_4326()
        dt, d0, d1 = None, None, None
        if not self.any_date.isChecked():
            d0 = self.date_from.date().toString("yyyy-MM-dd")
            d1 = self.date_to.date().toString("yyyy-MM-dd")
            dt = f"{d0}T00:00:00Z/{d1}T23:59:59Z"
        max_cloud = None if self.max_cloud.value() >= 100 else self.max_cloud.value()
        max_items = self.max_items.value()
        unknown = [c["url"] for c in self.store.catalogs
                   if self.store.is_included(c["url"]) and not self.store.collections(c["url"])]
        self.set_status("")
        self.table.setRowCount(0)

        def work(task):
            if unknown:  # first run: learn what these catalogs hold
                self.store.refresh(QgisHttp(), unknown, cancelled=task.isCanceled,
                                   progress=lambda i, n, u: task.setProgress(10 * i / max(n, 1)))
            jobs = self.store.search_jobs(bbox, d0, d1)
            res, errs = stac.search_all(QgisHttp, jobs, bbox, dt, max_items, max_cloud,
                                        progress=lambda i, n, c: task.setProgress(10 + 90 * i / max(n, 1)),
                                        cancelled=task.isCanceled, mapper=qt_map)
            return res, errs, len(jobs)

        def done(ok, result, err):
            if unknown:
                self._fill_sources_tree()
            if not ok and not result:
                if err:
                    self._fail("Search", err)
                else:
                    self.set_status("Search cancelled.")
                return
            res, errors, n_jobs = result
            self.results = res
            self._fill_result_catalogs()
            total = sum(len(v) for v in res.values())
            msg = (f"{total} items in {len(res)} catalog(s), from {n_jobs} collections searched."
                   if total else f"Nothing found in {n_jobs} collections for this area and dates.")
            if errors:
                msg += f" {len(errors)} collection(s) didn't answer (details in Log Messages)."
                from qgis.core import QgsMessageLog
                for u, c, e in errors:
                    QgsMessageLog.logMessage(f"{u} {c}: {e}", "GlobeTrotter")
            self.set_status(msg)

        self._start("GlobeTrotter: search", work, done, self.search_btn)

    def _result_catalogs_changed(self, *_):
        if not getattr(self, "_filling_catalogs", False):
            self._fill_table()

    def _fill_result_catalogs(self):
        self._filling_catalogs = True
        self.result_catalogs.blockSignals(True)
        self.result_catalogs.clear()
        for cat in self.store.catalogs:
            items = self.results.get(cat["url"])
            if items:
                self.result_catalogs.addItem(f"{cat['name']} ({len(items)})", cat["url"])
                self.result_catalogs.setItemCheckState(self.result_catalogs.count() - 1, CHECKED)
        self.result_catalogs.blockSignals(False)
        self._filling_catalogs = False
        self._fill_table()

    def shown_catalogs(self):
        cb = self.result_catalogs
        return {cb.itemData(i) for i in range(cb.count()) if cb.itemCheckState(i) == CHECKED}

    def _fill_table(self):
        shown = self.shown_catalogs()
        self.rows = [(url, it) for url in [c["url"] for c in self.store.catalogs] if url in shown
                     for it in self.results.get(url, [])]
        cols_by_id = {(u, c["id"]): c for u in shown for c in self.store.collections(u)}
        self.table.setSortingEnabled(False)
        self.table.setRowCount(0)
        for idx, (url, item) in enumerate(self.rows):
            row = stac.item_row(item)
            assets = stac.raster_assets(item)
            r = self.table.rowCount()
            self.table.insertRow(r)
            chk = QTableWidgetItem()
            chk.setFlags(chk.flags() | CHECKABLE)
            chk.setCheckState(UNCHECKED)
            chk.setData(USER, idx)
            self.table.setItem(r, C_CHK, chk)
            self.table.setItem(r, C_DATE, QTableWidgetItem(row["datetime"]))
            colw = QTableWidgetItem(row["collection"])
            colw.setToolTip((self.store.catalog(url) or {}).get("name", url))
            self.table.setItem(r, C_COL, colw)
            self.table.setItem(r, C_TYPE, QTableWidgetItem(stac.dataset_type(item, cols_by_id.get((url, row["collection"])))))
            sid = satellites.lookup(row["platform"], row["collection"], row["id"])
            sat = QTableWidgetItem(satellites.SATELLITES[sid]["name"] if sid else (row["platform"] or ""))
            sat.setData(USER, sid)
            if sid:
                sat.setToolTip("Select the row and press Satellite info")
            self.table.setItem(r, C_SAT, sat)
            self.table.setItem(r, C_CLOUD, _num_item(row["cloud"]))
            self.table.setItem(r, C_GSD, _num_item(row["gsd"], "{:g}"))
            combo = QComboBox()
            combo.addItems(assets or ["(no raster asset)"])
            self.table.setCellWidget(r, C_ASSET, combo)
            it = QTableWidgetItem(row["id"])
            it.setToolTip(json.dumps(item.get("properties", {}), indent=1)[:2000])
            self.table.setItem(r, C_ITEM, it)
        self.table.setSortingEnabled(True)

    def _check_all(self, on):
        for r in range(self.table.rowCount()):
            self.table.item(r, C_CHK).setCheckState(CHECKED if on else UNCHECKED)

    def _chosen(self):
        """[(catalog_url, item, asset_key)] for checked rows, or selected rows if nothing is checked."""
        rows = [r for r in range(self.table.rowCount()) if self.table.item(r, C_CHK).checkState() == CHECKED]
        if not rows:
            rows = sorted({i.row() for i in self.table.selectedItems()})
        out = []
        for r in rows:
            url, item = self.rows[self.table.item(r, C_CHK).data(USER)]
            key = self.table.cellWidget(r, C_ASSET).currentText()
            if key != "(no raster asset)":
                out.append((url, item, key))
        return out

    def _resolve(self, url, item, key, tmpdir):
        """Return a GDAL-openable path for an item's asset (signed, or NASA-authenticated, if needed)."""
        catalog = self.store.catalog(url) or {}
        col = item.get("collection")
        assets = item["assets"]
        keys = stac.rgb_keys(item) if key == stac.RGB_PSEUDO else [key]
        hrefs = [self.signer.sign(assets[k]["href"], col, catalog) for k in keys]
        if catalog.get("auth") == "earthdata" or any(earthdata.is_nasa(h) for h in hrefs):
            earthdata.ensure_token()
        if key == stac.RGB_PSEUDO:
            return export.build_rgb_vrt(hrefs, os.path.join(tmpdir, export.safe_name(item["id"]) + "_rgb.vrt"))
        return export.vsi(hrefs[0])

    # ====================================================================== footprints, stream
    def add_footprints(self):
        if not self.rows:
            return
        lyr = QgsVectorLayer("Polygon?crs=EPSG:4326", "GlobeTrotter footprints", "memory")
        pr = lyr.dataProvider()
        pr.addAttributes([_field("item", str), _field("collection", str), _field("type", str),
                          _field("datetime", str), _field("cloud", float), _field("gsd", float)])
        lyr.updateFields()
        feats = []
        for _url, item in self.rows:
            if not item.get("geometry"):
                continue
            g = ogr.CreateGeometryFromJson(json.dumps(item["geometry"]))
            f = QgsFeature(lyr.fields())
            f.setGeometry(QgsGeometry.fromWkt(g.ExportToWkt()))
            row = stac.item_row(item)
            f.setAttributes([row["id"], row["collection"], stac.dataset_type(item), row["datetime"],
                             row["cloud"], row["gsd"]])
            feats.append(f)
        pr.addFeatures(feats)
        lyr.updateExtents()
        lyr.renderer().setSymbol(QgsFillSymbol.createSimple(
            {"color": "255,120,0,15", "outline_color": "255,120,0,200", "outline_width": "0.4"}))
        QgsProject.instance().addMapLayer(lyr)

    def _highlight_selected(self):
        pass  # kept simple: footprints layer + attribute table covers this

    def stream_checked(self):
        chosen = self._chosen()
        if not chosen:
            self.set_status("Tick or select rows first.")
            return
        tmpdir = tempfile.mkdtemp(prefix="globetrotter_")

        def work(task):
            out = []
            for i, (url, item, key) in enumerate(chosen):
                if task.isCanceled():
                    break
                out.append((f"{item['id']} [{key}]", self._resolve(url, item, key, tmpdir)))
                task.setProgress(100 * (i + 1) / len(chosen))
            return out

        def done(ok, layers, err):
            if not ok:
                self._fail("Add to map", err)
                return
            for name, path in layers:
                lyr = QgsRasterLayer(path, name, "gdal")
                if lyr.isValid():
                    QgsProject.instance().addMapLayer(lyr)
            self.set_status(f"Added {len(layers)} layer(s), streamed from the archive. "
                                "Planetary Computer links expire after about an hour; download to keep.")

        self._start("GlobeTrotter: open layers", work, done, self.dl_btn,
                    lambda p: f"Opening layers… {p:.0f}%")

    # ====================================================================== download
    def download_checked(self):
        chosen = self._chosen()
        if not chosen:
            self.set_status("Tick or select rows first.")
            return
        out_dir = self.out_dir.filePath() or self.default_out_dir()
        try:
            os.makedirs(out_dir, exist_ok=True)  # e.g. <project>/GlobeTrotter on first use
        except OSError as e:
            self.set_status(f"Can't create the output folder: {e}")
            return
        if not (self.fmt_tif.isChecked() or self.fmt_cad.isChecked()):
            self.set_status("Pick at least one format.")
            return
        if self.clip.isChecked() and self.area_rect is None:
            self.set_status("Set an area, or untick Clip to area.")
            return
        if not self.clip.isChecked() and len(chosen) > 3:
            if QMessageBox.question(self, "Full scenes", f"Download {len(chosen)} full scenes without clipping? "
                                    "Each can be hundreds of MB.") != _e(QMessageBox, "Yes", "StandardButton.Yes"):
                return
        self._save_settings()

        dst_wkt, bounds, bounds_srs = None, None, None
        if not self.keep_crs.isChecked():
            crs = self.out_crs.crs()
            dst_wkt = crs.authid() if crs.authid().upper().startswith("EPSG:") else crs.toWkt(WKT_GDAL)
            if self.clip.isChecked():
                r = QgsCoordinateTransform(self.area_crs, crs, QgsProject.instance()).transformBoundingBox(self.area_rect)
                bounds = (r.xMinimum(), r.yMinimum(), r.xMaximum(), r.yMaximum())
        elif self.clip.isChecked():
            bounds, bounds_srs = tuple(self.bbox_4326()), "EPSG:4326"
        want_tif, want_cad, resample = self.fmt_tif.isChecked(), self.fmt_cad.isChecked(), self.resample.currentText()
        tmpdir = tempfile.mkdtemp(prefix="globetrotter_")
        self.set_status("")

        def work(task):
            done_files, errors = [], []
            n = len(chosen)
            for i, (url, item, key) in enumerate(chosen):
                if task.isCanceled():
                    break
                row = stac.item_row(item)
                base = export.safe_name(f"{row['collection']}_{row['datetime'][:10]}_{item['id']}_{key}")
                tif = os.path.join(out_dir if want_tif else tmpdir, base + ".tif")
                try:
                    src = self._resolve(url, item, key, tmpdir)
                    export.clip_to_geotiff(src, tif, bounds, dst_wkt, resample, task.isCanceled, bounds_srs,
                                           progress=lambda f, i=i: task.setProgress(100 * (i + f) / n))
                    if want_tif:
                        done_files.append(tif)
                    if want_cad:
                        export.to_cad_jpeg(tif, os.path.join(out_dir, base + ".jpg"))
                        if not want_tif:
                            done_files.append(os.path.join(out_dir, base + ".jpg"))
                except Exception as e:
                    errors.append(f"{item['id']}: {e}")
                task.setProgress(100 * (i + 1) / n)
            return done_files, errors

        def done(ok, result, err):
            if not ok and not result:
                self._fail("Download", err)
                return
            files, errors = result
            if self.add_dl.isChecked():
                for f in files:
                    lyr = QgsRasterLayer(f, os.path.basename(f), "gdal")
                    if lyr.isValid():
                        QgsProject.instance().addMapLayer(lyr)
            msg = f"Saved {len(files)} file(s) to {out_dir}."
            if errors:
                msg += f" {len(errors)} failed (see Log Messages)."
                from qgis.core import QgsMessageLog
                for e in errors:
                    QgsMessageLog.logMessage(e, "GlobeTrotter")
            self.set_status(msg)

        n_items = len(chosen)
        self._start("GlobeTrotter: download", work, done, self.dl_btn,
                    lambda p: f"Downloading {min(n_items, int(p / 100 * n_items) + 1)} of {n_items}… {p:.0f}%")

    # ====================================================================== cleanup
    def closeEvent(self, e):
        self.band.reset(POLYGON)
        self._save_settings()
        super().closeEvent(e)

    def unload(self):
        self.cancel_tasks()
        self.band.reset(POLYGON)
        self.canvas.scene().removeItem(self.band)
