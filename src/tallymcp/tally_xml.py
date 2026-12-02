"""Build TallyPrime XML requests and parse its responses.

Requests are built with ElementTree, never string formatting, so company and
ledger names containing ``&``, ``<`` or quotes are always escaped correctly.

Tally conventions worth knowing (see .claude/skills/tally-xml/SKILL.md):
- Dates are ``YYYYMMDD``.
- In XML, debit amounts are NEGATIVE and credit amounts are POSITIVE.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from collections.abc import Iterable
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from defusedxml.ElementTree import fromstring as safe_fromstring

# Tally sometimes emits character references for control characters
# (e.g. "&#4;") which are illegal in XML 1.0 and break every parser.
_BAD_CHAR_REF = re.compile(r"&#(?:x0*(?:[0-8bBcCeEfF]|1[0-9a-fA-F])|0*(?:[0-8]|1[124-9]|2[0-9]|3[01]));")
_BAD_RAW_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_XML_DECL = re.compile(r"^\s*<\?xml[^>]*\?>")


class TallyXMLError(Exception):
    """Tally answered, but the answer was an error or could not be parsed."""


# --------------------------------------------------------------------------- #
# Values
# --------------------------------------------------------------------------- #


def to_tally_date(d: date) -> str:
    return d.strftime("%Y%m%d")


def from_tally_date(s: str | None) -> date | None:
    s = (s or "").strip()
    if not s:
        return None
    for fmt in ("%Y%m%d", "%d-%b-%Y", "%d-%b-%y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def parse_amount(s: str | None) -> Decimal:
    """Parse a Tally amount. Handles ``"-1,234.50"``, ``"1234.50 Dr"`` and blanks.

    Returns the Tally sign convention: debit negative, credit positive.
    """
    s = (s or "").strip()
    if not s:
        return Decimal("0")
    sign = 1
    if s.endswith(" Dr"):
        sign, s = -1, s[:-3]
    elif s.endswith(" Cr"):
        s = s[:-3]
    # Forex amounts look like "$ 100.00 @ ₹ 83.00/$ = 8300.00"; take the base value.
    if "=" in s:
        s = s.rsplit("=", 1)[1]
    s = re.sub(r"[^0-9.\-]", "", s)
    try:
        return Decimal(s) * sign if s else Decimal("0")
    except InvalidOperation:
        return Decimal("0")


# --------------------------------------------------------------------------- #
# Requests
# --------------------------------------------------------------------------- #


def _envelope(request: str, req_type: str, req_id: str) -> tuple[ET.Element, ET.Element]:
    env = ET.Element("ENVELOPE")
    header = ET.SubElement(env, "HEADER")
    ET.SubElement(header, "VERSION").text = "1"
    ET.SubElement(header, "TALLYREQUEST").text = request
    ET.SubElement(header, "TYPE").text = req_type
    ET.SubElement(header, "ID").text = req_id
    body = ET.SubElement(env, "BODY")
    return env, body


def _static_vars(desc: ET.Element, company: str | None, extra: dict[str, str] | None = None) -> None:
    sv = ET.SubElement(desc, "STATICVARIABLES")
    ET.SubElement(sv, "SVEXPORTFORMAT").text = "$$SysName:XML"
    if company:
        ET.SubElement(sv, "SVCURRENTCOMPANY").text = company
    for k, v in (extra or {}).items():
        ET.SubElement(sv, k).text = v


def collection_request(
    name: str,
    object_type: str,
    fetch: Iterable[str],
    company: str | None = None,
    static_vars: dict[str, str] | None = None,
    child_of: str | None = None,
) -> bytes:
    """An inline-TDL collection export: the most reliable way to read Tally masters/vouchers."""
    env, body = _envelope("Export", "Collection", name)
    desc = ET.SubElement(body, "DESC")
    _static_vars(desc, company, static_vars)
    tdl = ET.SubElement(desc, "TDL")
    msg = ET.SubElement(tdl, "TDLMESSAGE")
    coll = ET.SubElement(msg, "COLLECTION", NAME=name, ISMODIFY="No")
    ET.SubElement(coll, "TYPE").text = object_type
    if child_of:
        ET.SubElement(coll, "CHILDOF").text = child_of
    ET.SubElement(coll, "FETCH").text = ", ".join(fetch)
    return _serialize(env)


def companies_request() -> bytes:
    return collection_request("TallyMCPCompanies", "Company", ["Name", "StartingFrom", "BooksFrom"])


def ledgers_request(company: str | None) -> bytes:
    return collection_request(
        "TallyMCPLedgers",
        "Ledger",
        ["Name", "Parent", "OpeningBalance", "ClosingBalance"],
        company=company,
    )


def vouchers_request(company: str | None, from_date: date, to_date: date) -> bytes:
    return collection_request(
        "TallyMCPVouchers",
        "Voucher",
        [
            "Date",
            "VoucherTypeName",
            "VoucherNumber",
            "PartyLedgerName",
            "Narration",
            "Amount",
            "AllLedgerEntries.LedgerName",
            "AllLedgerEntries.Amount",
        ],
        company=company,
        static_vars={"SVFROMDATE": to_tally_date(from_date), "SVTODATE": to_tally_date(to_date)},
    )


def voucher_import_request(
    company: str | None,
    voucher_type: str,
    voucher_date: date,
    entries: Iterable[tuple[str, Decimal]],
    narration: str | None = None,
    voucher_number: str | None = None,
) -> bytes:
    """Build a voucher import. ``entries`` are (ledger, signed amount) in Tally convention
    (debit negative, credit positive)."""
    env, body = _envelope("Import", "Data", "Vouchers")
    desc = ET.SubElement(body, "DESC")
    sv = ET.SubElement(desc, "STATICVARIABLES")
    if company:
        ET.SubElement(sv, "SVCURRENTCOMPANY").text = company
    data = ET.SubElement(body, "DATA")
    msg = ET.SubElement(data, "TALLYMESSAGE")
    v = ET.SubElement(msg, "VOUCHER", VCHTYPE=voucher_type, ACTION="Create")
    ET.SubElement(v, "DATE").text = to_tally_date(voucher_date)
    ET.SubElement(v, "VOUCHERTYPENAME").text = voucher_type
    if voucher_number:
        ET.SubElement(v, "VOUCHERNUMBER").text = voucher_number
    if narration:
        ET.SubElement(v, "NARRATION").text = narration
    for ledger, amount in entries:
        le = ET.SubElement(v, "ALLLEDGERENTRIES.LIST")
        ET.SubElement(le, "LEDGERNAME").text = ledger
        ET.SubElement(le, "ISDEEMEDPOSITIVE").text = "Yes" if amount < 0 else "No"
        ET.SubElement(le, "AMOUNT").text = f"{amount:.2f}"
    return _serialize(env)


def _serialize(env: ET.Element) -> bytes:
    return ET.tostring(env, encoding="utf-8", xml_declaration=False)


# --------------------------------------------------------------------------- #
# Responses
# --------------------------------------------------------------------------- #


def decode_response(raw: bytes) -> str:
    text = raw.decode("utf-16") if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else raw.decode("utf-8", errors="replace")
    text = _XML_DECL.sub("", text, count=1)
    text = _BAD_CHAR_REF.sub("", text)
    return _BAD_RAW_CHARS.sub("", text)


def parse_response(raw: bytes) -> ET.Element:
    text = decode_response(raw).strip()
    if not text:
        raise TallyXMLError("Tally returned an empty response. Is a company open in TallyPrime?")
    try:
        root = safe_fromstring(text)
    except ET.ParseError as e:
        raise TallyXMLError(f"Could not parse Tally's response as XML: {e}") from e
    errors = [e.text.strip() for e in root.iter("LINEERROR") if e.text and e.text.strip()]
    if errors:
        raise TallyXMLError("Tally reported: " + "; ".join(errors))
    return root


def name_of(el: ET.Element) -> str:
    """Tally puts an object's name in a NAME attribute, a NAME child, or NAME.LIST/NAME."""
    return (el.get("NAME") or el.findtext("NAME") or el.findtext("NAME.LIST/NAME") or "").strip()


def text_of(el: ET.Element, tag: str) -> str:
    return (el.findtext(tag) or "").strip()


def import_result(root: ET.Element) -> dict[str, int]:
    """Counts from an import response (works for both RESPONSE and IMPORTRESULT shapes)."""
    out = {}
    for key in ("CREATED", "ALTERED", "DELETED", "IGNORED", "ERRORS", "CANCELLED"):
        el = next(root.iter(key), None)
        out[key.lower()] = int(el.text) if el is not None and (el.text or "").strip().isdigit() else 0
    return out
