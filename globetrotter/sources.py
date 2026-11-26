"""The source list: catalogs the user searches, plus a cached copy of every collection in them.
Saved as JSON so the Sources tab opens instantly and refreshes in the background."""
import copy
import json
import os
import time

from .stac import DEFAULT_CATALOGS, discover_catalogs, list_collections


class SourceStore:
    def __init__(self, path):
        self.path = path
        self.data = {"catalogs": copy.deepcopy(DEFAULT_CATALOGS), "collections": {}, "refreshed": {},
                     "discovered": [], "discovered_at": 0, "refresh_days": 7}
        self.load()

    # ---------------------------------------------------------------- persistence
    def load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                saved = json.load(f)
            self.data.update(saved)
            # Make sure built-in catalogs are always present (and pick up updated notes).
            by_url = {c["url"]: c for c in self.data["catalogs"]}
            for d in DEFAULT_CATALOGS:
                if d["url"] in by_url:
                    by_url[d["url"]].update(copy.deepcopy(d))  # pick up new names, notes, auth
                else:
                    self.data["catalogs"].append(copy.deepcopy(d))
        except (OSError, ValueError):
            pass

    def save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=1)
        os.replace(tmp, self.path)

    # ---------------------------------------------------------------- catalogs
    @property
    def catalogs(self):
        return self.data["catalogs"]

    def catalog(self, url):
        return next((c for c in self.catalogs if c["url"] == url), None)

    def add_catalog(self, name, url, note=""):
        url = url.rstrip("/")
        if not self.catalog(url):
            self.catalogs.append({"name": name or url, "url": url, "note": note, "user": True})
            self.save()

    def remove_catalog(self, url):
        self.data["catalogs"] = [c for c in self.catalogs if c["url"] != url]
        self.data["collections"].pop(url, None)
        self.data["refreshed"].pop(url, None)
        self.save()

    def collections(self, url):
        return self.data["collections"].get(url, [])

    # ---------------------------------------------------------------- refresh
    def stale(self, url=None, now=None):
        now = now or time.time()
        limit = float(self.data.get("refresh_days", 7)) * 86400
        urls = [url] if url else [c["url"] for c in self.catalogs]
        return [u for u in urls if now - self.data["refreshed"].get(u, 0) > limit and not self.recently_failed(u, now=now)]

    def refresh(self, http, urls=None, progress=None, cancelled=None):
        """Fetch collections for the given catalogs. Returns {url: error} for failures.
        Also records which collections are new since last time."""
        urls = urls or [c["url"] for c in self.catalogs]
        errors = {}
        for i, u in enumerate(urls):
            if cancelled and cancelled():
                break
            if progress:
                progress(i, len(urls), u)
            try:
                old = {c["id"] for c in self.collections(u)}
                cols = list_collections(http, u)
                for c in cols:
                    c["new"] = bool(old) and c["id"] not in old
                self.data["collections"][u] = cols
                self.data["refreshed"][u] = time.time()
            except Exception as e:
                errors[u] = str(e)
                self.data.setdefault("failed", {})[u] = time.time()
        self.save()
        return errors

    def recently_failed(self, url, within=3600, now=None):
        """True if this catalog's collection list failed to load in the last hour (don't hammer it)."""
        return (now or time.time()) - self.data.get("failed", {}).get(url, 0) < within

    def refresh_discovered(self, http):
        self.data["discovered"] = discover_catalogs(http)
        self.data["discovered_at"] = time.time()
        self.save()
        return self.data["discovered"]

    # ---------------------------------------------------------------- what "search all" includes
    def is_included(self, url, cid=None):
        if url in self.data.setdefault("disabled", []):
            return False
        return cid is None or cid not in self.data.setdefault("excluded", {}).get(url, [])

    def set_included(self, url, cid, on, save=True):
        """cid=None toggles the whole catalog."""
        if cid is None:
            dis = self.data.setdefault("disabled", [])
            if on and url in dis:
                dis.remove(url)
            elif not on and url not in dis:
                dis.append(url)
        else:
            ex = self.data.setdefault("excluded", {}).setdefault(url, [])
            if on and cid in ex:
                ex.remove(cid)
            elif not on and cid not in ex:
                ex.append(cid)
        if save:
            self.save()

    def search_jobs(self, bbox, date_from=None, date_to=None, categories=None):
        """[(catalog_url, collection_id)] for every included collection that could cover the area/dates,
        optionally only those in the given categories."""
        from .categories import collection_category
        from .stac import collection_relevant
        jobs = []
        for cat in self.catalogs:
            if not self.is_included(cat["url"]):
                continue
            for c in self.collections(cat["url"]):
                if categories is not None and collection_category(c) not in categories:
                    continue
                if self.is_included(cat["url"], c["id"]) and collection_relevant(c, bbox, date_from, date_to):
                    jobs.append((cat["url"], c["id"]))
        return jobs

    def collection(self, url, cid):
        return next((c for c in self.collections(url) if c["id"] == cid), None)

    # ---------------------------------------------------------------- non-STAC sources
    def special_included(self, key):
        return key not in self.data.setdefault("special_off", [])

    def set_special_included(self, key, on):
        off = self.data.setdefault("special_off", [])
        if on and key in off:
            off.remove(key)
        elif not on and key not in off:
            off.append(key)
        self.save()

    def special_settings(self, key):
        return self.data.setdefault("special", {}).setdefault(key, {})
