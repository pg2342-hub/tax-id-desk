from tid.collect import candidates, windows
from tid.decide import name_match
from tid.ids import at_check, de_check, no_check, parse


def test_check_digits_known_numbers():
    assert de_check("136695976")
    assert not de_check("136695977")
    assert at_check("13585627")
    assert not at_check("13585628")
    assert no_check("974760673")
    assert not no_check("974760674")


def test_parse_messy_formats():
    p = parse("DE", "DE 136 695 976")
    assert p.format_ok and p.checksum_ok and p.number == "136695976"
    p = parse("AT", "ATU 13585627")
    assert p.format_ok and p.number == "13585627"
    p = parse("NO", "Org.nr. 974 760 673 MVA".split("Org.nr. ")[1])
    assert p.format_ok and p.checksum_ok and p.number == "974760673"


def test_format_only_accepts_a_bad_check_digit():
    p = parse("DE", "DE136695977")
    assert p.format_ok and not p.checksum_ok


def test_candidates_need_a_tax_keyword_nearby():
    text = "Telefon +49 30 1234567 ... USt-IdNr.: DE 136 695 976 ... HRB 12345 B"
    assert candidates(text, "DE") == ["DE 136 695 976"]
    assert windows("Order number DE136695976 shipped", "DE") == []


def test_name_match_ignores_legal_forms():
    assert name_match("Personio SE & Co. KG", "PERSONIO SE & CO. KG") == "matches"
    assert name_match("Example GmbH", "Other Holding AG") == "differs"
    assert name_match("Example GmbH", None) == "not returned"
