"""Small shared pieces: Qt5/Qt6-safe enums, field helpers, the progress button, layer saving and shading."""
from qgis.core import (
    Qgis, QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsField, QgsProject, QgsVectorFileWriter,
    QgsWkbTypes,
)
from qgis.gui import QgsFileWidget
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QColor, QPainter
from qgis.PyQt.QtWidgets import QAbstractItemView, QHeaderView, QPushButton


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
PARTIAL = _e(Qt, "PartiallyChecked", "CheckState.PartiallyChecked")
CHECKABLE = _e(Qt, "ItemIsUserCheckable", "ItemFlag.ItemIsUserCheckable")
VERTICAL = _e(Qt, "Vertical", "Orientation.Vertical")
SELECT_ROWS = _e(QAbstractItemView, "SelectRows", "SelectionBehavior.SelectRows")
EXTENDED = _e(QAbstractItemView, "ExtendedSelection", "SelectionMode.ExtendedSelection")
STRETCH = _e(QHeaderView, "Stretch", "ResizeMode.Stretch")
TO_CONTENTS = _e(QHeaderView, "ResizeToContents", "ResizeMode.ResizeToContents")
INTERACTIVE = _e(QHeaderView, "Interactive", "ResizeMode.Interactive")
CUSTOM_MENU = _e(Qt, "CustomContextMenu", "ContextMenuPolicy.CustomContextMenu")
ALIGN_CENTER = _e(Qt, "AlignCenter", "AlignmentFlag.AlignCenter")
POLYGON = Qgis.GeometryType.Polygon if hasattr(Qgis, "GeometryType") else QgsWkbTypes.PolygonGeometry
POINT_GEOM = Qgis.GeometryType.Point if hasattr(Qgis, "GeometryType") else QgsWkbTypes.PointGeometry
WKT_GDAL = (Qgis.CrsWktVariant.PreferredGdal if hasattr(Qgis, "CrsWktVariant")
            else QgsCoordinateReferenceSystem.WKT_PREFERRED_GDAL)
DIR_MODE = _e(QgsFileWidget, "GetDirectory", "StorageMode.GetDirectory")
WGS84 = QgsCoordinateReferenceSystem("EPSG:4326")
SETTINGS = "globetrotter/"


def field(name, kind):
    """QgsField that works on QGIS 3.22+ (QVariant types) and QGIS 3.38+/4.x (QMetaType types)."""
    if Qgis.QGIS_VERSION_INT >= 33800:
        from qgis.PyQt.QtCore import QMetaType
        t = QMetaType.Type
        return QgsField(name, t.QString if kind is str else t.Double)
    from qgis.PyQt.QtCore import QVariant
    return QgsField(name, QVariant.String if kind is str else QVariant.Double)


class ProgressButton(QPushButton):
    """A button that fills from left to right while its job runs, showing the percentage."""

    def __init__(self, idle_text):
        super().__init__(idle_text)
        self.idle_text = idle_text
        self._pct = None
        self.setMinimumHeight(26)

    def set_idle_text(self, text):
        self.idle_text = text
        if self._pct is None:
            self.setText(text)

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


def write_vector(lyr, path, driver, out_crs=None):
    """Write a vector layer. Returns (ok, message). DXF keeps geometry only; CSV keeps point X/Y."""
    opts = QgsVectorFileWriter.SaveVectorOptions()
    opts.driverName = driver
    opts.fileEncoding = "UTF-8"
    if driver == "DXF":
        opts.skipAttributeCreation = True
    if driver == "CSV" and lyr.geometryType() == POINT_GEOM:
        from qgis.core import QgsWkbTypes
        # Single points as X/Y columns; multi-points (e.g. flood events at several places) as WKT text.
        opts.layerOptions = ["GEOMETRY=AS_WKT" if QgsWkbTypes.isMultiType(lyr.wkbType()) else "GEOMETRY=AS_XY"]
    if driver != "CSV" and out_crs is not None and out_crs.isValid():
        opts.ct = QgsCoordinateTransform(lyr.crs(), out_crs, QgsProject.instance())
    res = QgsVectorFileWriter.writeAsVectorFormatV3(lyr, path, QgsProject.instance().transformContext(), opts)
    err = res[0] if isinstance(res, tuple) else res
    ok = getattr(err, "value", err) == 0
    return ok, ("" if ok else str(res[1] if isinstance(res, tuple) else err))


def shade(lyr, fld, ramp_name="Blues", classes=6):
    """Graduated (Jenks) style on a numeric field; leaves the plain style if anything is missing."""
    try:
        from qgis.core import QgsClassificationJenks, QgsGraduatedSymbolRenderer, QgsStyle
        r = QgsGraduatedSymbolRenderer(fld)
        r.setClassificationMethod(QgsClassificationJenks())
        r.updateClasses(lyr, classes)
        ramp = QgsStyle.defaultStyle().colorRamp(ramp_name)
        if ramp:
            r.updateColorRamp(ramp)
        lyr.setRenderer(r)
        lyr.setOpacity(0.8)
    except Exception:
        pass
