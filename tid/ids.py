"""Tax ID formats, offline check digits and normalization for the countries this desk covers.

Germany and Austria use EU VAT numbers (checked live in VIES). Norway uses the 9-digit
organisation number, with VAT registration read from the Brønnøysund register.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# What a format-only check accepts once spaces, dots and dashes are stripped.
FORMAT = {
    "DE": re.compile(r"^DE\d{9}$"),
    "AT": re.compile(r"^ATU\d{8}$"),
    "NO": re.compile(r"^(NO)?\d{9}(MVA|VAT)?$"),
}

# Patterns used to find candidates in page text (tolerant of spaces and dots).
FIND = {
    "DE": re.compile(r"\bDE[\s.\-]?(\d[\s.\-]?){8}\d\b"),
    "AT": re.compile(r"\bATU[\s.\-]?(\d[\s.\-]?){7}\d\b"),
    "NO": re.compile(r"\b(?:NO[\s.\-]?)?(\d[\s.\-]?){8}\d(?:[\s.\-]?(?:MVA|VAT))?\b"),
}


def compact(raw: str) -> str:
    """Uppercase and drop the separators people type into tax IDs."""
    return re.sub(r"[\s.\-_/]", "", raw or "").upper()


def de_check(digits: str) -> bool:
    """ISO 7064 MOD 11,10, the German USt-IdNr check digit."""
    if not re.fullmatch(r"\d{9}", digits) or digits[0] == "0":
        return False
    product = 10
    for d in digits[:8]:
        s = (int(d) + product) % 10
        if s == 0:
            s = 10
        product = (2 * s) % 11
    check = 11 - product
    if check == 10:
        check = 0
    return check == int(digits[8])


def at_check(digits: str) -> bool:
    """Austrian UID check digit over the 8 digits after ATU."""
    if not re.fullmatch(r"\d{8}", digits):
        return False
    total = 0
    for i, d in enumerate(digits[:7]):
        v = int(d)
        if i % 2 == 1:
            v *= 2
            v = v // 10 + v % 10
        total += v
    return (10 - (total + 4) % 10) % 10 == int(digits[7])


def no_check(digits: str) -> bool:
    """Norwegian organisation number, MOD 11 with weights 3 2 7 6 5 4 3 2."""
    if not re.fullmatch(r"\d{9}", digits):
        return False
    weights = [3, 2, 7, 6, 5, 4, 3, 2]
    r = 11 - sum(int(d) * w for d, w in zip(digits[:8], weights)) % 11
    if r == 11:
        r = 0
    if r == 10:
        return False
    return r == int(digits[8])


@dataclass
class Parsed:
    country: str
    raw: str
    compact: str
    number: str  # the part sent to the registry
    format_ok: bool  # what a format-only check says
    checksum_ok: bool  # offline check digit


def parse(country: str, raw: str) -> Parsed:
    c = compact(raw)
    fmt = bool(FORMAT[country].match(c))
    if country == "DE":
        number = c[2:] if c.startswith("DE") else c
        ok = de_check(number)
    elif country == "AT":
        number = c[3:] if c.startswith("ATU") else c
        ok = at_check(number)
    else:
        number = re.sub(r"^NO|(MVA|VAT)$", "", c)
        ok = no_check(number)
    return Parsed(country, raw, c, number, fmt, ok and fmt)


def vies_number(p: Parsed) -> str:
    """The number as VIES wants it: no country prefix, but Austria keeps its U."""
    return ("U" + p.number) if p.country == "AT" else p.number


def display(p: Parsed) -> str:
    if p.country == "DE":
        return f"DE{p.number}"
    if p.country == "AT":
        return f"ATU{p.number}"
    return f"NO{p.number}MVA"
