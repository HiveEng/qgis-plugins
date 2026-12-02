"""Sources tab: every source GlobeTrotter can search, grouped by the eight categories.

STAC collections (from every catalog) and the non-STAC sources (Census, CHSP, NB and NS property) sit side by
side. Ticked sources are searched. Census and property sources carry their settings in a panel under them.
"""
import csv
import os
import time

from qgis.PyQt.QtGui import QFont
from qgis.PyQt.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QGridLayout, QHBoxLayout, QInputDialog, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox, QPushButton, QSpinBox, QTreeWidget,
    QTreeWidgetItem, QVBoxLayout, QWidget,
)

from . import census, earthdata, federal, municipal, nrcan, nsgi, nsprov, special
from .categories import CATEGORIES, KEYWORDS, LABEL, SPECIAL, collection_category
from .net import QgisHttp
from .widgets import CHECKABLE, CHECKED, CUSTOM_MENU, PARTIAL, STRETCH, TO_CONTENTS, UNCHECKED, USER, _e

YES = _e(QMessageBox, "Yes", "StandardButton.Yes")


class SourcesTab:
    # ====================================================================== build
    def _build_sources_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        self.src_info = QLabel("")
        self.src_info.setWordWrap(True)
        lay.addWidget(self.src_info)
        row = QHBoxLayout()
        self.src_filter = QLineEdit()
        self.src_filter.setPlaceholderText("Find a source (e.g. lidar, census, landsat)")
        self.src_filter.textChanged.connect(self._filter_sources_tree)
        row.addWidget(self.src_filter, 1)
        for text, on in (("Tick shown", True), ("Untick shown", False)):
            b = QPushButton(text)
            b.setToolTip("Applies to the sources the search box is showing")
            b.clicked.connect(lambda _=False, on=on: self._tick_shown(on))
            row.addWidget(b)
        lay.addLayout(row)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Category / source", "Publisher", "Coverage", "Pixel"])
        self.tree.header().setSectionResizeMode(0, STRETCH)
        for i in (1, 2, 3):
            self.tree.header().setSectionResizeMode(i, TO_CONTENTS)
        self.tree.itemChanged.connect(self._tree_check_changed)
        self.tree.setContextMenuPolicy(CUSTOM_MENU)
        self.tree.customContextMenuRequested.connect(self._sources_menu)
        lay.addWidget(self.tree, 1)
        r = QHBoxLayout()
        for text, fn in (("Refresh now", lambda: self.refresh_sources(force=True)),
                         ("Add catalog URL…", self.add_catalog), ("Discover more catalogs…", self.discover),
                         ("Export list (CSV)", self.export_sources_csv)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            r.addWidget(b)
        self.nasa_btn = QPushButton()
        self.nasa_btn.clicked.connect(self.nasa_login_dialog)
        r.addWidget(self.nasa_btn)
        self._update_nasa_btn()
        lay.addLayout(r)
        r2 = QHBoxLayout()
        r2.addWidget(QLabel("Right-click a source to turn its whole catalog off or remove it."), 1)
        self.refresh_days = QSpinBox()
        self.refresh_days.setRange(1, 90)
        self.refresh_days.setValue(int(self.store.data.get("refresh_days", 7)))
        self.refresh_days.setPrefix("Auto-refresh every ")
        self.refresh_days.setSuffix(" days")
        self.refresh_days.valueChanged.connect(self._set_refresh_days)
        r2.addWidget(self.refresh_days)
        lay.addLayout(r2)
        return w

    # ====================================================================== tree
    def _fill_sources_tree(self):
        self._filling = True
        expanded = {self.tree.topLevelItem(i).data(0, USER)[1] for i in range(self.tree.topLevelItemCount())
                    if self.tree.topLevelItem(i).isExpanded()}
        self.tree.clear()
        bold = QFont()
        bold.setBold(True)
        cat_items = {}
        for key, label in CATEGORIES:
            top = QTreeWidgetItem([label, "", "", ""])
            top.setData(0, USER, ("category", key))
            top.setFlags(top.flags() | CHECKABLE)
            top.setFont(0, bold)
            self.tree.addTopLevelItem(top)
            cat_items[key] = top
        total, new = 0, 0
        for cat in self.store.catalogs:
            cat_on = self.store.is_included(cat["url"])
            for c in self.store.collections(cat["url"]):
                gsd = c.get("gsd")
                cover = f"{c['start'][:4] or '?'}–{c['end'][:4] or 'now'}"
                ch = QTreeWidgetItem([c["title"], cat["name"] + ("" if cat_on else " (catalog off)"), cover,
                                      "" if gsd is None else f"{gsd:g} m"])
                ch.setToolTip(0, f"{c['id']}\n\n{c['description'][:800]}")
                ch.setData(0, USER, ("collection", cat["url"], c["id"]))
                ch.setData(1, USER, " ".join([c["id"], c["description"], " ".join(map(str, c.get("keywords", [])))]).lower())
                ch.setFlags(ch.flags() | CHECKABLE)
                ch.setCheckState(0, CHECKED if self.store.is_included(cat["url"], c["id"]) else UNCHECKED)
                ch.setDisabled(not cat_on)
                if c.get("new"):
                    ch.setFont(0, bold)
                    new += 1
                cat_items[collection_category(c)].addChild(ch)
                total += 1
        for key, (cat, name, pub, cover, unit) in SPECIAL.items():
            ch = QTreeWidgetItem([name, pub, cover, unit])
            ch.setData(0, USER, ("special", key))
            ch.setData(1, USER, f"{name} {pub} {KEYWORDS[key]}".lower())
            ch.setFlags(ch.flags() | CHECKABLE)
            ch.setCheckState(0, CHECKED if self.store.special_included(key) else UNCHECKED)
            cat_items[cat].addChild(ch)
            panel_row = QTreeWidgetItem([""])
            panel_row.setData(0, USER, ("panel", key))
            ch.addChild(panel_row)
            panel_row.setFirstColumnSpanned(True)
            self.tree.setItemWidget(panel_row, 0, self._special_panel(key))
            total += 1
        for key, top in cat_items.items():
            self._update_category_row(top)
            top.setExpanded(key in expanded)
        when = max(self.store.data["refreshed"].values() or [0]) if self.store.data.get("refreshed") else 0
        when_s = time.strftime("%Y-%m-%d %H:%M", time.localtime(when)) if when else "never"
        self.src_info.setText(f"{len(self.store.catalogs)} catalogs and {len(SPECIAL)} data services · {total} sources"
                              + (f" · {new} new (bold)" if new else "") + f" · refreshed {when_s} · ticked sources are searched")
        self._filter_sources_tree(self.src_filter.text())
        self._filling = False
        if hasattr(self, "_update_category_boxes"):
            self._update_category_boxes()

    def _source_children(self, top):
        return [top.child(j) for j in range(top.childCount())]

    def _update_category_row(self, top):
        kids = [k for k in self._source_children(top) if not k.isDisabled()]
        on = sum(1 for k in kids if k.checkState(0) == CHECKED)
        key = top.data(0, USER)[1]
        top.setText(0, f"{LABEL[key]} · {len(kids)} sources" + ("" if on == len(kids) else f", {on} ticked"))
        top.setCheckState(0, CHECKED if kids and on == len(kids) else (UNCHECKED if on == 0 else PARTIAL))

    def _tree_check_changed(self, item, col):
        if self._filling or col != 0:
            return
        data = item.data(0, USER) or ()
        on = item.checkState(0) == CHECKED
        self._filling = True
        if data and data[0] == "category":
            for k in self._source_children(item):
                if not k.isDisabled():
                    k.setCheckState(0, CHECKED if on else UNCHECKED)
                    self._store_source_check(k, on, save=False)
            self.store.save()
            self._update_category_row(item)
        elif data and data[0] in ("collection", "special"):
            self._store_source_check(item, on)
            self._update_category_row(item.parent())
        self._filling = False

    def _store_source_check(self, item, on, save=True):
        data = item.data(0, USER)
        if data[0] == "collection":
            self.store.set_included(data[1], data[2], on, save=save)
        elif data[0] == "special":
            self.store.set_special_included(data[1], on)

    def _tick_shown(self, on):
        self._filling = True
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            for k in self._source_children(top):
                if not k.isHidden() and not k.isDisabled():
                    k.setCheckState(0, CHECKED if on else UNCHECKED)
                    self._store_source_check(k, on, save=False)
            self._update_category_row(top)
        self.store.save()
        self._filling = False

    def _filter_sources_tree(self, text):
        t = (text or "").lower()
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            any_vis = False
            for k in self._source_children(top):
                hay = " ".join([k.text(0), k.text(1), k.data(1, USER) or ""]).lower()
                vis = not t or t in hay
                k.setHidden(not vis)
                any_vis |= vis
            top.setHidden(bool(t) and not any_vis and t not in top.text(0).lower())
            if t:
                top.setExpanded(any_vis)

    def open_category(self, key):
        """Show a category (and its settings panels) on the Sources tab — the ⚙ buttons on Search use this."""
        self.tabs.setCurrentWidget(self.sources_tab)
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            if top.data(0, USER)[1] == key:
                top.setExpanded(True)
                for k in self._source_children(top):
                    if (k.data(0, USER) or ("",))[0] == "special":
                        k.setExpanded(True)
                self.tree.scrollToItem(top)
                self.tree.setCurrentItem(top)

    def _sources_menu(self, pos):
        it = self.tree.itemAt(pos)
        data = it.data(0, USER) if it else None
        if not data or data[0] != "collection":
            return
        url = data[1]
        cat = self.store.catalog(url) or {"name": url}
        m = QMenu(self.tree)
        on = self.store.is_included(url)
        a1 = m.addAction(f"Turn {'off' if on else 'on'} the whole catalog: {cat['name']}")
        a2 = m.addAction(f"Remove catalog {cat['name']}…")
        chosen = m.exec(self.tree.viewport().mapToGlobal(pos))
        if chosen == a1:
            self.store.set_included(url, None, not on)
            self._fill_sources_tree()
        elif chosen == a2:
            if QMessageBox.question(self, "Remove catalog", f"Remove {cat['name']} from your sources?") == YES:
                self.store.remove_catalog(url)
                self._fill_sources_tree()

    # ====================================================================== census / property settings panels
    def _special_panel(self, key):
        st = self.store.special_settings(key)
        w = QWidget()
        form = QFormLayout(w)
        form.setContentsMargins(24, 4, 8, 6)
        if key == "census":
            level = QComboBox()
            for k, (label, *_r) in census.LEVELS.items():
                level.addItem(label, k)
            level.setCurrentIndex(max(0, level.findData(st.get("level", "DA"))))
            level.currentIndexChanged.connect(lambda _i: (st.__setitem__("level", level.currentData()), self.store.save()))
            form.addRow("Geography", level)
            vals = QHBoxLayout()
            self.census_values_label = QLabel()
            self.census_values_label.setWordWrap(True)
            vals.addWidget(self.census_values_label, 1)
            b = QPushButton("Edit values…")
            b.clicked.connect(self.edit_census_values)
            vals.addWidget(b)
            form.addRow("Values", vals)
            self.census_shade = QComboBox()
            self.census_shade.currentIndexChanged.connect(
                lambda _i: (st.__setitem__("shade", self.census_shade.currentData()), self.store.save()))
            form.addRow("Shade by", self.census_shade)
            self._refresh_census_panel()
        elif key in ("nswater", "nslidar", "nrcanflood", "nrcanpc") + special.GENERIC + nsprov.KEYS:
            extra = None
            if key == "municipal":
                opts = [("permits", "Building permits"), ("zoning", "Zoning")]
                attr, default, title = "parts", ["permits", "zoning"], "Layers"
                towns = sorted({r[0] for r in municipal.REGISTRY.values()})
                note = ("Official layers from: " + ", ".join(towns) + ". Elsewhere, ArcGIS Online is searched for "
                        "other towns' public layers; those are marked 'unverified' because anyone can publish a "
                        "copy. Each town's own fields are kept in 'Other fields'.")
                extra = "municipal"
            elif key in nsprov.KEYS:
                opts = nsprov.part_options(key)
                attr, default, title = "parts", nsprov.defaults(key), "Layers"
                note = ("Province of Nova Scotia map services. Raster maps (marked 'raster') are rendered images "
                        "of the province's layer, clipped to your area and saved as GeoTIFF (UTM 20N) on Download. "
                        "Vector layers are saved as GeoPackage + CSV.")
                if key == "nsparcels":
                    note += (" Survey-control points carry the station number and condition; take published coordinates "
                             "from the NSCRS station report, not the map position.")
                if key == "nsflood":
                    note += (" Coastal flooding: the province's projected current-day, 2050 and 2100 worst-case flood "
                             "extents above the highest high tide.")
            elif key in special.GENERIC:
                opts = federal.part_options(key)
                attr, default, title = "parts", federal.DEFAULTS[key], "Layers"
                note = {"geology": "Surficial geology is the GSC's national compilation; the detailed-maps layer shows "
                                   "where a larger-scale GSC map exists, with its download link. Bedrock is 1:5,000,000.",
                        "chn": "Canada's newer national hydrography, with catchment areas. Coverage is being released "
                               "region by region; Nova Scotia is covered.",
                        "hydrometric": "Water Survey of Canada gauges. 'Annual peak flows & levels' reads each station's "
                                       "record (up to 60 stations, largest first) and adds max and mean annual peak "
                                       "flow to the station.",
                        "climate_stn": "Every ECCC climate station in the area with its period of record. Use the "
                                       "station page link for data; IDF curves are on ECCC's climate data site.",
                        "envcon": "Protected and conserved areas (CPCAD), SARA critical habitat (some sensitive "
                                  "sites are withheld by ECCC), and NPRI facilities for the latest reporting year."}[key]
            elif key == "nswater":
                opts = [(k, label) for k, _l, _g, label in nsgi.WATER_LAYERS]
                attr, default, title = "layers", nsgi.WATER_DEFAULT, "Layers"
                note = ("Nova Scotia Topographic Database, 1:10,000. Each ticked type is saved as its own "
                        "GeoPackage + CSV. Elevations are CGVD2013.")
            elif key == "nslidar":
                opts = list(nsgi.PRODUCTS.items())
                attr, default, title = "products", nsgi.LIDAR_DEFAULT, "Products"
                note = ("Lists the province's 1 km point-cloud tiles and 1:10,000 map-sheet rasters covering your "
                        "area, with year flown, resolution and file name. The province's own files are downloaded "
                        "from its Elevation Explorer (right-click the result). For files GlobeTrotter downloads "
                        "itself, use HRDEM (NRCan, under Elevation) and CanElevation point clouds.")
            elif key == "nrcanflood":
                opts = [(k, v[0]) for k, v in nrcan.FLOOD_PARTS.items()]
                attr, default, title = "parts", nrcan.FLOOD_DEFAULT, "Layers"
                note = ("Flood extents are open water mapped from radar and optical satellites by NRCan's Emergency "
                        "Geomatics Service during floods since 2005. The flood map inventory shows where a flood "
                        "hazard map exists and who to ask for it; it doesn't contain the flood zones themselves.")
            else:
                opts = [("download_files", "Download the point-cloud files (.copc.laz)")]
                attr, default, title = None, None, "Files"
                note = ("Each tile is a whole file (often 50–500 MB), saved under Point_clouds/<project> in the "
                        "output folder. Untick to save only the tile outlines with their download links.")
            grid = QGridLayout()
            for i, (k, label) in enumerate(opts):
                cb = QCheckBox(label)
                if attr is None:
                    cb.setChecked(st.get(k, True))
                    cb.toggled.connect(lambda on, k=k: (st.__setitem__(k, on), self.store.save()))
                else:
                    cb.setChecked(k in set(st[attr] if attr in st else default))

                    def toggled(on, k=k, attr=attr, default=default, opts=opts):
                        cur = set(st[attr] if attr in st else default)
                        (cur.add if on else cur.discard)(k)
                        st[attr] = [o for o, _l in opts if o in cur]
                        self.store.save()
                    cb.toggled.connect(toggled)
                grid.addWidget(cb, i // 2, i % 2)
            form.addRow(title, grid)
            if extra == "municipal":
                period = QComboBox()
                for k, (label, _d) in municipal.PERIODS.items():
                    period.addItem(label, k)
                period.setCurrentIndex(max(0, period.findData(st.get("period", "open_12m"))))
                period.currentIndexChanged.connect(
                    lambda _i, c=period: (st.__setitem__("period", c.currentData()), self.store.save()))
                form.addRow("Permits", period)
                disc = QCheckBox("Search ArcGIS Online for other towns (unverified)")
                disc.setChecked(st.get("discover", True))
                disc.toggled.connect(lambda on: (st.__setitem__("discover", on), self.store.save()))
                form.addRow("", disc)
            n = QLabel(note)
            n.setWordWrap(True)
            n.setStyleSheet("color: gray")
            form.addRow(n)
        else:
            combo = QComboBox()
            for label, fld in special.SHADE_OPTIONS[key]:
                combo.addItem(label, fld)
            combo.setCurrentIndex(max(0, combo.findData(st.get("shade"))))
            st.setdefault("shade", combo.currentData())
            combo.currentIndexChanged.connect(lambda _i: (st.__setitem__("shade", combo.currentData()), self.store.save()))
            form.addRow("Shade by", combo)
            note = {"chsp": "StatCan's municipal table is archived: values are for 2019–2022.",
                    "ns": "Sale prices aren't published openly in Nova Scotia (PVSC releases bulk sales on request).",
                    "nb": "Last sale price and date come with each parcel."}[key]
            n = QLabel(note)
            n.setWordWrap(True)
            n.setStyleSheet("color: gray")
            form.addRow(n)
        return w

    def census_codes(self):
        """[(code, name)] ticked census values (defaults once the list is known)."""
        st = self.store.special_settings("census")
        if st.get("codes"):
            return [tuple(c) for c in st["codes"]]
        chars = (self.store.data.get("census_chars") or {}).get("codes")
        if chars:
            sel = census.default_selection([tuple(c) for c in chars])
            return [(c, n) for c, n in chars if c in sel]
        return []

    def _refresh_census_panel(self):
        codes = self.census_codes()
        if not hasattr(self, "census_values_label"):
            return
        names = [n for _c, n in codes]
        self.census_values_label.setText(f"{len(names)}: " + ", ".join(names[:6]) + ("…" if len(names) > 6 else "")
                                         if names else "Defaults (population, density, dwellings, income…)")
        st = self.store.special_settings("census")
        self.census_shade.blockSignals(True)
        self.census_shade.clear()
        for label, fld in special.census_shade_options(codes):
            self.census_shade.addItem(label, fld)
        i = self.census_shade.findData(st.get("shade") or "density_km2")
        self.census_shade.setCurrentIndex(max(0, i))
        self.census_shade.blockSignals(False)

    def edit_census_values(self):
        chars = (self.store.data.get("census_chars") or {}).get("codes")
        if chars:
            self._census_values_dialog([tuple(c) for c in chars])
            return
        self.src_info.setText("Loading the list of census values from Statistics Canada…")

        def work(task):
            return census.load_characteristics(QgisHttp())

        def done(ok, codes, err):
            if not ok:
                self.src_info.setText("Couldn't load the census value list (see Log Messages).")
                from qgis.core import QgsMessageLog
                QgsMessageLog.logMessage(err or "cancelled", "GlobeTrotter")
                return
            self.store.data["census_chars"] = {"at": time.time(), "codes": codes}
            self.store.save()
            self._fill_sources_tree()
            self._census_values_dialog(codes)

        self._start("GlobeTrotter: census value list", work, done)

    def _census_values_dialog(self, chars):
        ticked = {c for c, _n in self.census_codes()}
        dlg = QDialog(self)
        dlg.setWindowTitle(f"Census 2021 values ({len(chars)})")
        dlg.resize(560, 600)
        lay = QVBoxLayout(dlg)
        flt = QLineEdit()
        flt.setPlaceholderText("Find values (e.g. density, dwellings, income, commute, age)")
        lay.addWidget(flt)
        only = QCheckBox("Show ticked only")
        lay.addWidget(only)
        lst = QListWidget()
        for code, name in chars:
            it = QListWidgetItem(name)
            it.setFlags(it.flags() | CHECKABLE)
            it.setCheckState(CHECKED if code in ticked else UNCHECKED)
            it.setData(USER, code)
            lst.addItem(it)

        def refilter(*_):
            t = flt.text().lower()
            for i in range(lst.count()):
                it = lst.item(i)
                it.setHidden((bool(t) and t not in it.text().lower()) or (only.isChecked() and it.checkState() != CHECKED))
        flt.textChanged.connect(refilter)
        only.toggled.connect(refilter)
        lay.addWidget(lst, 1)
        bb = QDialogButtonBox(_e(QDialogButtonBox, "Ok", "StandardButton.Ok") | _e(QDialogButtonBox, "Cancel", "StandardButton.Cancel"))
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        lay.addWidget(bb)
        if not dlg.exec():
            return
        codes = [(lst.item(i).data(USER), lst.item(i).text()) for i in range(lst.count())
                 if lst.item(i).checkState() == CHECKED]
        self.store.special_settings("census")["codes"] = codes
        self.store.save()
        self._refresh_census_panel()

    # ====================================================================== catalogs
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
            return self.store.refresh(QgisHttp(), urls, progress=lambda i, n, u: task.setProgress(100 * i / max(n, 1)),
                                      cancelled=task.isCanceled)

        def done(ok, errors, err):
            from qgis.core import QgsMessageLog
            if not ok and err:
                QgsMessageLog.logMessage(err, "GlobeTrotter")
            for u, e in (errors or {}).items():
                QgsMessageLog.logMessage(f"{u}: {e}", "GlobeTrotter")
            self._fill_sources_tree()

        self._start("GlobeTrotter: refresh sources", work, done)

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

    def discover(self):
        def work(task):
            return self.store.refresh_discovered(QgisHttp())

        def done(ok, found, err):
            if not ok:
                QMessageBox.warning(self, "STAC Index", "Could not reach stacindex.org.")
                return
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
        path, _ = QFileDialog.getSaveFileName(self, "Export source list", os.path.expanduser("~/globetrotter_sources.csv"),
                                              "CSV (*.csv)")
        if not path:
            return
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["category", "source", "publisher", "id", "from", "to", "pixel_m", "license", "ticked", "description"])
            for cat in self.store.catalogs:
                for c in self.store.collections(cat["url"]):
                    w.writerow([LABEL[collection_category(c)], c["title"], cat["name"], c["id"], c["start"], c["end"],
                                c.get("gsd") or "", c["license"], self.store.is_included(cat["url"], c["id"]),
                                c["description"].replace("\n", " ")[:1000]])
            for key, (cat, name, pub, cover, unit) in SPECIAL.items():
                w.writerow([LABEL[cat], name, pub, key, cover, "", "", "", self.store.special_included(key), ""])
        self.src_info.setText(f"Saved {path}")

    # ====================================================================== NASA login
    def _update_nasa_btn(self):
        self.nasa_btn.setText(f"NASA login: {earthdata.username()}" if earthdata.has_login() else "NASA Earthdata login…")

    def nasa_login_dialog(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("NASA Earthdata login")
        lay = QVBoxLayout(dlg)
        info = QLabel(f"Needed to download NASA data (HLS, OPERA, ASTER). Saved in QGIS's encrypted password "
                      f"store and sent only to NASA. No account? <a href='{earthdata.REGISTER_URL}'>Register free</a>.")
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
        save, remove, close = QPushButton("Save and test"), QPushButton("Remove login"), QPushButton("Close")
        for b in (save, remove, close):
            row.addWidget(b)
        lay.addLayout(row)
        remove.setEnabled(earthdata.has_login())

        def test():
            result.setText("Testing with NASA…")

            def done(ok, _r, err):
                result.setText("✔ Login works. NASA downloads are ready." if ok else
                               "✖ " + ((err or "").strip().splitlines() or ["Login failed"])[-1])
            self._start("GlobeTrotter: test NASA login", lambda t: (earthdata.forget_token(), earthdata.ensure_token()), done)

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
