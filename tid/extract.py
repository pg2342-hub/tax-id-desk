"""Pick the operator's legal name and VAT ID out of each legal-notice page.

A page can print several numbers that look alike: a commercial register number, a local tax
number, a parent company's ID, a phone number. Claude reads the text around the candidates
and says which one is the operating company's VAT ID, quoting it exactly. Code then checks
that the quote is really on the page and has the right shape. Each page is read three times
through the Message Batches API; a page counts only when all three reads agree.

    python -m tid.extract --runs 3 [--cohort 2019]   # writes data/extracted_<cohort>.json
"""

from __future__ import annotations

import argparse
import json
import re
import time
from collections import Counter
from pathlib import Path

import anthropic
from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
from anthropic.types.messages.batch_create_params import Request

from tid.ids import FORMAT, compact, parse

ROOT = Path(__file__).resolve().parents[1]
MODEL = "claude-opus-5-5"

SYSTEM = """You read text from a company's legal notice (Impressum, imprint, about or contact page) and identify the company that operates the website and its VAT identifier.

Germany: the VAT ID is the USt-IdNr, DE followed by 9 digits. Do not return the Steuernummer, the Handelsregister (HRB/HRA) number or a W-IdNr.
Austria: the VAT ID is the UID, ATU followed by 8 digits. Do not return the Firmenbuchnummer (FN).
Norway: return the organisation number (9 digits), as printed, including any NO prefix or MVA suffix.

If the page lists several companies, choose the one presented as operating the website or providing the service. If none of the text gives that company's identifier, return null for tax_id_as_printed.
Copy tax_id_as_printed and legal_name exactly as they appear in the text, character for character."""

SCHEMA = {
    "type": "object",
    "properties": {
        "legal_name": {"type": ["string", "null"], "description": "Registered name of the operating company, as printed"},
        "tax_id_as_printed": {"type": ["string", "null"], "description": "The VAT ID or organisation number exactly as printed"},
        "label_as_printed": {"type": ["string", "null"], "description": "The label printed right before the ID, e.g. 'USt-IdNr.:'"},
        "other_entities": {"type": "boolean", "description": "True if the text lists more than one company with its own ID"},
    },
    "required": ["legal_name", "tax_id_as_printed", "label_as_printed", "other_entities"],
    "additionalProperties": False,
}


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def request_for(rec: dict, run: int) -> Request:
    text = "\n\n[...]\n\n".join(rec["found"]["windows"])
    user = f"Country: {rec['country']}\nWebsite: {rec['found']['page']}\n\nText:\n{text}"
    return Request(
        custom_id=f"{rec['key']}__{run}",
        params=MessageCreateParamsNonStreaming(
            model=MODEL,
            max_tokens=2000,
            system=SYSTEM,
            messages=[{"role": "user", "content": user}],
            output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}},
        ),
    )


def check(rec: dict, out: dict) -> list[str]:
    """Code checks on one read. An empty list means the read passed."""
    problems = []
    page = norm(" ".join(rec["found"]["windows"]))
    tid = out.get("tax_id_as_printed")
    if not tid:
        return ["no id returned"]
    if norm(tid) not in page:
        problems.append("id not found verbatim on the page")
    if not FORMAT[rec["country"]].match(compact(tid)):
        problems.append("id has the wrong shape for the country")
    name = out.get("legal_name")
    if name and norm(name) not in page:
        problems.append("legal name not found verbatim on the page")
    return problems


def run(runs: int, cohort: str) -> None:
    client = anthropic.Anthropic()
    recs = json.loads((ROOT / f"data/collected_{cohort}.json").read_text(encoding="utf-8"))
    for r in recs:
        r["key"] = re.sub(r"[^a-z0-9]+", "-", f"{r['country']}-{r['company']}".lower()).strip("-")
    # Code first: a page with no candidate ID never goes to the model.
    todo = [r for r in recs if r["found"] and r["found"]["candidates"]]
    reqs = [request_for(r, i) for r in todo for i in range(runs)]
    print(f"{len(todo)} pages with candidates, {len(reqs)} requests")
    batch = client.messages.batches.create(requests=reqs)
    while True:
        b = client.messages.batches.retrieve(batch.id)
        if b.processing_status == "ended":
            break
        time.sleep(20)
    reads: dict[str, list[dict]] = {}
    usage = Counter()
    for res in client.messages.batches.results(batch.id):
        key, _ = res.custom_id.rsplit("__", 1)
        if res.result.type != "succeeded":
            reads.setdefault(key, []).append({"error": res.result.type})
            continue
        msg = res.result.message
        usage["input"] += msg.usage.input_tokens
        usage["output"] += msg.usage.output_tokens
        if msg.stop_reason == "refusal":
            reads.setdefault(key, []).append({"error": "refusal"})
            continue
        text = next((b.text for b in msg.content if b.type == "text"), "{}")
        reads.setdefault(key, []).append(json.loads(text))

    meta_usage = usage
    score_and_write(recs, reads, runs, cohort, {"batch_id": batch.id, "requests": len(reqs)}, meta_usage)


def score_and_write(recs: list[dict], reads: dict, runs: int, cohort: str, info: dict, usage: Counter) -> None:
    out = []
    for r in recs:
        entry = {k: r[k] for k in ("key", "country", "company", "site")}
        entry["page"] = r["found"]["page"] if r["found"] else None
        entry["candidates"] = r["found"]["candidates"] if r["found"] else []
        rs = reads.get(r["key"], [])
        entry["reads"] = [{**x, "problems": check(r, x) if "error" not in x else [x["error"]]} for x in rs]
        good = [x for x in entry["reads"] if not x["problems"]]
        ids = {compact(x["tax_id_as_printed"]) for x in good}
        if not r["found"] or not entry["candidates"]:
            entry["outcome"] = "no id on page"
        elif len(good) == runs and len(ids) == 1:
            pick = good[0]
            entry["outcome"] = "extracted"
            entry["tax_id_as_printed"] = pick["tax_id_as_printed"]
            entry["legal_name"] = pick["legal_name"]
            entry["label_as_printed"] = pick["label_as_printed"]
            entry["other_entities"] = any(x["other_entities"] for x in good)
            entry["parsed"] = parse(r["country"], pick["tax_id_as_printed"]).__dict__
        elif len(good) == 0 and rs and all(x.get("tax_id_as_printed") is None and "error" not in x for x in rs):
            entry["outcome"] = "no id on page"  # every read agreed there is no operator ID in the text
        else:
            entry["outcome"] = "reads disagree"
        out.append(entry)
    # Batches price: half of $4 input / $20 output per million tokens.
    cost = usage["input"] * 2 / 1e6 + usage["output"] * 10 / 1e6
    meta = {"cohort": cohort, "model": MODEL, "runs": runs, **info,
            "input_tokens": usage["input"], "output_tokens": usage["output"], "cost_usd": round(cost, 4)}
    (ROOT / f"data/extracted_{cohort}.json").write_text(json.dumps({"meta": meta, "records": out}, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(meta), Counter(e["outcome"] for e in out))


def rescore(cohort: str) -> None:
    """Re-apply the code checks to stored reads (no model calls), e.g. after a format rule changes."""
    prev = json.loads((ROOT / f"data/extracted_{cohort}.json").read_text(encoding="utf-8"))
    recs = json.loads((ROOT / f"data/collected_{cohort}.json").read_text(encoding="utf-8"))
    for r in recs:
        r["key"] = re.sub(r"[^a-z0-9]+", "-", f"{r['country']}-{r['company']}".lower()).strip("-")
    reads = {e["key"]: [{k: v for k, v in x.items() if k != "problems"} for x in e["reads"]] for e in prev["records"]}
    m = prev["meta"]
    usage = Counter({"input": m["input_tokens"], "output": m["output_tokens"]})
    score_and_write(recs, reads, m["runs"], cohort, {"batch_id": m.get("batch_id"), "requests": m.get("requests")}, usage)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--cohort", default="today")
    ap.add_argument("--rescore", action="store_true", help="re-check stored reads without calling the model")
    a = ap.parse_args()
    rescore(a.cohort) if a.rescore else run(a.runs, a.cohort)
