import os

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QIcon
try:  # Qt6 / QGIS 4 moved QAction to QtGui
    from qgis.PyQt.QtGui import QAction
except ImportError:
    from qgis.PyQt.QtWidgets import QAction

from . import hive_common

RIGHT = getattr(Qt, "RightDockWidgetArea", None) or Qt.DockWidgetArea.RightDockWidgetArea


class GlobeTrotterPlugin:
    def __init__(self, iface):
        self.iface = iface
        self.dock = None
        self.action = None

    def initGui(self):
        icon = QIcon(os.path.join(os.path.dirname(__file__), "icon.svg"))
        self.action = QAction(icon, "GlobeTrotter", self.iface.mainWindow())
        self.action.setToolTip("GlobeTrotter: search and download imagery, elevation and radar for an area")
        self.action.setCheckable(True)
        self.action.toggled.connect(self.toggle)
        hive_common.add_to_hive(self.iface, self.action)
        self.updates = hive_common.UpdateChecker(self.iface, "globetrotter", self._installed_version())
        self.updates.start()

    @staticmethod
    def _installed_version():
        import configparser
        cp = configparser.ConfigParser(interpolation=None)
        cp.read(os.path.join(os.path.dirname(__file__), "metadata.txt"), encoding="utf-8")
        return cp.get("general", "version", fallback="0")

    def toggle(self, on):
        if on and self.dock is None:
            from .dock import GlobeTrotterDock
            self.dock = GlobeTrotterDock(self.iface)
            self.iface.addDockWidget(RIGHT, self.dock)
            self.dock.visibilityChanged.connect(self.action.setChecked)
        if self.dock is not None:
            self.dock.setVisible(on)

    def unload(self):
        if self.dock is not None:
            self.dock.unload()
            self.iface.removeDockWidget(self.dock)
            self.dock.deleteLater()
            self.dock = None
        hive_common.remove_from_hive(self.iface, self.action)
