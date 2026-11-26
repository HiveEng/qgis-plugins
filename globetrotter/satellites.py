"""Satellite fact sheets plus live orbit numbers.

Static facts (launch, operator, purpose, sensors) are curated here and checked against the operators'
own pages. Live orbit figures (altitude, speed, period, inclination) are computed from CelesTrak's current
orbital elements, so they reflect where the satellite is flying today.
"""
import math
import re
import time

CELESTRAK = "https://celestrak.org/NORAD/elements/gp.php?{q}&FORMAT=json"
MU = 398600.4418        # km^3/s^2, Earth's gravitational parameter
R_EARTH = 6378.137      # km, equatorial radius (altitudes are quoted this way by operators)

S2_MSI = ["MSI – MultiSpectral Instrument: 13 bands, visible to shortwave infrared, 10 m / 20 m / 60 m pixels"]
S1_SAR = ["C-SAR – C-band synthetic aperture radar (5.405 GHz). Sees through cloud, day and night. "
          "Interferometric Wide mode: 250 km swath, about 5 m × 20 m pixels"]
RCM_SAR = ["SAR-RCM – C-band synthetic aperture radar (5.405 GHz), modes from 1 m × 3 m to 100 m",
           "AIS ship-tracking receiver"]

SATELLITES = {
    "sentinel-2a": dict(name="Sentinel-2A", norad=40697, operator="ESA for the EU Copernicus programme",
                        launched="2015-06-23", status="Operating (extended mission since 2025)",
                        purpose="Land monitoring: vegetation, crops, land cover, water bodies, coasts, disasters.",
                        sensors=S2_MSI, swath_km=290, nominal_alt_km=786, revisit="5 days with its twin"),
    "sentinel-2b": dict(name="Sentinel-2B", norad=42063, operator="ESA for the EU Copernicus programme",
                        launched="2017-03-07", status="Operating",
                        purpose="Land monitoring: vegetation, crops, land cover, water bodies, coasts, disasters.",
                        sensors=S2_MSI, swath_km=290, nominal_alt_km=786, revisit="5 days with its twin"),
    "sentinel-2c": dict(name="Sentinel-2C", norad=60989, operator="ESA for the EU Copernicus programme",
                        launched="2024-09-05", status="Operating (replaced Sentinel-2A in 2025)",
                        purpose="Land monitoring: vegetation, crops, land cover, water bodies, coasts, disasters.",
                        sensors=S2_MSI, swath_km=290, nominal_alt_km=786, revisit="5 days with its twin"),
    "sentinel-1a": dict(name="Sentinel-1A", norad=39634, operator="ESA for the EU Copernicus programme",
                        launched="2014-04-03", status="Operating",
                        purpose="All-weather radar: ground movement (InSAR), floods, sea ice, oil spills, soil moisture.",
                        sensors=S1_SAR, swath_km=250, nominal_alt_km=693, revisit="12 days per satellite"),
    "sentinel-1b": dict(name="Sentinel-1B", norad=None, operator="ESA for the EU Copernicus programme",
                        launched="2016-04-25", status="Failed December 2021; archive 2016–2021 still available",
                        purpose="All-weather radar: ground movement (InSAR), floods, sea ice, oil spills, soil moisture.",
                        sensors=S1_SAR, swath_km=250, nominal_alt_km=693, revisit="12 days per satellite"),
    "sentinel-1c": dict(name="Sentinel-1C", norad=62261, operator="ESA for the EU Copernicus programme",
                        launched="2024-12-05", status="Operating",
                        purpose="All-weather radar: ground movement (InSAR), floods, sea ice, oil spills, soil moisture.",
                        sensors=S1_SAR, swath_km=250, nominal_alt_km=693, revisit="12 days per satellite"),
    "sentinel-1d": dict(name="Sentinel-1D", norad=66315, operator="ESA for the EU Copernicus programme",
                        launched="2025-11-04", status="Operating; flies 180° apart from Sentinel-1C",
                        purpose="All-weather radar: ground movement (InSAR), floods, sea ice, oil spills, soil moisture.",
                        sensors=S1_SAR, swath_km=250, nominal_alt_km=693, revisit="12 days per satellite"),
    "landsat-9": dict(name="Landsat 9", norad=49260, operator="NASA (built/launched) and USGS (operates)",
                      launched="2021-09-27", status="Operating",
                      purpose="Long-term land record since 1972: land use, water, forestry, agriculture, urban growth.",
                      sensors=["OLI-2 – Operational Land Imager 2: 9 bands, 30 m (15 m panchromatic)",
                               "TIRS-2 – Thermal Infrared Sensor 2: 2 bands, 100 m"],
                      swath_km=185, nominal_alt_km=705, revisit="16 days (8 days with Landsat 8)"),
    "landsat-8": dict(name="Landsat 8", norad=39084, operator="NASA (built/launched) and USGS (operates)",
                      launched="2013-02-11", status="Operating",
                      purpose="Long-term land record since 1972: land use, water, forestry, agriculture, urban growth.",
                      sensors=["OLI – Operational Land Imager: 9 bands, 30 m (15 m panchromatic)",
                               "TIRS – Thermal Infrared Sensor: 2 bands, 100 m"],
                      swath_km=185, nominal_alt_km=705, revisit="16 days (8 days with Landsat 9)"),
    "landsat-7": dict(name="Landsat 7", norad=25682, operator="NASA and USGS",
                      launched="1999-04-15", status="Decommissioned 2025-06-04 (science data until 2024-01-19)",
                      purpose="Global land archive. Images after May 2003 have striped gaps (scan-line corrector failure).",
                      sensors=["ETM+ – Enhanced Thematic Mapper Plus: 30 m, 60 m thermal, 15 m panchromatic"],
                      swath_km=185, nominal_alt_km=705, revisit="16 days"),
    "landsat-5": dict(name="Landsat 5", norad=None, operator="NASA and USGS (NOAA early on)",
                      launched="1984-03-01", status="Retired 2013",
                      purpose="Longest-operating Earth imaging satellite; key 1984–2011 land archive.",
                      sensors=["TM – Thematic Mapper: 30 m, 120 m thermal", "MSS – Multispectral Scanner: ~80 m"],
                      swath_km=185, nominal_alt_km=705, revisit="16 days"),
    "rcm": dict(name="RADARSAT Constellation Mission (RCM-1, -2, -3)", norad=None, celestrak_name="RCM-",
                operator="Canadian Space Agency (built by MDA)", launched="2019-06-12",
                status="Operating; 7-year design life per satellite",
                purpose="Canada-wide radar: sea ice, ships, oil spills, floods, crops, forests, ground movement, disasters.",
                sensors=RCM_SAR, swath_km=350, nominal_alt_km=600,
                revisit="12 days per satellite; 4 days for the constellation"),
    "radarsat-2": dict(name="RADARSAT-2", norad=32382, operator="MDA (Canadian Space Agency helped fund it)",
                       launched="2007-12-14", status="Operating",
                       purpose="Commercial and government radar imaging, from 1 m to 100 m.",
                       sensors=["C-band SAR, fully polarimetric"], nominal_alt_km=798, revisit="24 days"),
    "radarsat-1": dict(name="RADARSAT-1", norad=None, operator="Canadian Space Agency",
                       launched="1995-11-04", status="Ended 2013; whole archive is open data",
                       purpose="Canada's first Earth observation satellite: ice, ocean, land radar imaging.",
                       sensors=["C-band SAR, HH polarisation, 8 m to 100 m"], nominal_alt_km=798, revisit="24 days"),
    "terra": dict(name="Terra (EOS AM-1)", norad=25994, operator="NASA, with Japan and Canada",
                  launched="1999-12-18", status="Operating (drifting, end of mission approaching)",
                  purpose="Climate and land science; ASTER gives a free global 30 m elevation model.",
                  sensors=["MODIS – 36 bands, 250 m–1 km", "ASTER – 15–90 m imaging and stereo elevation",
                           "MISR", "CERES", "MOPITT – Canadian-built air-pollution sensor"], nominal_alt_km=705),
    "aqua": dict(name="Aqua (EOS PM-1)", norad=27424, operator="NASA", launched="2002-05-04",
                 status="Operating (drifting, end of mission approaching)",
                 purpose="Water cycle science: clouds, rain, snow, sea ice, soil moisture.",
                 sensors=["MODIS – 36 bands, 250 m–1 km", "AIRS", "AMSR-E (ended)", "CERES"], nominal_alt_km=705),
    "tandem-x": dict(name="TanDEM-X / TerraSAR-X", norad=36605, operator="DLR (German Aerospace Center) with Airbus",
                     launched="2010-06-21 (TerraSAR-X: 2007-06-15)", status="Operating",
                     purpose="Twin X-band radars flying in formation; source of the global Copernicus DEM (30 m / 90 m).",
                     sensors=["X-band SAR (9.65 GHz), up to about 1 m"], nominal_alt_km=514),
    "nisar": dict(name="NISAR", norad=65053, operator="NASA and ISRO (India)", launched="2025-07-30",
                  status="Operating",
                  purpose="L- and S-band radar mapping of ground movement, ice, forests and wetlands every 12 days.",
                  sensors=["L-band SAR (NASA)", "S-band SAR (ISRO)"], swath_km=242, nominal_alt_km=747,
                  revisit="12 days"),
    # Not satellites, but they show up in the same results.
    "naip": dict(name="NAIP aerial photography", norad=None, operator="USDA Farm Service Agency (USA)",
                 launched="Program since 2003", status="Flown each state every 2–3 years",
                 purpose="Leaf-on aerial photos of the continental US, 4 bands (red, green, blue, near-infrared).",
                 sensors=["Aircraft-mounted digital cameras, 0.3–1 m pixels"], aerial=True),
    "aerial-lidar": dict(name="Airborne lidar survey", norad=None, operator="Province / NRCan / municipality partners",
                         launched="Varies by project", status="Project-based",
                         purpose="Bare-earth (DTM) and surface (DSM) elevation, typically 1 m or 2 m grids.",
                         sensors=["Aircraft lidar scanner (typically 2–20+ points per m²)"], aerial=True),
    "hls": dict(name="HLS – Harmonized Landsat Sentinel-2", norad=None, operator="NASA",
                launched="Product, not a satellite", status="Ongoing",
                purpose="Landsat 8/9 and Sentinel-2 images put on one 30 m grid so they can be used together, "
                        "giving a clear view every 2–3 days.",
                sensors=["Inputs: OLI / OLI-2 and MSI"], aerial=True, members=["landsat-8", "landsat-9",
                                                                              "sentinel-2a", "sentinel-2b",
                                                                              "sentinel-2c"]),
}

_ALIASES = {
    "lc08": "landsat-8", "lc09": "landsat-9", "le07": "landsat-7", "lt05": "landsat-5",
    "s2a": "sentinel-2a", "s2b": "sentinel-2b", "s2c": "sentinel-2c",
    "s1a": "sentinel-1a", "s1b": "sentinel-1b", "s1c": "sentinel-1c", "s1d": "sentinel-1d",
    "rcm1": "rcm", "rcm2": "rcm", "rcm3": "rcm", "rcm": "rcm", "radarsatconstellation": "rcm",
    "radarsat2": "radarsat-2", "radarsat1": "radarsat-1", "tandemx": "tandem-x", "terrasarx": "tandem-x",
}
_COLLECTION_HINTS = [
    (r"naip", "naip"), (r"hrdem|lidar|cdsm", "aerial-lidar"), (r"^hls", "hls"),
    (r"cop-dem", "tandem-x"), (r"rcm", "rcm"), (r"radarsat-?1", "radarsat-1"),
    (r"aster", "terra"), (r"modis", "terra"),
]


def _key(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def lookup(platform=None, collection=None, item_id=None):
    """Find the fact sheet for a STAC item's platform (or guess from its collection / id)."""
    k = _key(platform)
    for sid in SATELLITES:
        if _key(sid) == k:
            return sid
    if k in _ALIASES:
        return _ALIASES[k]
    for prefix, sid in _ALIASES.items():
        if item_id and _key(item_id).startswith(prefix) and len(prefix) >= 3:
            return sid
    for pat, sid in _COLLECTION_HINTS:
        if collection and re.search(pat, collection.lower()):
            return sid
    return None


# ----------------------------------------------------------------------------- live orbit

def orbit_from_gp(gp):
    """Altitude, speed, period from a CelesTrak GP (OMM JSON) record."""
    n = float(gp["MEAN_MOTION"])                  # revolutions per day
    n_rad = n * 2 * math.pi / 86400.0
    a = (MU / n_rad ** 2) ** (1 / 3)              # semi-major axis, km
    e = float(gp.get("ECCENTRICITY", 0))
    return {
        "object": gp.get("OBJECT_NAME"),
        "norad": gp.get("NORAD_CAT_ID"),
        "alt_km": a - R_EARTH,
        "perigee_km": a * (1 - e) - R_EARTH,
        "apogee_km": a * (1 + e) - R_EARTH,
        "speed_kmh": math.sqrt(MU / a) * 3600,
        "period_min": 1440.0 / n,
        "inclination": float(gp.get("INCLINATION", 0)),
        "epoch": (gp.get("EPOCH") or "")[:16].replace("T", " "),
    }


def fetch_orbits(http, sat_id):
    s = SATELLITES[sat_id]
    if s.get("norad"):
        rows = http.get_json(CELESTRAK.format(q=f"CATNR={s['norad']}"))
    elif s.get("celestrak_name"):
        rows = http.get_json(CELESTRAK.format(q=f"NAME={s['celestrak_name']}"))
    else:
        return []
    if isinstance(rows, dict):  # CelesTrak returns a message object when nothing matches
        return []
    return [orbit_from_gp(r) for r in rows]


class OrbitCache:
    """Live orbit figures, refreshed at most once a day per satellite (CelesTrak asks for restraint)."""

    def __init__(self, store_data):
        self.data = store_data.setdefault("orbits", {})

    def get(self, sat_id):
        rec = self.data.get(sat_id)
        return rec["orbits"] if rec else None

    def needs(self, sat_id, now=None):
        rec = self.data.get(sat_id)
        return not rec or (now or time.time()) - rec["at"] > 86400

    def update(self, http, sat_ids):
        errors = {}
        for sid in sat_ids:
            if not self.needs(sid):
                continue
            try:
                self.data[sid] = {"at": time.time(), "orbits": fetch_orbits(http, sid)}
            except Exception as e:
                errors[sid] = str(e)
        return errors


# ----------------------------------------------------------------------------- presentation

def html_card(sat_id, orbits=None):
    s = SATELLITES[sat_id]
    rows = [("Operator", s["operator"]), ("Launched", s["launched"]), ("Status", s["status"]),
            ("Purpose", s["purpose"])]
    if s.get("swath_km"):
        rows.append(("Swath", f"{s['swath_km']} km wide"))
    if s.get("revisit"):
        rows.append(("Revisit", s["revisit"]))
    if orbits:
        for o in orbits:
            label = "Orbit now" if len(orbits) == 1 else f"Orbit now – {o['object']}"
            rows.append((label, f"{o['alt_km']:,.0f} km up · {o['speed_kmh']:,.0f} km/h · "
                                f"one lap every {o['period_min']:.1f} min · inclination {o['inclination']:.2f}° "
                                f"<span style='color:gray'>(elements dated {o['epoch']} UTC, NORAD {o['norad']})</span>"))
    elif s.get("nominal_alt_km"):
        v = math.sqrt(MU / (R_EARTH + s["nominal_alt_km"])) * 3600
        rows.append(("Orbit", f"about {s['nominal_alt_km']} km up · about {v:,.0f} km/h "
                              "<span style='color:gray'>(nominal; live figures load when online)</span>"))
    sensors = "".join(f"<li>{x}</li>" for x in s.get("sensors", []))
    body = "".join(f"<tr><td style='padding:2px 10px 2px 0;color:#666;vertical-align:top'><b>{k}</b></td>"
                   f"<td style='padding:2px 0'>{v}</td></tr>" for k, v in rows)
    return (f"<h3 style='margin:4px 0'>{s['name']}</h3><table>{body}</table>"
            f"<p style='margin:6px 0 2px'><b>Sensors</b></p><ul style='margin-top:0'>{sensors}</ul>")
