"""Median assessed value of residential properties by municipality (census subdivision), from Statistics
Canada's Canadian Housing Statistics Program table 46-10-0089-01 (Rural Canada Housing Profiles,
residential property characteristics; archived, reference years 2019–2022).

The whole table comes from StatCan's Web Data Service as a zipped CSV, cached for 30 days, and is joined
to 2021 census subdivision boundaries by the 7-digit CSD code. Dimension columns are found by their
contents, so small layout differences in the CSV don't break the join.

No QGIS imports: `http` needs get_json(url) and get_bytes(url).
"""
import csv
import io
import os
import re
import time
import zipfile

TABLE = "46100089"
WDS = f"https://www150.statcan.gc.ca/t1/wds/rest/getFullTableDownloadCSV/{TABLE}/en"
ATTRIBUTION = ("Statistics Canada, Canadian Housing Statistics Program, table 46-10-0089-01 "
               "(Open Government Licence – Canada)")
STANDARD = {"REF_DATE", "GEO", "DGUID", "UOM", "UOM_ID", "SCALAR_FACTOR", "SCALAR_ID", "VECTOR",
            "COORDINATE", "VALUE", "STATUS", "SYMBOL", "TERMINATED", "DECIMALS"}


def table_csv(http, cache_dir, max_age=30 * 86400):
    """The table's CSV text, from the cache when fresh."""
    os.makedirs(cache_dir, exist_ok=True)
    path = os.path.join(cache_dir, f"{TABLE}.csv")
    if os.path.exists(path) and time.time() - os.path.getmtime(path) < max_age:
        with open(path, encoding="utf-8-sig") as f:
            return f.read()
    doc = http.get_json(WDS)
    url = doc.get("object") if isinstance(doc, dict) else None
    if not url:
        raise RuntimeError("StatCan didn't return a download link for table 46-10-0089-01")
    data = http.get_bytes(url)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        name = next(n for n in z.namelist() if n.lower().endswith(".csv") and "metadata" not in n.lower())
        text = z.read(name).decode("utf-8-sig")
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return text


def _total_like(v):
    v = (v or "").lower()
    return v.startswith("total") or v.startswith("all ") or v == "all"


def parse(text):
    """{csduid (7 digits): {year: median assessed value}} for all residential property types combined."""
    rows = list(csv.DictReader(io.StringIO(text)))
    if not rows:
        return {}
    dims = [c for c in rows[0] if c and c.strip().upper() not in STANDARD]
    # The estimate column is the one with a 'median … assessment' member.
    est = next((c for c in dims if any(re.search(r"median.*assess", (r.get(c) or "").lower()) for r in rows[:5000])),
               None)
    if not est:
        raise RuntimeError("No median assessment value in table 46-10-0089-01")
    others = [c for c in dims if c != est]
    # For every other dimension keep its 'Total…' member when it has one.
    keep = {}
    for c in others:
        vals = {r.get(c) for r in rows[:20000]}
        tot = sorted(v for v in vals if _total_like(v))
        if tot:
            keep[c] = tot[0]
    out = {}
    for r in rows:
        if not re.search(r"median.*assess", (r.get(est) or "").lower()):
            continue
        if any(r.get(c) != v for c, v in keep.items()):
            continue
        m = re.search(r"A0005(\d{7})$", r.get("DGUID") or "")
        if not m:
            continue
        try:
            val = float(r.get("VALUE") or "")
        except ValueError:
            continue
        out.setdefault(m.group(1), {})[str(r.get("REF_DATE") or "")[:4]] = val
    return out


def summarise(years):
    ys = sorted(years)
    if not ys:
        return {"median_latest": None, "latest_year": "", "change_pct": None}
    first, last = ys[0], ys[-1]
    a, b = years[first], years[last]
    return {"median_latest": b, "latest_year": last,
            "change_pct": round((b - a) / a * 100, 1) if a and last != first else None}
