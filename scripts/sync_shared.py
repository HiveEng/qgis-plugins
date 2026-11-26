#!/usr/bin/env python3
"""Copy shared/*.py into every plugin folder. Run after editing anything in shared/."""
import os
import shutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHARED = os.path.join(ROOT, "shared")


def plugin_folders():
    return [d for d in sorted(os.listdir(ROOT)) if os.path.isfile(os.path.join(ROOT, d, "metadata.txt"))]


def drift():
    """[(plugin, file)] whose copy differs from shared/."""
    out = []
    for f in sorted(os.listdir(SHARED)):
        if not f.endswith(".py"):
            continue
        canon = open(os.path.join(SHARED, f), "rb").read()
        for d in plugin_folders():
            p = os.path.join(ROOT, d, f)
            if not os.path.exists(p) or open(p, "rb").read() != canon:
                out.append((d, f))
    return out


if __name__ == "__main__":
    for d, f in drift():
        shutil.copy2(os.path.join(SHARED, f), os.path.join(ROOT, d, f))
        print(f"updated {d}/{f}")
