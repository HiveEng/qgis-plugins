import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
import importlib.util
spec = importlib.util.spec_from_file_location("hive_common", ROOT + "/shared/hive_common.py")
hc = importlib.util.module_from_spec(spec); spec.loader.exec_module(hc)
XML = """<?xml version="1.0"?><plugins>
<pyqgis_plugin name="GlobeTrotter" version="1.10.0"><version>1.10.0</version><file_name>globetrotter.1.10.0.zip</file_name></pyqgis_plugin>
<pyqgis_plugin name="Other" version="9.0"><version>9.0</version><file_name>other.9.0.zip</file_name></pyqgis_plugin>
<pyqgis_plugin name="Globe Builder" version="99"><version>99</version><file_name>globetrotterx.99.zip</file_name></pyqgis_plugin>
</plugins>"""
assert hc.latest_from_xml(XML, "globetrotter") == ("1.10.0", "GlobeTrotter")
assert hc.latest_from_xml(XML, "missing") is None
assert hc.is_newer("1.10.0", "1.9.3") and not hc.is_newer("1.4.0", "1.4.0") and not hc.is_newer("1.3.9", "1.4.0")
assert hc.parse_version("1.4.0-beta") == (1, 4, 0)
print("hive_common OK")
