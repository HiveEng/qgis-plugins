#!/usr/bin/env python3
"""Build every plugin in this repo into dist/: one zip per plugin plus plugins.xml.

plugins.xml makes the published dist/ folder a QGIS plugin repository: add its URL in
QGIS → Plugins → Manage and Install Plugins → Settings → Add, and QGIS offers updates automatically.

Usage: python scripts/build.py [--base-url URL]
"""
import argparse
import configparser
import datetime
import html
import os
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, "dist")
SKIP = {"__pycache__", ".pytest_cache"}


def plugins():
    for name in sorted(os.listdir(ROOT)):
        meta = os.path.join(ROOT, name, "metadata.txt")
        if os.path.isfile(meta):
            cp = configparser.ConfigParser(interpolation=None)
            cp.read(meta, encoding="utf-8")
            yield name, dict(cp["general"])


def build_zip(folder, version):
    out = os.path.join(DIST, f"{folder}.{version}.zip")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for dirpath, dirnames, files in os.walk(os.path.join(ROOT, folder)):
            dirnames[:] = [d for d in dirnames if d not in SKIP]
            for f in files:
                if f.endswith((".pyc", ".pyo")):
                    continue
                full = os.path.join(dirpath, f)
                z.write(full, os.path.relpath(full, ROOT))
    return os.path.basename(out)


def main():
    ap = argparse.ArgumentParser()
    repo = os.environ.get("GITHUB_REPOSITORY", "HiveEng/qgis-plugins")
    owner, name = repo.split("/")
    ap.add_argument("--base-url", default=f"https://{owner.lower()}.github.io/{name}")
    args = ap.parse_args()
    import sync_shared
    bad = sync_shared.drift()
    if bad:
        raise SystemExit("Shared files out of date in: " + ", ".join(f"{d}/{f}" for d, f in bad)
                         + ". Run: python scripts/sync_shared.py")
    os.makedirs(DIST, exist_ok=True)
    today = datetime.date.today().isoformat()
    entries = []
    for folder, m in plugins():
        zname = build_zip(folder, m["version"])
        e = lambda k, d="": html.escape(m.get(k, d))
        entries.append(f"""  <pyqgis_plugin name="{e('name')}" version="{e('version')}">
    <description>{e('description')}</description>
    <about>{e('about')}</about>
    <version>{e('version')}</version>
    <qgis_minimum_version>{e('qgisminimumversion', '3.22')}</qgis_minimum_version>
    <qgis_maximum_version>{e('qgismaximumversion', m.get('qgisminimumversion', '3.22')[0] + '.99')}</qgis_maximum_version>
    <homepage>{e('homepage')}</homepage>
    <file_name>{zname}</file_name>
    <author_name>{e('author')}</author_name>
    <download_url>{args.base_url}/{zname}</download_url>
    <uploaded_by>{owner}</uploaded_by>
    <create_date>{today}</create_date>
    <update_date>{today}</update_date>
    <experimental>{e('experimental', 'False')}</experimental>
    <deprecated>{e('deprecated', 'False')}</deprecated>
    <tracker>{e('tracker')}</tracker>
    <repository>{e('repository')}</repository>
    <tags>{e('tags')}</tags>
  </pyqgis_plugin>""")
        print(f"built {zname}")
    with open(os.path.join(DIST, "plugins.xml"), "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n<plugins>\n' + "\n".join(entries) + "\n</plugins>\n")
    with open(os.path.join(DIST, "index.html"), "w", encoding="utf-8") as f:
        f.write(f"<!doctype html><title>Hive QGIS plugins</title><h1>Hive QGIS plugins</h1>"
                f"<p>Add <code>{args.base_url}/plugins.xml</code> in QGIS → Plugins → Settings → Add.</p><ul>"
                + "".join(f"<li><a href='{z}'>{z}</a></li>" for z in sorted(os.listdir(DIST)) if z.endswith(".zip"))
                + "</ul>")
    print("wrote dist/plugins.xml")


if __name__ == "__main__":
    main()
