"""Check every extracted ID live with its tax authority.

    python -m tid.verify             # reads data/extracted.json, writes results/checks.json
    python -m tid.verify --recheck   # re-checks the IDs already in results/checks.json (no model calls)
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from tid.ids import Parsed, vies_number
from tid.registries import brreg, vies

ROOT = Path(__file__).resolve().parents[1]


def check_one(p: Parsed) -> dict:
    if p.country in ("DE", "AT"):
        return vies(p.country, vies_number(p))
    return brreg(p.number)


def main(recheck: bool) -> None:
    if recheck:
        prev = json.loads((ROOT / "results/checks.json").read_text(encoding="utf-8"))
        recs = prev["records"]
    else:
        recs = json.loads((ROOT / "data/extracted.json").read_text(encoding="utf-8"))["records"]
    for r in recs:
        if r.get("outcome") != "extracted":
            continue
        p = Parsed(**r["parsed"])
        if not p.format_ok:
            r["authority"] = {"status": "NOT_CHECKED", "reason": "wrong shape"}
            continue
        history = r.get("history", [])
        if "authority" in r and recheck:
            history.append(r["authority"])
        r["authority"] = check_one(p)
        r["history"] = history
        print(r["country"], r["company"], p.number, r["authority"]["status"], flush=True)
        time.sleep(1.2)
    # A second pass for anything the authority could not answer the first time.
    for r in recs:
        a = r.get("authority") or {}
        if a.get("status") == "UNAVAILABLE":
            time.sleep(10)
            r["authority"] = check_one(Parsed(**r["parsed"]))
            print("retry", r["company"], r["authority"]["status"], flush=True)
    (ROOT / "results").mkdir(exist_ok=True)
    (ROOT / "results/checks.json").write_text(json.dumps({"records": recs}, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--recheck", action="store_true")
    main(ap.parse_args().recheck)
