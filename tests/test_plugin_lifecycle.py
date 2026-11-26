import os as _os, sys as _sys, tempfile
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_os.environ["QT_QPA_PLATFORM"] = "offscreen"; _os.environ["QGIS_CUSTOM_CONFIG_PATH"] = tempfile.mkdtemp()
_sys.path.insert(0, ROOT)
from qgis.core import QgsApplication
app = QgsApplication([], True); app.initQgis()
from qgis.gui import QgsMapCanvas, QgsMessageBar
from qgis.PyQt.QtWidgets import QMainWindow, QMenu, QToolBar
win = QMainWindow(); canvas = QgsMapCanvas(); bar = QgsMessageBar()
plug_menu = win.menuBar().addMenu("Plugins")
class Iface:
    def mainWindow(s): return win
    def mapCanvas(s): return canvas
    def messageBar(s): return bar
    def addDockWidget(s, *a): pass
    def removeDockWidget(s, *a): pass
    def activeLayer(s): return None
    def addToolBar(s, name):
        tb = QToolBar(name, win); win.addToolBar(tb); return tb
    def addPluginToMenu(s, name, action):
        m = plug_menu.findChild(QMenu, name) or plug_menu.addMenu(name); m.setObjectName(name); m.addAction(action)
    def removePluginMenu(s, name, action):
        m = plug_menu.findChild(QMenu, name); m.removeAction(action)
import globetrotter
p = globetrotter.classFactory(Iface())
p.initGui()
tb = win.findChild(QToolBar, "HiveToolbar"); hm = plug_menu.findChild(QMenu, "&Hive")
print("Hive toolbar:", tb is not None, [a.text() for a in tb.actions()])
print("Plugins > Hive menu:", [a.text() for a in hm.actions()])
print("installed version read:", p.updates.installed)
# simulate the published list containing a newer version
class F:
    def contentAsString(s): return '<plugins><pyqgis_plugin name="GlobeTrotter" version="9.9.9"><version>9.9.9</version><file_name>globetrotter.9.9.9.zip</file_name></pyqgis_plugin></plugins>'
p.updates._fetcher = F(); p.updates._done()
items = bar.items(); print("notice shown:", len(items), [(i.title(), i.text()) for i in items])
# same version -> no notice
bar.clearWidgets()
class G:
    def contentAsString(s): return F().contentAsString().replace("9.9.9", p.updates.installed)
p.updates._fetcher = G(); p.updates._done(); print("notice when up to date:", len(bar.items()))
p.action.setChecked(True); print("dock opens:", p.dock is not None)
p.unload(); print("toolbar removed after unload:", win.findChild(QToolBar, "HiveToolbar") is None or not win.findChild(QToolBar, "HiveToolbar").actions())
app.exitQgis()
