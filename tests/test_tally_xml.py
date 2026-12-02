from datetime import date
from decimal import Decimal

import pytest

from tallymcp import tally_xml as tx


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("-1234.50", Decimal("-1234.50")),
        ("1,234.50", Decimal("1234.50")),
        ("1234.50 Dr", Decimal("-1234.50")),
        ("1234.50 Cr", Decimal("1234.50")),
        ("", Decimal("0")),
        (None, Decimal("0")),
        ("$ 100.00 @ ₹ 83.00/$ = 8300.00", Decimal("8300.00")),
    ],
)
def test_parse_amount(raw, expected):
    assert tx.parse_amount(raw) == expected


def test_dates_round_trip():
    assert tx.to_tally_date(date(2025, 4, 1)) == "20250401"
    assert tx.from_tally_date("20250401") == date(2025, 4, 1)
    assert tx.from_tally_date("1-Apr-2025") == date(2025, 4, 1)
    assert tx.from_tally_date("") is None


def test_request_escapes_names():
    body = tx.ledgers_request('A&B "Co" <Ltd>').decode()
    assert "A&amp;B" in body and "&lt;Ltd&gt;" in body
    root = tx.safe_fromstring(body)
    assert root.findtext(".//SVCURRENTCOMPANY") == 'A&B "Co" <Ltd>'


def test_response_strips_illegal_char_refs():
    root = tx.parse_response(b"<ENVELOPE><NARRATION>bad&#4;char&#x1F;ok&#10;</NARRATION></ENVELOPE>")
    assert root.findtext("NARRATION") == "badcharok\n"


def test_utf16_response():
    root = tx.parse_response("<ENVELOPE><X>₹</X></ENVELOPE>".encode("utf-16"))
    assert root.findtext("X") == "₹"


def test_lineerror_raises():
    with pytest.raises(tx.TallyXMLError, match="does not exist"):
        tx.parse_response(b"<RESPONSE><LINEERROR>Ledger 'X' does not exist!</LINEERROR></RESPONSE>")


def test_voucher_import_signs():
    body = tx.voucher_import_request(
        None, "Payment", date(2025, 5, 1), [("Rent", Decimal("-100")), ("Cash", Decimal("100"))]
    )
    root = tx.safe_fromstring(body)
    lines = root.findall(".//ALLLEDGERENTRIES.LIST")
    assert [(e.findtext("LEDGERNAME"), e.findtext("ISDEEMEDPOSITIVE"), e.findtext("AMOUNT")) for e in lines] == [
        ("Rent", "Yes", "-100.00"),
        ("Cash", "No", "100.00"),
    ]
