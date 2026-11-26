"""Satellites tab: fact sheets with live orbits."""
from qgis.PyQt.QtWidgets import (QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QSplitter,
                                 QTextBrowser, QVBoxLayout, QWidget)

from . import satellites
from .net import QgisHttp
from .widgets import USER, VERTICAL


class SatellitesTab:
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

    def open_satellite(self, sid):
        """Jump to the Satellites tab showing this satellite (used by the results right-click menu)."""
        self.tabs.setCurrentWidget(self.sat_tab)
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
