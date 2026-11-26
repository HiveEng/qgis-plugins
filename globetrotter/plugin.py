import os

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QIcon
try:  # Qt6 / QGIS 4 moved QAction to QtGui
    from qgis.PyQt.QtGui import QAction
except ImportError:
    from qgis.PyQt.QtWidgets import QAction

RIGHT = getattr(Qt, "RightDockWidgetArea", None) or Qt.DockWidgetArea.RightDockWidgetArea


class GlobeTrotterPlugin:
    def __init__(self, iface):
        self.iface = iface
        self.dock = None
        self.action = None

    def initGui(self):
        icon = QIcon(os.path.join(os.path.dirname(__file__), "icon.svg"))
        self.action = QAction(icon, "GlobeTrotter: search && download imagery", self.iface.mainWindow())
        self.action.setCheckable(True)
        self.action.toggled.connect(self.toggle)
        self.iface.addToolBarIcon(self.action)
        self.iface.addPluginToWebMenu("&GlobeTrotter", self.action)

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
        self.iface.removePluginWebMenu("&GlobeTrotter", self.action)
        self.iface.removeToolBarIcon(self.action)
