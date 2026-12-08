"""Turn authority answers into tax decisions, a review queue and invoice wording.

The setting: a US software company sells a subscription (an electronically supplied service)
to business customers in Germany, Austria and Norway. When the customer is a VAT-registered
business, the customer accounts for the VAT (reverse charge) and the invoice carries no VAT.
When it is not, the seller charges local VAT through its own registration (EU non-Union OSS,
Norway VOEC).

Two ways to decide whether a customer counts as a business:
- format only: the ID has the right shape (what many billing setups mark "Valid");
- this desk: the tax authority confirms the ID today.

Rule for acting on its own: when the authority confirms and nothing about the tax changes,
the desk sets the status and keeps the proof. Anything that would change the tax on invoices
already sent, or an ID that belongs to a different entity, goes to a review queue for the
customer's controller.

    python -m tid.decide             # every cohort -> results/summary.json and results/review_queue.csv
"""

from __future__ import annotations

import csv
import json
import re
from collections import Counter
from pathlib import Path

from tid.ids import Parsed, display, parse

ROOT = Path(__file__).resolve().parents[1]
RATE = {"DE": 19, "AT": 20, "NO": 25}
SCHEME = {"DE": "EU non-Union OSS", "AT": "EU non-Union OSS", "NO": "VOEC"}
WORDING = {
    "DE": "Reverse charge: the recipient is liable for the VAT (Article 196, Council Directive 2006/112/EC). "
          "Steuerschuldnerschaft des Leistungsempfängers.",
    "AT": "Reverse charge: the recipient is liable for the VAT (Article 196, Council Directive 2006/112/EC). "
          "Übergang der Steuerschuld auf den Leistungsempfänger.",
    "NO": "Reverse charge: the recipient accounts for Norwegian VAT on services bought from abroad "
          "(merverdiavgiftsloven § 11-3).",
}
LEGAL_FORMS = r"\b(gmbh|mbh|ag|se|kg|co|ohg|ug|haftungsbeschränkt|as|asa|ab|ltd|limited|inc|bv|nv|sa|s\.a|plc|holding|group|und|and|&)\b"


def name_tokens(s: str | None) -> set[str]:
    s = (s or "").lower()
    s = re.sub(r"[^\wäöüßæøå& ]+", " ", s)
    s = re.sub(LEGAL_FORMS, " ", s)
    return {t for t in s.split() if len(t) > 1}


def name_match(page_name: str | None, registry_name: str | None) -> str:
    if not registry_name:
        return "not returned"
    a, b = name_tokens(page_name), name_tokens(registry_name)
    if not a or not b:
        return "not returned"
    if a <= b or b <= a or len(a & b) / len(a | b) >= 0.5:
        return "matches"
    return "differs"


def decide(r: dict) -> dict:
    p = Parsed(**r["parsed"])
    a = r.get("authority") or {}
    st = a.get("status")
    baseline_rc = p.format_ok  # format-only: right shape means business, so reverse charge
    nm = name_match(r.get("legal_name"), a.get("name"))
    d = {
        "key": r["key"], "country": r["country"], "company": r["company"], "page": r["page"],
        "as_printed": r["tax_id_as_printed"], "label": r.get("label_as_printed"), "normalized": display(p),
        "legal_name": r.get("legal_name"), "registry_name": a.get("name"), "name_check": nm,
        "checksum_ok": p.checksum_ok, "format_status": "Valid" if p.format_ok else "Invalid",
        "authority": a.get("source"), "authority_status": st, "checked_at": a.get("checked_at"),
        "proof": a.get("request_date") or a.get("checked_at"), "user_error": a.get("user_error"),
    }
    if st == "VALID":
        d["desk_status"], d["reverse_charge"] = "Verified", True
    elif st == "UNAVAILABLE":
        d["desk_status"], d["reverse_charge"] = "Pending", baseline_rc
    elif st in ("NOT_VAT_REGISTERED", "WINDING_UP", "SUB_UNIT"):
        # Still a business: VOEC covers only non-business buyers, so no VAT is charged; the buyer
        # accounts for it under mval. § 11-3. A person confirms the entity before the status is set.
        d["desk_status"], d["reverse_charge"] = "Check", True
    elif st == "INVALID":
        d["desk_status"], d["reverse_charge"] = "Invalid", False
    else:
        d["desk_status"], d["reverse_charge"] = "Not checked", baseline_rc
    d["format_reverse_charge"] = baseline_rc
    d["tax_changes"] = d["reverse_charge"] != baseline_rc

    reasons = []
    if d["tax_changes"] and not d["reverse_charge"]:
        why = {"INVALID": "the tax authority does not recognise this ID",
               "NOT_VAT_REGISTERED": "the entity exists but is not in the VAT register",
               "WINDING_UP": "the entity is in bankruptcy or being wound up",
               "SUB_UNIT": "the number is a sub-unit; VAT is registered on its parent entity"}.get(st, st)
        reasons.append(f"Reverse charge would stop: {why}. Invoices already sent left out {RATE[p.country]}% VAT ({SCHEME[p.country]}).")
    if st in ("NOT_VAT_REGISTERED", "WINDING_UP", "SUB_UNIT"):
        why = {"NOT_VAT_REGISTERED": "The entity is in the business register but not the VAT register.",
               "WINDING_UP": "The entity is in bankruptcy or being wound up.",
               "SUB_UNIT": "The number is a sub-unit; bill the parent entity's organisation number."}[st]
        reasons.append(why + " It is still a business buyer, so no VOEC VAT is charged; confirm the entity before the status is set.")
    if nm == "differs":
        reasons.append("The registry name differs from the company named on the page, so the ID may belong to another entity.")
    if r.get("other_entities") and nm == "differs":
        reasons.append("The page lists more than one company with its own ID.")
    if st == "UNAVAILABLE":
        d["action"] = "Retry"
    elif reasons:
        d["action"] = "Review"
    else:
        d["action"] = "Auto"
    d["reasons"] = reasons
    d["invoice_note"] = WORDING[p.country] + f" Customer VAT ID: {display(p) if p.country != 'NO' else 'NO ' + p.number + ' MVA'}." if d["reverse_charge"] else \
        f"Charge {RATE[p.country]}% VAT under {SCHEME[p.country]}."
    return d


def cohort_summary(cohort: str, today_ids: dict[str, str]) -> dict:
    recs = json.loads((ROOT / f"results/checks_{cohort}.json").read_text(encoding="utf-8"))["records"]
    meta = json.loads((ROOT / f"data/extracted_{cohort}.json").read_text(encoding="utf-8"))["meta"]
    decided = []
    for r in recs:
        if r.get("outcome") != "extracted":
            continue
        d = decide(r)
        d["cohort"] = cohort
        d["archived_at"] = r["page"].split("#archived-")[1][:8] if r.get("page") and "#archived-" in r["page"] else None
        now_id = today_ids.get(r["key"])
        d["published_today"] = now_id
        if cohort != "today" and now_id and now_id != d["normalized"]:
            d["reasons"].append(f"The company publishes a different ID today: {now_id}.")
            if d["action"] == "Auto":
                d["action"] = "Review"
        decided.append(d)
    funnel = {
        "companies": len(recs),
        "page_with_id": sum(1 for r in recs if any(parse(r["country"], c).checksum_ok for c in r.get("candidates") or [])),
        "extracted": len(decided),
        "reads_disagree": sum(1 for r in recs if r.get("outcome") == "reads disagree"),
        "format_valid": sum(1 for d in decided if d["format_status"] == "Valid"),
        "checksum_ok": sum(1 for d in decided if d["checksum_ok"]),
        "authority_valid": sum(1 for d in decided if d["authority_status"] == "VALID"),
    }
    by_country = {}
    for c in ("DE", "AT", "NO"):
        rows = [d for d in decided if d["country"] == c]
        by_country[c] = {
            "companies": sum(1 for r in recs if r["country"] == c),
            "checked": len(rows),
            "statuses": dict(Counter(d["authority_status"] for d in rows)),
            "actions": dict(Counter(d["action"] for d in rows)),
            "name_check": dict(Counter(d["name_check"] for d in rows)),
        }
    return {
        "model_meta": meta,
        "funnel": funnel,
        "by_country": by_country,
        "actions": dict(Counter(d["action"] for d in decided)),
        "tax_changes": sum(1 for d in decided if d["tax_changes"]),
        "records": decided,
        "not_extracted": [{"company": r["company"], "country": r["country"], "outcome": r.get("outcome"), "page": r.get("page")}
                          for r in recs if r.get("outcome") != "extracted"],
    }


def main() -> None:
    cohorts = sorted((p.stem.split("_", 1)[1] for p in (ROOT / "results").glob("checks_*.json")), key=lambda c: c != "today")
    today = cohort_summary("today", {}) if "today" in cohorts else {"records": []}
    today_ids = {d["key"]: d["normalized"] for d in today["records"]}
    out = {"cohorts": {}}
    for c in cohorts:
        out["cohorts"][c] = today if c == "today" else cohort_summary(c, today_ids)
    (ROOT / "results/summary.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    with open(ROOT / "results/review_queue.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["cohort", "company", "country", "id_as_printed", "authority_status", "registry_name", "reasons", "invoice_note_if_approved", "approved_by"])
        for c, sm in out["cohorts"].items():
            for d in sm["records"]:
                if d["action"] == "Review":
                    w.writerow([c, d["company"], d["country"], d["as_printed"], d["authority_status"], d["registry_name"] or "", " ".join(d["reasons"]), d["invoice_note"], ""])
    for c, sm in out["cohorts"].items():
        print(c, json.dumps({k: sm[k] for k in ("funnel", "actions", "tax_changes")}))


if __name__ == "__main__":
    main()
