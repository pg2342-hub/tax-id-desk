"""Fetch each company's legal-notice page and keep the text around its tax ID.

German and Austrian sites must publish an Impressum with the VAT ID (USt-IdNr / UID);
Norwegian sites usually print the organisation number with MVA in the footer or on an
about page. Nothing here calls a model: this step only finds pages and candidate IDs.

    python -m tid.collect                  # today's pages -> data/collected_today.json
    python -m tid.collect --cohort 2019    # the same pages as archived around 2019 by the
                                           # Internet Archive -> data/collected_2019.json

The 2019 cohort stands in for a customer list whose IDs were collected years ago: each ID is
what the company published then, checked against the authority today.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from tid.ids import FIND

ROOT = Path(__file__).resolve().parents[1]
UA = "tax-id-desk/1.0 (+https://github.com/pg2342-hub/tax-id-desk)"
LINK_WORDS = re.compile(r"impressum|imprint|legal[\s_-]?notice|legal|rechtliches|kontakt|contact|om[\s_-]?oss|about|selskap|company", re.I)
FALLBACK = {
    "DE": ["/impressum", "/de/impressum", "/en/imprint", "/imprint", "/legal-notice", "/en/legal-notice", "/de-de/impressum"],
    "AT": ["/impressum", "/de/impressum", "/en/imprint", "/imprint", "/legal-notice", "/at/impressum"],
    "NO": ["/om-oss", "/kontakt", "/no/om-oss", "/about", "/personvern"],
}
KEYWORDS = {
    "DE": re.compile(r"USt|Umsatzsteuer|VAT|Steuer-?ID|tax", re.I),
    "AT": re.compile(r"UID|USt|Umsatzsteuer|VAT", re.I),
    "NO": re.compile(r"org\.?\s*n|organisasjonsn|MVA|VAT|org\.? ?no", re.I),
}


WAYBACK = re.compile(r"^https?://web\.archive\.org/web/(\d{14})id_/(.*)$")
COHORT = "today"
SNAPSHOT_MIN_YEAR, SNAPSHOT_MAX_YEAR = 2018, 2020


def get(url: str) -> tuple[int, str, str]:
    """Fetch a page. In the 2019 cohort, fetch the Internet Archive copy nearest to 2019."""
    if COHORT != "today":
        # The Internet Archive blocks bursts, so go slowly and back off once when refused.
        for wait in (4, 90):
            time.sleep(wait)
            status, final, html = _get(f"https://web.archive.org/web/{COHORT}id_/{url}")
            if status not in (0, 429, 503):
                break
        m = WAYBACK.match(final)
        if not m or int(m.group(1)[:4]) > SNAPSHOT_MAX_YEAR:
            return status if status in (0, 429, 503) else 404, url, ""
        return status, f"{m.group(2)}#archived-{m.group(1)}", html
    return _get(url)


def _get(url: str) -> tuple[int, str, str]:
    try:
        r = requests.get(url, headers={"User-Agent": UA, "Accept-Language": "de,en;q=0.8,nb;q=0.6"}, timeout=20, allow_redirects=True)
        return r.status_code, r.url, r.text if "html" in r.headers.get("content-type", "") else ""
    except requests.RequestException as e:
        return 0, url, f"__error__ {type(e).__name__}"


def text_of(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for t in soup(["script", "style", "noscript", "svg"]):
        t.decompose()
    return re.sub(r"\s+", " ", soup.get_text(" ")).strip()


def windows(text: str, country: str, width: int = 700) -> list[str]:
    """Text around every candidate ID, merged, capped so a model call stays small."""
    spans = []
    for m in FIND[country].finditer(text):
        a, b = max(0, m.start() - width), min(len(text), m.end() + width)
        if spans and a <= spans[-1][1]:
            spans[-1] = (spans[-1][0], b)
        else:
            spans.append((a, b))
    out = [text[a:b] for a, b in spans]
    return [w for w in out if KEYWORDS[country].search(w)][:4]


def candidates(text: str, country: str) -> list[str]:
    seen = []
    for m in FIND[country].finditer(text):
        s = m.group(0).strip()
        if s not in seen:
            seen.append(s)
    return seen


def legal_links(base: str, html: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    host = ".".join(urlparse(base).netloc.split(":")[0].split(".")[-2:])
    out = []
    for a in soup.find_all("a", href=True):
        label = (a.get_text(" ") or "") + " " + a["href"]
        if LINK_WORDS.search(label):
            u = urljoin(base.split("#")[0], a["href"]).split("#")[0]
            u = WAYBACK.sub(lambda m: m.group(2), u)
            if urlparse(u).netloc.split(":")[0].endswith(host) and u not in out:
                out.append(u)
    # Impressum and imprint first: they are the pages the law says must carry the ID.
    def rank(u: str) -> int:
        if re.search(r"impressum|imprint|legal[-_]?notice|publisher|om-oss", u, re.I):
            return 0
        if re.search(r"legal|kontakt|contact|about|company", u, re.I):
            return 1
        return 2
    out.sort(key=rank)
    return out[:6]


CDX = "https://web.archive.org/cdx/search/cdx"
LEGAL_KEY = r".*(impressum|imprint|legal|om-oss|omoss|kontakt|contact|about|selskap).*"


def archived_legal_pages(site: str) -> list[str]:
    """Ask the archive's index once for the company's legal pages captured 2018-2020.

    One index query replaces guessing paths one archive fetch at a time, which the archive
    throttles. Returns archive URLs, the legal notice first, the capture nearest 2019 first.
    """
    host = urlparse(site).netloc.split(":")[0].removeprefix("www.")
    params = [("url", host + "/*"), ("from", "2018"), ("to", str(SNAPSHOT_MAX_YEAR)),
              ("filter", "statuscode:200"), ("filter", "mimetype:text/html"), ("filter", "urlkey:" + LEGAL_KEY),
              ("collapse", "urlkey"), ("fl", "timestamp,original"), ("output", "json"), ("limit", "300")]
    for wait in (4, 30):
        time.sleep(wait)
        try:
            r = requests.get(CDX, params=params, headers={"User-Agent": UA}, timeout=25)
            if r.status_code == 200:
                rows = r.json()[1:] if r.text.strip() else []
                break
        except (requests.RequestException, ValueError):
            pass
    else:
        return []
    def rank(row):
        ts, u = row
        path = urlparse(u).path.lower()
        first = 0 if re.search(r"impressum|imprint|legal[-_]?notice|om-oss", path) else 1 if re.search(r"legal|kontakt|contact", path) else 2
        return (first, path.count("/"), abs(int(ts[:4]) - 2019), len(u))
    rows.sort(key=rank)
    return [f"https://web.archive.org/web/{ts}id_/{u}" for ts, u in rows[:3]]


def collect_archived(row: dict) -> dict:
    country, site = row["country"], row["site"].rstrip("/")
    tried, best = [], None
    urls = archived_legal_pages(site) or [f"https://web.archive.org/web/{COHORT}id_/{site}"]
    for u in urls:
        status, final, html = _get_archive(u)
        tried.append({"url": u, "status": status})
        if html:
            w = windows(text_of(html), country)
            if w:
                best = {"page": final, "windows": w, "candidates": candidates(" ".join(w), country)}
                break
    return {**row, "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "tried": tried, "found": best}


def _get_archive(url: str) -> tuple[int, str, str]:
    for wait in (4, 60):
        time.sleep(wait)
        status, final, html = _get(url)
        if status not in (0, 429, 503):
            break
    m = WAYBACK.match(final)
    if not m or not SNAPSHOT_MIN_YEAR <= int(m.group(1)[:4]) <= SNAPSHOT_MAX_YEAR:
        return status, url, ""
    return status, f"{m.group(2)}#archived-{m.group(1)}", html


def collect_one(row: dict) -> dict:
    if COHORT != "today":
        return collect_archived(row)
    country, site = row["country"], row["site"].rstrip("/")
    tried = []
    status, final, html = get(site)
    tried.append({"url": site, "status": status})
    pages = [(final, html)] if html else []
    urls = legal_links(final, html) if html else []
    if COHORT != "today":
        urls = urls[:3]  # fewer archive requests per company
    fallback = FALLBACK[country] if COHORT == "today" else FALLBACK[country][:2]
    urls += [site + p for p in fallback if site + p not in urls]
    for u in urls:
        if any(t["url"] == u for t in tried):
            continue
        st, fu, h = get(u)
        tried.append({"url": u, "status": st})
        if h:
            pages.append((fu, h))
            w = windows(text_of(h), country)
            if w:
                break
        time.sleep(0.4)
    best = None
    for url, h in pages:
        t = text_of(h)
        w = windows(t, country)
        if w:
            best = {"page": url, "windows": w, "candidates": candidates(" ".join(w), country)}
            if re.search(r"impressum|imprint|legal|om-oss|kontakt", url, re.I):
                break
    return {
        **row,
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "tried": tried,
        "found": best,
    }


def main(cohort: str, budget_min: float = 1e9) -> None:
    global COHORT
    COHORT = cohort
    rows = list(csv.DictReader(open(ROOT / "data/companies.csv", encoding="utf-8")))
    path = ROOT / f"data/collected_{cohort}.json"
    out, start = [], time.monotonic()
    if cohort != "today" and path.exists():
        # resume: keep companies already collected, except fetches the archive refused or dropped
        out = [r for r in json.loads(path.read_text(encoding="utf-8"))
               if r["found"] or not any(t["status"] in (0, 429, 503) for t in r["tried"])]
    done = {(r["country"], r["company"]) for r in out}
    for i, row in enumerate(rows, 1):
        if (row["country"], row["company"]) in done:
            continue
        if time.monotonic() - start > budget_min * 60:
            print(f"time budget of {budget_min} min reached; stopping after {len(out)} companies", flush=True)
            break
        rec = collect_one(row)
        out.append(rec)
        f = rec["found"]
        print(f"[{i}/{len(rows)}] {row['country']} {row['company']}: {len(f['candidates']) if f else 0} candidate(s)", flush=True)
        path.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")  # keep progress
    found = sum(1 for r in out if r["found"])
    print(f"pages with a tax ID: {found} of {len(out)}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--cohort", default="today", help="today, or a year such as 2019 for archived pages")
    ap.add_argument("--budget-min", type=float, default=1e9, help="stop after this many minutes and keep what was collected")
    a = ap.parse_args()
    main(a.cohort, a.budget_min)
