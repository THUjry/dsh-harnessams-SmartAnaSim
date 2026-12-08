# -*- coding: utf-8 -*-
"""Small shared helpers for the HarnessAMS pipeline scripts.

The family-level `harnessams.json` discovery is retired (2026-11-19, decisions.md §2.1):
config is per-project now (<project>/.harnessams/workspace_config.json on the
plugin side), and the only consumer the family walker had left — the sweep
worker's spectre_cmd lookup — takes the executable from --spectre-cmd,
sweep_config.spectre_cmd, or PATH. What remains here: timestamps, atomic
writes and the errlog helper. Nothing below <project>/.harnessams/ is read —
this script tree runs without the top-level plugin.
"""
import json
import os
from datetime import datetime, timezone


def utc_now():
    """UTC timestamp used by every progress / metadata file (second precision)."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def atomic_write_json(path, obj):
    """Write JSON through a sibling .tmp file, then os.replace (crash-safe)."""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path)


def write_errlog(work_dir, message):
    """Append a timestamped line to <work_dir>/errlog.txt (never raises)."""
    try:
        os.makedirs(work_dir, exist_ok=True)
        with open(os.path.join(work_dir, "errlog.txt"), "a",
                  encoding="utf-8", newline="\n") as f:
            f.write("[%s] %s\n" % (utc_now(), message))
    except OSError:
        pass
