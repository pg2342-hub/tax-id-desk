"""Check every extracted ID live with its tax authority.

    python -m tid.verify [--cohort 2019]   # reads data/extracted_<cohort>.json, writes results/checks_<cohort>.json
    python -m tid.verify --recheck         # re-checks the IDs already checked (no model calls)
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


def main(recheck: bool, cohort: str) -> None:
    if recheck:
        prev = json.loads((ROOT / f"results/checks_{cohort}.json").read_text(encoding="utf-8"))
        recs = prev["records"]
    else:
        recs = json.loads((ROOT / f"data/extracted_{cohort}.json").read_text(encoding="utf-8"))["records"]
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
    (ROOT / f"results/checks_{cohort}.json").write_text(json.dumps({"records": recs}, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--recheck", action="store_true")
    ap.add_argument("--cohort", default="today")
    a = ap.parse_args()
    main(a.recheck, a.cohort)
