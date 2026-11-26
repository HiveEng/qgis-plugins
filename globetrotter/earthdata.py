"""NASA Earthdata Login.

The username and password are kept only in QGIS's encrypted authentication database (protected by the
QGIS master password). The plugin trades them for a short-lived Earthdata bearer token, and gives that
token to GDAL only for NASA data hosts, so it is never sent to Planetary Computer, AWS or anyone else.
"""
import datetime
import json
import os
import tempfile
import threading

from osgeo import gdal
from qgis.core import QgsApplication, QgsAuthMethodConfig, QgsBlockingNetworkRequest, QgsSettings
from qgis.PyQt.QtCore import QByteArray, QUrl
from qgis.PyQt.QtNetwork import QNetworkRequest

REGISTER_URL = "https://urs.earthdata.nasa.gov/users/new"
PROFILE_URL = "https://urs.earthdata.nasa.gov/profile"
TOKEN_URL = "https://urs.earthdata.nasa.gov/api/users/find_or_create_token"
SETTING = "globetrotter/earthdata_authcfg"
SETTING_USER = "globetrotter/earthdata_user"

# Hosts that serve NASA Earthdata files. The token is attached only to these.
NASA_HOSTS = [
    "https://data.lpdaac.earthdatacloud.nasa.gov/",
    "https://data.asf.alaska.edu/",
    "https://datapool.asf.alaska.edu/",
    "https://cumulus.asf.alaska.edu/",
    "https://cumulus.asf.earthdatacloud.nasa.gov/",
    "https://data.ornldaac.earthdata.nasa.gov/",
    "https://data.nsidc.earthdatacloud.nasa.gov/",
    "https://archive.podaac.earthdata.nasa.gov/",
    "https://data.gesdisc.earthdata.nasa.gov/",
    "https://e4ftl01.cr.usgs.gov/",
]

_lock = threading.Lock()
_token = {"value": None, "expires": None}


def _first(result):
    """PyQGIS returns either a bool or (bool, obj) depending on version."""
    return result[0] if isinstance(result, tuple) else result


def authcfg():
    return QgsSettings().value(SETTING, "") or ""


def username():
    return QgsSettings().value(SETTING_USER, "") or ""


def has_login():
    cid = authcfg()
    return bool(cid) and cid in QgsApplication.authManager().configIds()


def is_nasa(href):
    return any(href.startswith(h) or href.startswith("/vsicurl/" + h) for h in NASA_HOSTS)


def save_login(user, password):
    """Store (or replace) the Earthdata login in the QGIS auth database. QGIS asks for the master
    password the first time. Returns True on success."""
    am = QgsApplication.authManager()
    cfg = QgsAuthMethodConfig("Basic")
    cfg.setName("GlobeTrotter – NASA Earthdata")
    cfg.setUri("https://urs.earthdata.nasa.gov")
    cfg.setConfig("username", user)
    cfg.setConfig("password", password)
    old = authcfg()
    if old and old in am.configIds():
        cfg.setId(old)
        ok = _first(am.updateAuthenticationConfig(cfg))
    else:
        ok = _first(am.storeAuthenticationConfig(cfg))
    if ok:
        QgsSettings().setValue(SETTING, cfg.id())
        QgsSettings().setValue(SETTING_USER, user)
        forget_token()
    return bool(ok)


def remove_login():
    cid = authcfg()
    if cid and cid in QgsApplication.authManager().configIds():
        QgsApplication.authManager().removeAuthenticationConfig(cid)
    QgsSettings().remove(SETTING)
    QgsSettings().remove(SETTING_USER)
    forget_token()


def forget_token():
    with _lock:
        _token.update(value=None, expires=None)
    _apply_gdal(None)


def fetch_token():
    """Ask Earthdata Login for a bearer token, authenticating with the stored login (QGIS adds the
    Basic header itself from the auth database, so the password never passes through this code)."""
    if not has_login():
        raise RuntimeError("No NASA Earthdata login saved. Use Sources → NASA Earthdata login…")
    req = QNetworkRequest(QUrl(TOKEN_URL))
    req.setRawHeader(b"Accept", b"application/json")
    b = QgsBlockingNetworkRequest()
    b.setAuthCfg(authcfg())
    err = b.post(req, QByteArray(), True)
    if getattr(err, "value", err) != 0:
        raise RuntimeError("Earthdata login failed: " + (b.errorMessage() or "check username and password"))
    doc = json.loads(bytes(b.reply().content()).decode("utf-8"))
    tok = doc.get("access_token")
    if not tok:
        raise RuntimeError("Earthdata login did not return a token: " + json.dumps(doc)[:200])
    exp = None
    try:
        exp = datetime.datetime.strptime(doc.get("expiration_date", ""), "%m/%d/%Y")
    except ValueError:
        pass
    return tok, exp


def ensure_token():
    """Token for NASA hosts, fetched once and reused until a day before it expires."""
    with _lock:
        now = datetime.datetime.utcnow()
        if _token["value"] and (not _token["expires"] or _token["expires"] - now > datetime.timedelta(days=1)):
            return _token["value"]
    tok, exp = fetch_token()
    with _lock:
        _token.update(value=tok, expires=exp)
    _apply_gdal(tok)
    return tok


def _apply_gdal(token):
    """Attach the token (and a cookie jar for Earthdata's redirects) to NASA hosts only."""
    if not hasattr(gdal, "SetPathSpecificOption"):  # GDAL < 3.6: refuse rather than leak it globally
        if token:
            raise RuntimeError("This QGIS uses GDAL older than 3.6, which can't limit the NASA token to "
                               "NASA servers. Update QGIS to use NASA downloads.")
        return
    jar = os.path.join(tempfile.gettempdir(), "globetrotter_earthdata_cookies.txt")
    for h in NASA_HOSTS:
        prefix = "/vsicurl/" + h
        gdal.SetPathSpecificOption(prefix, "GDAL_HTTP_HEADERS", f"Authorization: Bearer {token}" if token else None)
        gdal.SetPathSpecificOption(prefix, "GDAL_HTTP_COOKIEFILE", jar if token else None)
        gdal.SetPathSpecificOption(prefix, "GDAL_HTTP_COOKIEJAR", jar if token else None)
