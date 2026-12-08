"""Fetch each company's legal-notice page and keep the text around its tax ID.

German and Austrian sites must publish an Impressum with the VAT ID (USt-IdNr / UID);
Norwegian sites usually print the organisation number with MVA in the footer or on an
about page. Nothing here calls a model: this step only finds pages and candidate IDs.

    python -m tid.collect            # writes data/collected.json
"""

from __future__ import annotations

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


def get(url: str) -> tuple[int, str, str]:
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
            u = urljoin(base, a["href"]).split("#")[0]
            if urlparse(u).netloc.split(":")[0].endswith(host) and u not in out:
                out.append(u)
    # Impressum and imprint first: they are the pages the law says must carry the ID.
    out.sort(key=lambda u: 0 if re.search(r"impressum|imprint|legal", u, re.I) else 1)
    return out[:5]


def collect_one(row: dict) -> dict:
    country, site = row["country"], row["site"].rstrip("/")
    tried = []
    status, final, html = get(site)
    tried.append({"url": site, "status": status})
    pages = [(final, html)] if html else []
    urls = legal_links(final, html) if html else []
    urls += [site + p for p in FALLBACK[country] if site + p not in urls]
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


def main() -> None:
    rows = list(csv.DictReader(open(ROOT / "data/companies.csv", encoding="utf-8")))
    out = []
    for i, row in enumerate(rows, 1):
        rec = collect_one(row)
        out.append(rec)
        f = rec["found"]
        print(f"[{i}/{len(rows)}] {row['country']} {row['company']}: {len(f['candidates']) if f else 0} candidate(s)", flush=True)
    (ROOT / "data/collected.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    found = sum(1 for r in out if r["found"])
    print(f"pages with a tax ID: {found} of {len(out)}")


if __name__ == "__main__":
    main()
