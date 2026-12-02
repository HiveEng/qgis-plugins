"""Search tab: area, dates, categories, one Search, results grouped category → collection → scene, Download."""
import json
import os
import tempfile
from collections import OrderedDict

from osgeo import ogr
from qgis.core import (
    QgsCoordinateTransform, QgsFeature, QgsFillSymbol, QgsGeometry, QgsProject, QgsRasterLayer, QgsRectangle,
    QgsSettings, QgsVectorLayer,
)
from qgis.gui import QgsFileWidget, QgsProjectionSelectionWidget
from qgis.PyQt.QtCore import QDate, QUrl
from qgis.PyQt.QtGui import QColor, QDesktopServices, QFont
from qgis.PyQt.QtWidgets import (
    QCheckBox, QComboBox, QDateEdit, QFormLayout, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMenu, QMessageBox,
    QPushButton, QSpinBox, QToolButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from . import earthdata, export, nsgi, nsprov, satellites, special, stac
from .categories import CATEGORIES, LABEL, SPECIAL, item_category
from .net import QgisHttp, qt_map
from .widgets import (CHECKABLE, CHECKED, CUSTOM_MENU, DIR_MODE, EXTENDED, INTERACTIVE, PARTIAL, SETTINGS, STRETCH,
                      UNCHECKED, USER, WGS84, WKT_GDAL, ProgressButton, _e, field, write_vector)

RCOLS = ["Name", "Date", "Cloud", "Pixel", "Satellite", "Source", "File"]
R_NAME, R_DATE, R_CLOUD, R_GSD, R_SAT, R_SRC, R_FILE = range(len(RCOLS))
SHOW_FIRST = 3  # scenes shown per collection before "Show N more"
YES = _e(QMessageBox, "Yes", "StandardButton.Yes")
GEAR = {"people", "property", "water", "elevation", "landcover", "climate"}  # categories with settings on the Sources tab


def short_catalog(cat):
    url, name = cat.get("url", ""), cat.get("name", "")
    for key, short in (("planetarycomputer", "Planetary C."), ("earth-search", "Earth Search"),
                       ("datacube.services.geo.ca", "NRCan"), ("eodms", "EODMS"), ("LPCLOUD", "NASA LP DAAC"),
                       ("/ASF", "NASA ASF")):
        if key in url:
            return short
    return name[:18]


class SearchTab:
    # ====================================================================== build
    def _build_search_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)

        top = QHBoxLayout()
        area = QVBoxLayout()
        area.addWidget(QLabel("<b>Area</b>"))
        for text, fn in (("Draw rectangle", self.draw_area), ("Map extent", self.area_from_canvas),
                         ("Layer / selection", self.area_from_layer)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            area.addWidget(b)
        area.addStretch(1)
        top.addLayout(area)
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
        top.addLayout(filt, 1)
        lay.addLayout(top)

        lay.addWidget(QLabel("<b>Search categories</b>"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        self.cat_boxes, self.cat_gears = {}, {}
        saved = QgsSettings().value(SETTINGS + "categories", "")
        saved = set(saved.split(",")) if saved else {k for k, _ in CATEGORIES}
        order = ["imagery", "water", "people", "elevation", "landcover", "property", "radar", "climate"]
        for i, key in enumerate(order):
            cell = QHBoxLayout()
            cb = QCheckBox(LABEL[key])
            cb.setChecked(key in saved)
            cb.toggled.connect(self._categories_changed)
            cell.addWidget(cb)
            if key in GEAR:
                g = QToolButton()
                g.setText("⚙")
                g.setAutoRaise(True)
                g.setToolTip(f"{LABEL[key]} settings (Sources tab)")
                g.clicked.connect(lambda _=False, k=key: self.open_category(k))
                cell.addWidget(g)
                self.cat_gears[key] = g
            cell.addStretch(1)
            self.cat_boxes[key] = cb
            grid.addLayout(cell, i % 3, i // 3)
        self.cat_all = QCheckBox("Select all")
        self.cat_all.setChecked(len(saved) == len(CATEGORIES))
        self.cat_all.clicked.connect(lambda on: [cb.setChecked(on) for cb in self.cat_boxes.values()])
        grid.addWidget(self.cat_all, 2, 2)
        lay.addLayout(grid)

        sb = QHBoxLayout()
        self.search_btn = ProgressButton("Search")
        self.search_btn.setToolTip("Searches every ticked source in the ticked categories (choose sources on the Sources tab)")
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

        fb = QHBoxLayout()
        self.res_filter = QLineEdit()
        self.res_filter.setPlaceholderText("Filter results (e.g. landsat, lidar, 2026-11)")
        self.res_filter.textChanged.connect(lambda *_: self._apply_result_filters())
        fb.addWidget(self.res_filter, 1)
        self.newest_only = QCheckBox("Newest per collection only")
        self.clear_only = QCheckBox("Clear only (<10 %)")
        for c in (self.newest_only, self.clear_only):
            c.toggled.connect(lambda *_: self._apply_result_filters())
            fb.addWidget(c)
        self.expand_btn = QPushButton("Expand all")
        self.expand_btn.clicked.connect(self._toggle_expand_all)
        fb.addWidget(self.expand_btn)
        lay.addLayout(fb)

        self.results = QTreeWidget()
        self.results.setHeaderLabels(RCOLS)
        self.results.setSelectionMode(EXTENDED)
        hh = self.results.header()
        hh.setSectionResizeMode(R_NAME, STRETCH)
        for i in range(1, len(RCOLS)):
            hh.setSectionResizeMode(i, INTERACTIVE)
        for i, wdt in ((R_DATE, 82), (R_CLOUD, 46), (R_GSD, 46), (R_SAT, 96), (R_SRC, 100), (R_FILE, 104)):
            self.results.setColumnWidth(i, wdt)
        self.results.itemChanged.connect(self._results_check_changed)
        self.results.itemClicked.connect(self._results_clicked)
        self.results.itemExpanded.connect(lambda it: self._results_clicked(it, 0))
        self.results.setContextMenuPolicy(CUSTOM_MENU)
        self.results.customContextMenuRequested.connect(self._results_menu)
        lay.addWidget(self.results, 1)

        acts = QHBoxLayout()
        self.checked_label = QLabel("Right-click a row for Satellite info, Zoom to and Footprint.")
        self.checked_label.setStyleSheet("color: gray")
        acts.addWidget(self.checked_label, 1)
        for text, fn in (("Footprints", self.add_footprints), ("Add to map (stream)", self.stream_checked)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            acts.addWidget(b)
        lay.addLayout(acts)

        lay.addWidget(self._build_download_section())
        return w

    def _build_download_section(self):
        box = QWidget()
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 4, 0, 0)
        head = QHBoxLayout()
        self.dl_toggle = QToolButton()
        self.dl_toggle.setText("▸ Download")
        self.dl_toggle.setAutoRaise(True)
        self.dl_toggle.setCheckable(True)
        f = QFont()
        f.setBold(True)
        self.dl_toggle.setFont(f)
        head.addWidget(self.dl_toggle)
        self.dl_summary = QLabel("")
        self.dl_summary.setStyleSheet("color: gray")
        head.addWidget(self.dl_summary, 1)
        change = QPushButton("Change…")
        change.setFlat(True)
        change.clicked.connect(lambda: self.dl_toggle.setChecked(not self.dl_toggle.isChecked()))
        head.addWidget(change)
        v.addLayout(head)

        self.dl_options = QWidget()
        form = QFormLayout(self.dl_options)
        form.setContentsMargins(12, 0, 0, 0)
        self.out_dir = QgsFileWidget()
        self.out_dir.setStorageMode(DIR_MODE)
        self.out_dir.setToolTip("Defaults to a GlobeTrotter folder inside the current project's folder")
        self.out_dir.fileChanged.connect(self._out_dir_edited)
        form.addRow("Folder", self.out_dir)
        self.out_crs = QgsProjectionSelectionWidget()
        self.out_crs.setCrs(QgsProject.instance().crs())
        form.addRow("Output CRS", self.out_crs)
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
        form.addRow(opts)
        fmts = QHBoxLayout()
        self.fmt_tif = QCheckBox("GeoTIFF (QGIS, Civil 3D, Map 3D)")
        self.fmt_tif.setChecked(True)
        self.fmt_cad = QCheckBox("JPEG + world file + .scr (AutoCAD)")
        self.add_dl = QCheckBox("Add to map")
        self.add_dl.setChecked(True)
        for c in (self.fmt_tif, self.fmt_cad, self.add_dl):
            fmts.addWidget(c)
        form.addRow(fmts)
        n = QLabel("Census and property data are saved as GeoPackage + CSV.")
        n.setStyleSheet("color: gray")
        form.addRow(n)
        self.dl_options.setVisible(False)
        v.addWidget(self.dl_options)
        self.dl_toggle.toggled.connect(lambda on: (self.dl_options.setVisible(on),
                                                   self.dl_toggle.setText(("▾" if on else "▸") + " Download")))
        for sig in (self.out_crs.crsChanged, self.keep_crs.toggled, self.clip.toggled, self.fmt_tif.toggled,
                    self.fmt_cad.toggled, self.out_dir.fileChanged):
            sig.connect(lambda *_: self._update_dl_summary())

        self.dl_btn = ProgressButton("Download checked")
        self.dl_btn.clicked.connect(self.download_checked)
        v.addWidget(self.dl_btn)
        return box

    def _update_dl_summary(self):
        c = self.out_crs.crs()
        crs = "source CRS" if self.keep_crs.isChecked() else (
            (c.authid() or c.description()) if c.isValid() else "no output CRS set")
        fmts = " + ".join(n for n, c in (("GeoTIFF", self.fmt_tif), ("JPEG/AutoCAD", self.fmt_cad)) if c.isChecked()) or "no format"
        folder = self.out_dir.filePath() or self.default_out_dir()
        self.dl_summary.setText(f"· {folder} · {crs} · clip {'on' if self.clip.isChecked() else 'off'} · {fmts}")
        self.dl_summary.setToolTip(folder)

    def _categories_changed(self, *_):
        on = [k for k, cb in self.cat_boxes.items() if cb.isChecked()]
        QgsSettings().setValue(SETTINGS + "categories", ",".join(on))
        self.cat_all.setChecked(len(on) == len(self.cat_boxes))

    def _update_category_boxes(self, counts=None):
        counts = counts if counts is not None else getattr(self, "_cat_counts", None)
        self._cat_counts = counts
        for key, cb in self.cat_boxes.items():
            if counts is None:
                cb.setText(LABEL[key])
                cb.setStyleSheet("")
            else:
                n = counts.get(key, 0)
                cb.setText(f"{LABEL[key]} ({n})" if cb.isChecked() else LABEL[key])
                cb.setStyleSheet("color: gray" if cb.isChecked() and n == 0 else "")

    # ====================================================================== search
    def run_search(self):
        if self.area_rect is None:
            self.set_status("Set an area first.")
            return
        cats = {k for k, cb in self.cat_boxes.items() if cb.isChecked()}
        if not cats:
            self.set_status("Tick at least one search category.")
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
                   if self.store.is_included(c["url"]) and not self.store.collections(c["url"])
                   and not self.store.recently_failed(c["url"])]
        specials, skipped = [], {}
        for key, (cat, *_r) in SPECIAL.items():
            if cat in cats and self.store.special_included(key):
                ok, why = special.applies(key, bbox)
                (specials.append(key) if ok else skipped.__setitem__(key, why))
        settings = {k: dict(self.store.special_settings(k)) for k in specials}
        if "census" in specials:
            settings["census"]["codes"] = self.census_codes()
        cache = special.cache_dir(self.store.path)
        self.set_status("")
        self.results.clear()

        def work(task):
            if unknown:
                self.store.refresh(QgisHttp(), unknown, cancelled=task.isCanceled,
                                   progress=lambda i, n, u: task.setProgress(5 * i / max(n, 1)))
            jobs = self.store.search_jobs(bbox, d0, d1, categories=cats)
            span = 90 if not specials else 60
            res, errs = stac.search_all(QgisHttp, jobs, bbox, dt, max_items, max_cloud,
                                        progress=lambda i, n, c: task.setProgress(5 + span * i / max(n, 1)),
                                        cancelled=task.isCanceled, mapper=qt_map)
            payloads, sp_errs, notes = {}, {}, []
            http = QgisHttp()
            for i, key in enumerate(specials):
                if task.isCanceled():
                    break
                base = 5 + span + (95 - span) * i / len(specials)
                try:
                    st = settings[key]
                    if key == "census" and not st.get("codes"):
                        from . import census as _c
                        chars = _c.load_characteristics(http)
                        self._loaded_chars = chars
                        sel = _c.default_selection(chars)
                        st["codes"] = [(c, n) for c, n in chars if c in sel]
                    payloads[key] = special.fetch(key, http, bbox, st, cache, cancelled=task.isCanceled, log=notes.append,
                                                  progress=lambda f, b=base: task.setProgress(b + (95 - span) / len(specials) * f))
                except Exception as e:
                    sp_errs[key] = str(e)
                task.setProgress(base + (95 - span) / len(specials))
            return res, errs, len(jobs), payloads, sp_errs, notes

        def done(ok, result, err):
            if unknown:
                self._fill_sources_tree()
            if not ok and not result:
                if err:
                    self._fail("Search", err)
                else:
                    self.set_status("Search cancelled.")
                return
            res, errors, n_jobs, payloads, sp_errs, notes = result
            if getattr(self, "_loaded_chars", None):
                import time as _t
                self.store.data["census_chars"] = {"at": _t.time(), "codes": self._loaded_chars}
                self.store.save()
                self._loaded_chars = None
                self._refresh_census_panel()
            self.stac_results, self.special_results, self.special_skipped = res, payloads, skipped
            self.special_settings_used = settings
            self._build_results()
            n_items = sum(len(e["entries"]) for e in self._groups.values())
            msg = (f"{n_items} scenes/tiles in {len(self._groups)} collections"
                   + (f" + {len(payloads)} data service result(s)" if payloads else "")
                   + f", from {n_jobs} collections searched.")
            from qgis.core import QgsMessageLog
            if errors:
                msg += f" {len(errors)} collection(s) didn't answer."
                for u, c, e in errors:
                    QgsMessageLog.logMessage(f"{u} {c}: {e}", "GlobeTrotter")
            for k, e in sp_errs.items():
                msg += f" {SPECIAL[k][1]} failed."
                QgsMessageLog.logMessage(f"{k}: {e}", "GlobeTrotter")
            for m in notes:
                QgsMessageLog.logMessage(m, "GlobeTrotter")
            if errors or sp_errs:
                msg += " Details in Log Messages."
            self.set_status(msg)

        self._start("GlobeTrotter: search", work, done, self.search_btn,
                    lambda p: f"Searching… {p:.0f}%")

    # ====================================================================== results tree
    def _build_results(self):
        self._syncing = True
        self.results.clear()
        self._more_open = set()
        groups = OrderedDict()
        cat_order = [c["url"] for c in self.store.catalogs]
        for url in cat_order:
            for item in self.stac_results.get(url, []):
                cid = item.get("collection") or "?"
                col = self.store.collection(url, cid)
                cat = item_category(item, col)
                g = groups.setdefault(cid, {"cat": cat, "title": (col or {}).get("title") or cid, "col": col,
                                            "entries": OrderedDict()})
                e = g["entries"].setdefault(item["id"], {"item": item, "urls": []})
                if url not in e["urls"]:
                    e["urls"].append(url)
        for g in groups.values():
            g["entries"] = OrderedDict(sorted(g["entries"].items(),
                                              key=lambda kv: (kv[1]["item"].get("properties") or {}).get("datetime") or "",
                                              reverse=True))
        self._groups = groups
        bold = QFont()
        bold.setBold(True)
        counts = {}
        for key, label in CATEGORIES:
            cat_groups = [(cid, g) for cid, g in groups.items() if g["cat"] == key]
            sp = [k for k, (c, *_r) in SPECIAL.items() if c == key and k in self.special_results]
            skipped = [k for k, (c, *_r) in SPECIAL.items() if c == key and k in self.special_skipped]
            if not cat_groups and not sp and not skipped:
                continue
            n_scenes = sum(len(g["entries"]) for _cid, g in cat_groups)
            counts[key] = n_scenes + len(sp)
            parts = [label]
            if cat_groups:
                parts.append(f"{len(cat_groups)} collection{'s' * (len(cat_groups) != 1)} · {n_scenes} results")
            if sp:
                parts.append(f"{len(sp)} dataset{'s' * (len(sp) != 1)}")
            top = QTreeWidgetItem([" · ".join(parts)])
            top.setData(0, USER, ("category", key))
            top.setFlags(top.flags() | CHECKABLE)
            top.setCheckState(0, UNCHECKED)
            top.setFont(0, bold)
            top.setBackground(0, QColor("#e8eef6"))
            self.results.addTopLevelItem(top)
            for cid, g in sorted(cat_groups, key=lambda kv: kv[1]["title"].lower()):
                top.addChild(self._collection_row(cid, g))
            for k in sp:
                p = self.special_results[k]
                row = QTreeWidgetItem([p["summary"], "", "", "", "", SPECIAL[k][2], "GPKG + CSV"])
                row.setData(0, USER, ("special", k))
                row.setFlags(row.flags() | CHECKABLE)
                row.setCheckState(0, UNCHECKED)
                top.addChild(row)
            for k in skipped:
                row = QTreeWidgetItem([f"{SPECIAL[k][1]} · {self.special_skipped[k]}", "", "", "", "", SPECIAL[k][2], ""])
                row.setDisabled(True)
                row.setData(0, USER, ("skipped", k))
                top.addChild(row)
            top.setExpanded(True)
        self._update_category_boxes(counts)
        self._syncing = False
        self._apply_result_filters()
        self._update_checked()

    def _collection_row(self, cid, g):
        entries = list(g["entries"].values())
        rows = [stac.item_row(e["item"]) for e in entries]
        clouds = [r["cloud"] for r in rows if isinstance(r["cloud"], (int, float))]
        gsds = [r["gsd"] for r in rows if isinstance(r["gsd"], (int, float))] or \
               ([g["col"]["gsd"]] if g["col"] and isinstance(g["col"].get("gsd"), (int, float)) else [])
        sats = []
        for r in rows:
            sid = satellites.lookup(r["platform"], r["collection"], r["id"])
            name = satellites.SATELLITES[sid]["name"] if sid else (r["platform"] or "")
            if name and name not in sats:
                sats.append(name)
        urls = []
        for e in entries:
            urls += [u for u in e["urls"] if u not in urls]
        names = [short_catalog(self.store.catalog(u) or {"url": u, "name": u}) for u in urls]
        srcs = " + ".join(names) if len(names) <= 2 else f"{len(names)} catalogs"
        n = len(entries)
        unit = "scene" if (g["cat"] in ("imagery", "radar")) else "result"
        col = QTreeWidgetItem([f"{g['title']} · {n} {unit}{'s' * (n != 1)}",
                               rows[0]["datetime"][:10] if rows else "",
                               f"{min(clouds):.1f}" if clouds else "–",
                               f"{min(gsds):g} m" if gsds else "",
                               (sats[0] + (f" +{len(sats) - 1}" if len(sats) > 1 else "")) if sats else "",
                               srcs, ""])
        col.setToolTip(R_NAME, f"{cid}\nNewest {rows[0]['datetime'][:10] if rows else ''} · lowest cloud shown in Cloud")
        col.setToolTip(R_SAT, ", ".join(sats))
        col.setToolTip(R_SRC, ", ".join(names))
        col.setData(0, USER, ("collection", cid))
        col.setFlags(col.flags() | CHECKABLE)
        col.setCheckState(0, UNCHECKED)
        f = QFont()
        f.setBold(True)
        col.setFont(R_NAME, f)
        for e, r in zip(entries, rows):
            col.addChild(self._item_row(cid, e, r))
        more = QTreeWidgetItem([""])
        more.setData(0, USER, ("more", cid))
        more.setForeground(0, QColor("#1a5fb4"))
        col.addChild(more)
        return col

    def _item_row(self, cid, e, r):
        item = e["item"]
        sid = satellites.lookup(r["platform"], r["collection"], r["id"])
        srcs = [short_catalog(self.store.catalog(u) or {"url": u, "name": u}) for u in e["urls"]]
        assets = stac.raster_assets(item)
        it = QTreeWidgetItem([r["id"], r["datetime"][:10],
                              f"{r['cloud']:.1f}" if isinstance(r["cloud"], (int, float)) else "–",
                              f"{r['gsd']:g}" if isinstance(r["gsd"], (int, float)) else "",
                              satellites.SATELLITES[sid]["name"] if sid else (r["platform"] or ""),
                              srcs[0] if len(srcs) == 1 else f"{len(srcs)} catalogs",
                              assets[0] if len(assets) == 1 else ("" if assets else stac.no_asset_reason(item))])
        it.setToolTip(R_SRC, ", ".join(srcs))
        it.setToolTip(R_NAME, json.dumps(item.get("properties", {}), indent=1)[:1500])
        it.setData(0, USER, ("item", cid, item["id"]))
        it.setData(R_SAT, USER, sid)
        if assets:
            it.setFlags(it.flags() | CHECKABLE)
            it.setCheckState(0, UNCHECKED)
        if len(assets) > 1:
            it.setData(R_FILE, USER, assets)  # combo is created when the row is first shown
        return it

    def _ensure_combo(self, it):
        assets = it.data(R_FILE, USER)
        if assets and self.results.itemWidget(it, R_FILE) is None:
            combo = QComboBox()
            combo.addItems(assets)
            self.results.setItemWidget(it, R_FILE, combo)

    def _children(self, it):
        return [it.child(j) for j in range(it.childCount())]

    def _kind(self, it):
        d = it.data(0, USER)
        return d[0] if d else None

    def _apply_result_filters(self):
        if not hasattr(self, "_groups"):
            return
        t = self.res_filter.text().lower().strip()
        newest, clear = self.newest_only.isChecked(), self.clear_only.isChecked()
        for i in range(self.results.topLevelItemCount()):
            top = self.results.topLevelItem(i)
            any_vis = False
            for row in self._children(top):
                kind = self._kind(row)
                if kind != "collection":
                    vis = not t or t in row.text(0).lower()
                    row.setHidden(not vis)
                    any_vis |= vis
                    continue
                cid = row.data(0, USER)[1]
                col_match = bool(t) and t in row.text(0).lower()
                items = [c for c in self._children(row) if self._kind(c) == "item"]
                more = next(c for c in self._children(row) if self._kind(c) == "more")
                ok = []
                for c in items:
                    hay = " ".join(c.text(k) for k in (R_NAME, R_DATE, R_SAT, R_SRC)).lower()
                    good = (not t or col_match or t in hay)
                    if clear:
                        try:
                            good = good and float(c.text(R_CLOUD)) < 10
                        except ValueError:
                            pass  # no cloud value (DEM, radar…): keep
                    ok.append(good)
                shown = 0
                limit = 1 if newest else (None if cid in self._more_open else SHOW_FIRST)
                hidden_extra = 0
                for c, good in zip(items, ok):
                    show = good and (limit is None or shown < limit)
                    if good and not show:
                        hidden_extra += 1
                    c.setHidden(not show)
                    if show:
                        shown += 1
                        if row.isExpanded():
                            self._ensure_combo(c)
                more.setHidden(hidden_extra == 0 or newest)
                more.setText(0, f"Show {hidden_extra} more")
                row.setHidden(shown == 0 and not col_match)
                any_vis |= not row.isHidden()
            top.setHidden(not any_vis)

    def _results_clicked(self, it, col):
        if self._kind(it) == "more":
            self._more_open.add(it.data(0, USER)[1])
            self._apply_result_filters()
        if self._kind(it) == "collection":
            for c in self._children(it):
                if self._kind(c) == "item" and not c.isHidden():
                    self._ensure_combo(c)

    def _toggle_expand_all(self):
        expand = self.expand_btn.text() == "Expand all"
        for i in range(self.results.topLevelItemCount()):
            top = self.results.topLevelItem(i)
            top.setExpanded(True)
            for row in self._children(top):
                row.setExpanded(expand)
        self.expand_btn.setText("Collapse all" if expand else "Expand all")
        self._apply_result_filters()

    def _results_check_changed(self, it, col):
        if getattr(self, "_syncing", False) or col != 0:
            return
        self._syncing = True
        state = it.checkState(0)
        kind = self._kind(it)
        if kind in ("category", "collection") and state != PARTIAL:
            self._set_down(it, state)
        parent = it.parent()
        while parent is not None:
            self._sync_up(parent)
            parent = parent.parent()
        self._syncing = False
        self._update_checked()

    def _set_down(self, it, state):
        for c in self._children(it):
            if c.isHidden() or c.isDisabled() or not (c.flags() & CHECKABLE):
                continue
            c.setCheckState(0, state)
            if self._kind(c) == "collection":
                self._set_down(c, state)

    def _sync_up(self, it):
        kids = [c for c in self._children(it) if (c.flags() & CHECKABLE) and not c.isDisabled()]
        states = {c.checkState(0) for c in kids}
        it.setCheckState(0, CHECKED if states == {CHECKED} else (UNCHECKED if states <= {UNCHECKED} else PARTIAL))

    def _checked_rows(self):
        out = []

        def walk(it):
            for c in self._children(it):
                k = self._kind(c)
                if k in ("item", "special") and c.checkState(0) == CHECKED:
                    out.append(c)
                elif k in ("category", "collection"):
                    walk(c)
        for i in range(self.results.topLevelItemCount()):
            walk(self.results.topLevelItem(i))
        return out

    def _update_checked(self):
        rows = self._checked_rows()
        n = len(rows)
        self.dl_btn.set_idle_text(f"Download {n} checked" if n else "Download checked")
        self.checked_label.setText(f"{n} checked · right-click a row for Satellite info, Zoom to, Footprint" if n else
                                   "Right-click a row for Satellite info, Zoom to and Footprint.")

    def _entry(self, row):
        _k, cid, iid = row.data(0, USER)
        return self._groups[cid]["entries"][iid]

    def _asset_of(self, row):
        combo = self.results.itemWidget(row, R_FILE)
        if combo is not None:
            return combo.currentText()
        assets = row.data(R_FILE, USER)
        return assets[0] if assets else row.text(R_FILE)

    def _chosen(self, rows=None):
        """([(catalog_url, item, asset)], [special keys]) for checked rows (or the given rows)."""
        rows = rows if rows is not None else self._checked_rows()
        imgs, sp = [], []
        for r in rows:
            k = self._kind(r)
            if k == "item":
                e = self._entry(r)
                key = self._asset_of(r)
                if key and not key.startswith("("):
                    imgs.append((e["urls"][0], e["item"], key))
            elif k == "special":
                sp.append(r.data(0, USER)[1])
        return imgs, sp

    def _resolve(self, url, item, key, tmpdir):
        """A GDAL-openable path for an item's asset (signed, or NASA-authenticated, if needed)."""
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

    @staticmethod
    def _add_pointcloud(path):
        """Show a downloaded point cloud (COPC is read natively from QGIS 3.26; older versions skip it)."""
        try:
            from qgis.core import QgsPointCloudLayer
        except ImportError:
            return
        provider = "copc" if path.lower().endswith(".copc.laz") else "pdal"
        lyr = QgsPointCloudLayer(path, os.path.basename(path), provider)
        if lyr.isValid():
            QgsProject.instance().addMapLayer(lyr)

    # ====================================================================== right-click menu
    def _results_menu(self, pos):
        it = self.results.itemAt(pos)
        kind = self._kind(it) if it else None
        if kind not in ("item", "collection", "special"):
            return
        m = QMenu(self.results)
        acts = {}
        if kind == "item":
            sid = it.data(R_SAT, USER)
            if sid:
                acts[m.addAction(f"Satellite info: {satellites.SATELLITES[sid]['name']}")] = lambda: self.open_satellite(sid)
            acts[m.addAction("Zoom to")] = lambda: self._zoom_to([self._entry(it)["item"]])
            acts[m.addAction("Show footprint")] = lambda: self._footprints([self._entry(it)["item"]], self._entry(it)["item"]["id"])
            if it.flags() & CHECKABLE:
                acts[m.addAction("Add to map (stream)")] = lambda: self._stream([it])
        elif kind == "collection":
            cid = it.data(0, USER)[1]
            items = [e["item"] for e in self._groups[cid]["entries"].values()]
            acts[m.addAction("Zoom to")] = lambda: self._zoom_to(items)
            acts[m.addAction("Show footprints")] = lambda: self._footprints(items, self._groups[cid]["title"])
            acts[m.addAction("Show all scenes")] = lambda: (self._more_open.add(cid), it.setExpanded(True),
                                                            self._apply_result_filters())
        else:
            key = it.data(0, USER)[1]
            acts[m.addAction("Add to map")] = lambda: self._stream([it])
            if key == "nslidar":
                acts[m.addAction("Open Elevation Explorer")] = lambda: QDesktopServices.openUrl(QUrl(nsgi.EXPLORER))
            acts[m.addAction("Settings…")] = lambda: self.open_category(SPECIAL[key][0])
        chosen = m.exec(self.results.viewport().mapToGlobal(pos))
        if chosen in acts:
            acts[chosen]()

    def _item_bbox(self, item):
        b = item.get("bbox")
        if b and len(b) >= 4:
            return b[:2] + b[-2:] if len(b) == 6 else b
        if item.get("geometry"):
            env = ogr.CreateGeometryFromJson(json.dumps(item["geometry"])).GetEnvelope()
            return [env[0], env[2], env[1], env[3]]
        return None

    def _zoom_to(self, items):
        boxes = [b for b in (self._item_bbox(i) for i in items) if b]
        if not boxes:
            return
        r = QgsRectangle(min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))
        tr = QgsCoordinateTransform(WGS84, self.canvas.mapSettings().destinationCrs(), QgsProject.instance())
        self.canvas.setExtent(tr.transformBoundingBox(r))
        self.canvas.refresh()

    # ====================================================================== footprints, stream
    def add_footprints(self):
        if not getattr(self, "_groups", None):
            return
        items = [e["item"] for g in self._groups.values() for e in g["entries"].values()]
        self._footprints(items, "GlobeTrotter footprints")

    def _footprints(self, items, name):
        lyr = QgsVectorLayer("Polygon?crs=EPSG:4326", name, "memory")
        pr = lyr.dataProvider()
        pr.addAttributes([field("item", str), field("collection", str), field("category", str),
                          field("datetime", str), field("cloud", float), field("gsd", float)])
        lyr.updateFields()
        feats = []
        for item in items:
            if not item.get("geometry"):
                continue
            f = QgsFeature(lyr.fields())
            f.setGeometry(QgsGeometry.fromWkt(ogr.CreateGeometryFromJson(json.dumps(item["geometry"])).ExportToWkt()))
            row = stac.item_row(item)
            f.setAttributes([row["id"], row["collection"], LABEL[item_category(item)], row["datetime"],
                             row["cloud"], row["gsd"]])
            feats.append(f)
        pr.addFeatures(feats)
        lyr.updateExtents()
        lyr.renderer().setSymbol(QgsFillSymbol.createSimple(
            {"color": "255,120,0,15", "outline_color": "255,120,0,200", "outline_width": "0.4"}))
        QgsProject.instance().addMapLayer(lyr)

    def stream_checked(self):
        rows = self._checked_rows() or [r for r in self.results.selectedItems() if self._kind(r) in ("item", "special")]
        if not rows:
            self.set_status("Tick or select rows first.")
            return
        self._stream(rows)

    def _stream(self, rows):
        imgs, sp = self._chosen(rows)
        n_sp = 0
        for key in sp:
            for lyr in special.layers(self.special_results[key], self.special_settings_used.get(key, {})):
                QgsProject.instance().addMapLayer(lyr)
                n_sp += 1
        if not imgs:
            if sp:
                self.set_status(f"Added {n_sp} data layer(s) to the map (not saved; Download saves them).")
            return
        tmpdir = tempfile.mkdtemp(prefix="globetrotter_")

        def work(task):
            out = []
            for i, (url, item, key) in enumerate(imgs):
                if task.isCanceled():
                    break
                out.append((f"{item['id']} [{key}]", self._resolve(url, item, key, tmpdir)))
                task.setProgress(100 * (i + 1) / len(imgs))
            return out

        def done(ok, layers, err):
            if not ok:
                self._fail("Add to map", err)
                return
            for name, path in layers:
                lyr = QgsRasterLayer(path, name, "gdal")
                if lyr.isValid():
                    QgsProject.instance().addMapLayer(lyr)
            self.set_status(f"Added {len(layers) + n_sp} layer(s), streamed from the archive. "
                            "Planetary Computer links expire after about an hour; download to keep.")

        self._start("GlobeTrotter: open layers", work, done, self.dl_btn, lambda p: f"Opening layers… {p:.0f}%")

    # ====================================================================== download
    def download_checked(self):
        imgs, sp = self._chosen()
        if not imgs and not sp:
            self.set_status("Tick the results you want first.")
            return
        out_dir = self.out_dir.filePath() or self.default_out_dir()
        try:
            os.makedirs(out_dir, exist_ok=True)
        except OSError as e:
            self.set_status(f"Can't create the output folder: {e}")
            return
        if imgs and not (self.fmt_tif.isChecked() or self.fmt_cad.isChecked()):
            self.set_status("Pick at least one image format under Download › Change….")
            return
        if imgs and self.clip.isChecked() and self.area_rect is None:
            self.set_status("Set an area, or untick Clip to area.")
            return
        if imgs and not self.clip.isChecked() and len(imgs) > 3:
            if QMessageBox.question(self, "Full scenes", f"Download {len(imgs)} full scenes without clipping? "
                                    "Each can be hundreds of MB.") != YES:
                return
        self._save_settings()
        out_crs = None if self.keep_crs.isChecked() else self.out_crs.crs()

        # Census / property: build and save on this thread (memory layers), GeoPackage + CSV.
        saved = []
        for lyr in [l for key in sp for l in special.layers(self.special_results[key],
                                                              self.special_settings_used.get(key, {}))]:
            base = os.path.join(out_dir, export.safe_name(lyr.name()))
            for ext, drv in ((".gpkg", "GPKG"), (".csv", "CSV")):
                ok, msg = write_vector(lyr, base + ext, drv, out_crs)
                if ok:
                    saved.append(base + ext)
                else:
                    from qgis.core import QgsMessageLog
                    QgsMessageLog.logMessage(f"{lyr.name()} {ext}: {msg}", "GlobeTrotter")
            if self.add_dl.isChecked() and os.path.exists(base + ".gpkg"):
                g = QgsVectorLayer(base + ".gpkg", lyr.name(), "ogr")
                if g.isValid():
                    g.setRenderer(lyr.renderer().clone())
                    g.setOpacity(lyr.opacity())
                    QgsProject.instance().addMapLayer(g)
        whole = [(u, os.path.join(out_dir, rel)) for key in sp
                 for u, rel in special.files(self.special_results[key], self.special_settings_used.get(key, {}))]
        whole = [(u, p) for u, p in whole if not os.path.exists(p)]  # already downloaded earlier
        if sum(1 for u, _p in whole if isinstance(u, str)) > 25 and QMessageBox.question(
                self, "Point clouds", f"Download {len(whole)} point-cloud files? Each is often 50–500 MB. "
                "(Untick 'Download the point-cloud files' in Sources to save just the tile outlines.)") != YES:
            whole = []
        if not imgs and not whole:
            self.set_status(f"Saved {len(saved)} file(s) to {out_dir}.")
            return

        dst_wkt, bounds, bounds_srs = None, None, None
        if out_crs is not None:
            dst_wkt = out_crs.authid() if out_crs.authid().upper().startswith("EPSG:") else out_crs.toWkt(WKT_GDAL)
            if self.clip.isChecked():
                r = QgsCoordinateTransform(self.area_crs, out_crs, QgsProject.instance()).transformBoundingBox(self.area_rect)
                bounds = (r.xMinimum(), r.yMinimum(), r.xMaximum(), r.yMaximum())
        elif self.clip.isChecked():
            bounds, bounds_srs = tuple(self.bbox_4326()), "EPSG:4326"
        want_tif, want_cad, resample = self.fmt_tif.isChecked(), self.fmt_cad.isChecked(), self.resample.currentText()
        tmpdir = tempfile.mkdtemp(prefix="globetrotter_")
        self.set_status("")

        def work(task):
            done_files, errors = [], []
            n = len(imgs) + len(whole)
            for i, (url, item, key) in enumerate(imgs):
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
            for j, (u, path) in enumerate(whole):
                if task.isCanceled():
                    break
                i = len(imgs) + j
                try:
                    prog = lambda f, i=i: task.setProgress(100 * (i + f) / n)
                    if isinstance(u, dict):  # map-service raster rendered for the area (NS provincial layers)
                        os.makedirs(os.path.dirname(path), exist_ok=True)
                        nsprov.export_raster(QgisHttp(), u, path, progress=prog, cancelled=task.isCanceled)
                    else:
                        export.download_file(u, path, progress=prog, cancelled=task.isCanceled)
                    done_files.append(path)
                except Exception as e:
                    errors.append(f"{os.path.basename(path)}: {e}")
                task.setProgress(100 * (i + 1) / n)
            return done_files, errors

        def done(ok, result, err):
            if not ok and not result:
                self._fail("Download", err)
                return
            files, errors = result
            if self.add_dl.isChecked():
                for f in files:
                    if f.lower().endswith((".laz", ".las")):
                        self._add_pointcloud(f)
                        continue
                    lyr = QgsRasterLayer(f, os.path.basename(f), "gdal")
                    if lyr.isValid():
                        QgsProject.instance().addMapLayer(lyr)
            msg = f"Saved {len(files) + len(saved)} file(s) to {out_dir}."
            if errors:
                msg += f" {len(errors)} failed (see Log Messages)."
                from qgis.core import QgsMessageLog
                for e in errors:
                    QgsMessageLog.logMessage(e, "GlobeTrotter")
            self.set_status(msg)

        n_items = len(imgs) + len(whole)
        self._start("GlobeTrotter: download", work, done, self.dl_btn,
                    lambda p: f"Downloading {min(n_items, int(p / 100 * n_items) + 1)} of {n_items}… {p:.0f}%")
