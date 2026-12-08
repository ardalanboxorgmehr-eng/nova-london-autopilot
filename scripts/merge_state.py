#!/usr/bin/env python3
"""Merge this run's state/dm_sent.json into the one on GitHub, so two runs never lose each other's records."""
import json, sys
mine = json.load(open(sys.argv[1], encoding="utf-8"))
path = "state/dm_sent.json"
try:
    theirs = json.load(open(path, encoding="utf-8"))
except (OSError, ValueError):
    theirs = {}
for k, v in mine.items():
    if isinstance(v, dict) and isinstance(theirs.get(k), dict) and not k.startswith("_report"):
        theirs[k].update(v)
    else:
        theirs[k] = v
with open(path, "w", encoding="utf-8") as f:
    json.dump(theirs, f, ensure_ascii=False, indent=2)
    f.write("\n")
