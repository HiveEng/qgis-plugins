# Hive Engineering QGIS plugins

QGIS plugins built and used at Hive Engineering.

| Plugin | What it does |
| --- | --- |
| [GlobeTrotter](globetrotter/README.md) | Draw an area, list every free image, aerial photo, elevation and radar dataset that covers it, and download them clipped and georeferenced for QGIS or AutoCAD. Includes an auto-updating source list, satellite fact sheets with live orbits, Statistics Canada 2021 Census data, and NB/NS property assessments and sales for the area. |

## Install (recommended: automatic updates)

1. In QGIS: **Plugins → Manage and Install Plugins → Settings → Add…**
2. Name: `Hive plugins`, URL: `https://hiveeng.github.io/qgis-plugins/plugins.xml`
3. Go to **All**, search for the plugin, and install.

Hive plugins appear under **Plugins → Hive** and on the **Hive** toolbar. When a newer version is
published, each plugin shows an "is available" notice at start-up with an **Update…** button.

Or download a zip from the published page and use **Install from ZIP**.

## Repository layout

```
<plugin folder>/      one folder per plugin (contains metadata.txt); the folder name is the plugin id
shared/               code every Hive plugin carries (Plugins → Hive menu, Hive toolbar, update notice)
tests/                tests; test_dock.py and test_earthdata.py need QGIS installed
scripts/build.py      builds dist/<plugin>.<version>.zip and dist/plugins.xml
.github/workflows/    tests, builds and publishes to GitHub Pages on every push to main
```

## Releasing a new version

1. Change the code, then bump `version=` in the plugin's `metadata.txt`.
2. Commit and push to `main`. The workflow tests, builds and publishes; QGIS sees the update.

## Adding another plugin

Create a new top-level folder with its `__init__.py` and `metadata.txt`, run `python scripts/sync_shared.py`
to copy in `hive_common.py`, and in `initGui` call `hive_common.add_to_hive(iface, action)` and start a
`hive_common.UpdateChecker`. The build picks the folder up automatically.

After editing anything in `shared/`, run `python scripts/sync_shared.py`; the build refuses to run if a
plugin's copy is out of date.

## Never commit

Passwords, API keys or tokens. GlobeTrotter stores logins (e.g. NASA Earthdata) in each user's own QGIS
password store, not in the code.
