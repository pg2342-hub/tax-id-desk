"""Live checks against the tax authorities' own public services. No sign-up or key needed.

- EU VIES (European Commission) for DE and AT VAT numbers.
- Brønnøysund Register Centre (Enhetsregisteret) for Norwegian organisation numbers,
  including whether the entity is in the VAT register (Merverdiavgiftsregisteret).
"""

from __future__ import annotations

import time
from datetime import datetime, timezone

import requests

UA = "tax-id-desk/1.0 (+https://github.com/pg2342-hub/tax-id-desk)"
VIES = "https://ec.europa.eu/taxation_customs/vies/rest-api/check-vat-number"
BRREG = "https://data.brreg.no/enhetsregisteret/api/enheter/{}"
# VIES answers these when a member state's own system is down or busy: try again later.
RETRYABLE = {"MS_UNAVAILABLE", "TIMEOUT", "SERVICE_UNAVAILABLE", "MS_MAX_CONCURRENT_REQ", "GLOBAL_MAX_CONCURRENT_REQ"}


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def vies(country: str, number: str, tries: int = 4) -> dict:
    """One VIES check. Returns status VALID, INVALID or UNAVAILABLE plus what VIES said."""
    last = {}
    for attempt in range(tries):
        try:
            r = requests.post(VIES, json={"countryCode": country, "vatNumber": number},
                              headers={"User-Agent": UA, "Accept": "application/json"}, timeout=30)
            body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {"http": r.status_code}
        except (requests.RequestException, ValueError) as e:
            body = {"error": type(e).__name__}
        last = body
        err = ""
        if isinstance(body, dict):
            err = body.get("userError") or ((body.get("errorWrappers") or [{}])[0].get("error")) or ""
        if body.get("valid") is True:
            return {"source": "VIES", "status": "VALID", "checked_at": now(), "name": clean(body.get("name")),
                    "address": clean(body.get("address")), "request_date": body.get("requestDate"), "raw": slim(body)}
        if body.get("valid") is False and err not in RETRYABLE:
            return {"source": "VIES", "status": "INVALID", "checked_at": now(), "user_error": err or "INVALID", "raw": slim(body)}
        time.sleep(5 * (attempt + 1))
    return {"source": "VIES", "status": "UNAVAILABLE", "checked_at": now(), "raw": slim(last)}


def brreg(orgnr: str) -> dict:
    """One Brønnøysund lookup. VALID means the entity exists and is VAT registered."""
    try:
        r = requests.get(BRREG.format(orgnr), headers={"User-Agent": UA, "Accept": "application/json"}, timeout=30)
    except requests.RequestException as e:
        return {"source": "Brreg", "status": "UNAVAILABLE", "checked_at": now(), "raw": {"error": type(e).__name__}}
    if r.status_code == 404:
        # Not a main entity. It may be a sub-unit (underenhet), which has no VAT registration of its own.
        sub = requests.get(BRREG.format(orgnr).replace("/enheter/", "/underenheter/"), headers={"User-Agent": UA}, timeout=30)
        if sub.status_code == 200:
            j = sub.json()
            return {"source": "Brreg", "status": "SUB_UNIT", "checked_at": now(), "name": j.get("navn"),
                    "parent": j.get("overordnetEnhet"), "raw": {"navn": j.get("navn")}}
        return {"source": "Brreg", "status": "INVALID", "checked_at": now(), "user_error": "NOT_FOUND", "raw": {"http": 404}}
    if r.status_code == 410:
        return {"source": "Brreg", "status": "INVALID", "checked_at": now(), "user_error": "DELETED", "raw": {"http": 410}}
    if r.status_code != 200:
        return {"source": "Brreg", "status": "UNAVAILABLE", "checked_at": now(), "raw": {"http": r.status_code}}
    j = r.json()
    vat = bool(j.get("registrertIMvaregisteret"))
    flags = [k for k in ("konkurs", "underAvvikling", "underTvangsavviklingEllerTvangsopplosning") if j.get(k)]
    status = "VALID" if vat and not flags else ("NOT_VAT_REGISTERED" if not vat else "WINDING_UP")
    addr = j.get("forretningsadresse") or {}
    return {"source": "Brreg", "status": status, "checked_at": now(), "name": j.get("navn"),
            "address": ", ".join(addr.get("adresse", []) + [addr.get("postnummer", ""), addr.get("poststed", "")]).strip(", "),
            "flags": flags, "raw": {"navn": j.get("navn"), "registrertIMvaregisteret": vat, "organisasjonsform": (j.get("organisasjonsform") or {}).get("kode")}}


def clean(s):
    if not s or s.strip() in {"---", ""}:
        return None
    return " ".join(s.split())


def slim(body: dict) -> dict:
    return {k: body.get(k) for k in ("valid", "userError", "requestDate", "name", "address") if isinstance(body, dict) and k in body}
