"""Shared helpers for every Hive Engineering QGIS plugin.

CANONICAL COPY: shared/hive_common.py. Each plugin ships an identical copy (scripts/sync_shared.py
writes them; scripts/build.py refuses to build if one has drifted). Don't edit the copies.

- Plugins → Hive submenu and a shared "Hive" toolbar, so all Hive plugins sit together.
- Update check: on start-up, reads the Hive plugin list and shows a message bar notice when a newer
  version of this plugin has been published, with a button that opens the Plugin Manager.
"""
import re
import xml.etree.ElementTree as ET

HIVE_MENU = "&Hive"
HIVE_TOOLBAR = "HiveToolbar"
HIVE_REPO_XML = "https://hiveeng.github.io/qgis-plugins/plugins.xml"


# ----------------------------------------------------------------------------- menu & toolbar

def hive_toolbar(iface):
    from qgis.PyQt.QtWidgets import QToolBar
    tb = iface.mainWindow().findChild(QToolBar, HIVE_TOOLBAR)
    if tb is None:
        tb = iface.addToolBar("Hive")
        tb.setObjectName(HIVE_TOOLBAR)
    return tb


def add_to_hive(iface, action):
    """Put a plugin's action under Plugins → Hive and on the Hive toolbar."""
    iface.addPluginToMenu(HIVE_MENU, action)
    hive_toolbar(iface).addAction(action)


def remove_from_hive(iface, action):
    iface.removePluginMenu(HIVE_MENU, action)
    tb = hive_toolbar(iface)
    tb.removeAction(action)
    if not tb.actions():  # last Hive plugin unloaded
        iface.mainWindow().removeToolBar(tb)
        tb.deleteLater()


# ----------------------------------------------------------------------------- update check (pure parts)

def parse_version(v):
    """'1.10.2' -> (1, 10, 2); non-numeric parts are ignored so '1.4.0-beta' -> (1, 4, 0)."""
    return tuple(int(x) for x in re.findall(r"\d+", v or "")[:4])


def latest_from_xml(xml_text, folder):
    """Version and name published for a plugin folder (zip named '<folder>.<version>.zip')."""
    root = ET.fromstring(xml_text)
    best = None
    for p in root.iter("pyqgis_plugin"):
        fname = (p.findtext("file_name") or "").strip()
        if not fname.startswith(folder + "."):
            continue
        ver = (p.findtext("version") or p.get("version") or "").strip()
        if best is None or parse_version(ver) > parse_version(best[0]):
            best = (ver, p.get("name") or folder)
    return best


def is_newer(published, installed):
    return parse_version(published) > parse_version(installed)


# ----------------------------------------------------------------------------- update check (QGIS)

class UpdateChecker:
    """Non-blocking check, run once per QGIS session per plugin."""

    def __init__(self, iface, folder, installed_version):
        self.iface, self.folder, self.installed = iface, folder, installed_version
        self._fetcher = None
        self._notified = False

    def start(self):
        from qgis.core import QgsNetworkContentFetcher
        from qgis.PyQt.QtCore import QUrl
        self._fetcher = QgsNetworkContentFetcher()
        self._fetcher.finished.connect(self._done)
        self._fetcher.fetchContent(QUrl(HIVE_REPO_XML))

    def _done(self):
        try:
            text = self._fetcher.contentAsString()
            found = latest_from_xml(text, self.folder) if text else None
        except Exception:
            found = None  # offline or unreadable: stay quiet
        if found and is_newer(found[0], self.installed) and not self._notified:
            self._notified = True  # one notice per session
            self.notify(found[1], found[0])

    def notify(self, name, version):
        from qgis.core import Qgis
        from qgis.PyQt.QtWidgets import QPushButton
        bar = self.iface.messageBar()
        msg = bar.createMessage("Hive plugins", f"{name} {version} is available (you have {self.installed}).")
        btn = QPushButton("Update…")
        btn.clicked.connect(self._open_manager)
        msg.layout().addWidget(btn)
        level = getattr(Qgis, "Info", None)
        if level is None:
            level = Qgis.MessageLevel.Info
        bar.pushWidget(msg, level, 0)  # 0 = stays until dismissed

    def _open_manager(self):
        try:
            import pyplugin_installer
            pyplugin_installer.instance().fetchAvailablePlugins(True)  # refresh so the upgrade shows
        except Exception:
            pass
        try:
            self.iface.pluginManagerInterface().showPluginManager(3)  # 3 = "Upgradeable" tab
        except Exception:
            self.iface.actionManagePlugins().trigger()
