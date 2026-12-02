"""A small stand-in for TallyPrime's XML HTTP server, for tests and local development.

It answers the same request shapes ``tallymcp`` sends and replies in Tally's
response shapes (including its quirks: debit amounts negative, YYYYMMDD dates,
an illegal ``&#4;`` character reference, LINEERROR on failures).

Run it standalone:  uv run python tests/fake_tally.py --port 9000
"""

from __future__ import annotations

import argparse
import copy
import threading
import xml.etree.ElementTree as ET
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

COMPANY = "Demo Traders Pvt Ltd"

# name -> (group, opening balance in Tally sign convention: Dr negative)
LEDGERS: dict[str, tuple[str, Decimal]] = {
    "Capital Account": ("Capital Account", Decimal("100000")),
    "Cash": ("Cash-in-Hand", Decimal("-20000")),
    "HDFC Bank": ("Bank Accounts", Decimal("-80000")),
    "Sales": ("Sales Accounts", Decimal("0")),
    "Purchase": ("Purchase Accounts", Decimal("0")),
    "Rent": ("Indirect Expenses", Decimal("0")),
    "Sharma Traders": ("Sundry Debtors", Decimal("0")),
    "Gupta Suppliers": ("Sundry Creditors", Decimal("0")),
    "M&M Logistics": ("Sundry Creditors", Decimal("0")),
}

# (date, type, number, party, narration, [(ledger, signed amount)])
VOUCHERS: list[tuple[str, str, str, str, str, list[tuple[str, Decimal]]]] = [
    ("20250405", "Sales", "1", "Sharma Traders", "Goods sold",
     [("Sharma Traders", Decimal("-50000")), ("Sales", Decimal("50000"))]),
    ("20250410", "Purchase", "1", "Gupta Suppliers", "Stock purchase",
     [("Purchase", Decimal("-30000")), ("Gupta Suppliers", Decimal("30000"))]),
    ("20250415", "Receipt", "1", "Sharma Traders", "Part payment&#4; received",
     [("HDFC Bank", Decimal("-20000")), ("Sharma Traders", Decimal("20000"))]),
    ("20250430", "Payment", "1", "Cash", "April rent",
     [("Rent", Decimal("-15000")), ("Cash", Decimal("15000"))]),
]  # fmt: skip


class FakeTally:
    def __init__(self) -> None:
        self.ledgers = copy.deepcopy(LEDGERS)
        self.vouchers = copy.deepcopy(VOUCHERS)
        self.requests: list[str] = []
        self.lock = threading.Lock()

    # ----------------------------------------------------------------- views

    def closing(self, name: str) -> Decimal:
        bal = self.ledgers[name][1]
        for *_, entries in self.vouchers:
            bal += sum((a for lg, a in entries if lg == name), Decimal("0"))
        return bal

    # -------------------------------------------------------------- dispatch

    def handle(self, body: str) -> str:
        with self.lock:
            self.requests.append(body)
            req = ET.fromstring(body)
            kind = req.findtext("HEADER/TALLYREQUEST")
            company = req.findtext(".//SVCURRENTCOMPANY")
            if company and company != COMPANY:
                return _error(f"Could not find Company '{company}'")
            if kind == "Import":
                return self.import_voucher(req)
            obj_type = req.findtext(".//COLLECTION/TYPE")
            if obj_type == "Company":
                return _collection(f'<COMPANY NAME="{_esc(COMPANY)}"><NAME>{_esc(COMPANY)}</NAME></COMPANY>')
            if obj_type == "Ledger":
                return _collection("".join(self.ledger_xml(n) for n in self.ledgers))
            if obj_type == "Voucher":
                lo = req.findtext(".//SVFROMDATE") or "00000000"
                hi = req.findtext(".//SVTODATE") or "99999999"
                return _collection("".join(self.voucher_xml(v) for v in self.vouchers if lo <= v[0] <= hi))
            return _error(f"Unknown request type {obj_type!r}")

    def ledger_xml(self, name: str) -> str:
        group, opening = self.ledgers[name]
        return (
            f'<LEDGER NAME="{_esc(name)}" RESERVEDNAME="">'
            f'<PARENT TYPE="String">{_esc(group)}</PARENT>'
            f'<OPENINGBALANCE TYPE="Amount">{opening:.2f}</OPENINGBALANCE>'
            f'<CLOSINGBALANCE TYPE="Amount">{self.closing(name):.2f}</CLOSINGBALANCE>'
            "</LEDGER>"
        )

    @staticmethod
    def voucher_xml(v) -> str:
        d, vtype, num, party, narration, entries = v
        lines = "".join(
            f"<ALLLEDGERENTRIES.LIST><LEDGERNAME>{_esc(lg)}</LEDGERNAME>"
            f'<AMOUNT TYPE="Amount">{a:.2f}</AMOUNT></ALLLEDGERENTRIES.LIST>'
            for lg, a in entries
        )
        party_amt = next((a for lg, a in entries if lg == party), entries[0][1])
        return (
            f'<VOUCHER REMOTEID="" VCHTYPE="{_esc(vtype)}">'
            f'<DATE TYPE="Date">{d}</DATE><VOUCHERTYPENAME>{_esc(vtype)}</VOUCHERTYPENAME>'
            f"<VOUCHERNUMBER>{_esc(num)}</VOUCHERNUMBER><PARTYLEDGERNAME>{_esc(party)}</PARTYLEDGERNAME>"
            # narration is deliberately not escaped so a raw "&#4;" reaches the client, as real Tally does
            f'<NARRATION>{narration}</NARRATION><AMOUNT TYPE="Amount">{party_amt:.2f}</AMOUNT>'
            f"{lines}</VOUCHER>"
        )

    def import_voucher(self, req: ET.Element) -> str:
        v = req.find(".//VOUCHER")
        if v is None:
            return _import_result(errors=1, line_error="No VOUCHER in request")
        entries = [
            (le.findtext("LEDGERNAME") or "", Decimal(le.findtext("AMOUNT") or "0"))
            for le in v.findall("ALLLEDGERENTRIES.LIST")
        ]
        for lg, _ in entries:
            if lg not in self.ledgers:
                return _import_result(errors=1, line_error=f"Ledger '{lg}' does not exist!")
        if sum(a for _, a in entries) != 0:
            return _import_result(errors=1, line_error="Voucher totals do not match!")
        vtype = v.findtext("VOUCHERTYPENAME") or v.get("VCHTYPE", "")
        num = v.findtext("VOUCHERNUMBER") or str(1 + sum(1 for x in self.vouchers if x[1] == vtype))
        self.vouchers.append(
            (v.findtext("DATE") or "", vtype, num, entries[0][0], v.findtext("NARRATION") or "", entries)
        )
        return _import_result(created=1)


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace('"', "&quot;")


def _collection(inner: str) -> str:
    return (
        "<ENVELOPE><HEADER><VERSION>1</VERSION><STATUS>1</STATUS></HEADER>"
        f"<BODY><DESC></DESC><DATA><COLLECTION>{inner}</COLLECTION></DATA></BODY></ENVELOPE>"
    )


def _error(msg: str) -> str:
    return f"<RESPONSE><LINEERROR>{_esc(msg)}</LINEERROR></RESPONSE>"


def _import_result(created: int = 0, errors: int = 0, line_error: str = "") -> str:
    le = f"<LINEERROR>{_esc(line_error)}</LINEERROR>" if line_error else ""
    return (
        f"<RESPONSE>{le}<CREATED>{created}</CREATED><ALTERED>0</ALTERED><DELETED>0</DELETED>"
        f"<LASTVCHID>0</LASTVCHID><LASTMID>0</LASTMID><COMBINED>0</COMBINED><IGNORED>0</IGNORED>"
        f"<ERRORS>{errors}</ERRORS><CANCELLED>0</CANCELLED></RESPONSE>"
    )


def make_server(fake: FakeTally, host: str = "127.0.0.1", port: int = 0) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            body = self.rfile.read(int(self.headers.get("Content-Length", 0))).decode("utf-8")
            out = fake.handle(body).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/xml; charset=utf-8")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def log_message(self, *args) -> None:
            pass

    return ThreadingHTTPServer((host, port), Handler)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=9000)
    args = ap.parse_args()
    srv = make_server(FakeTally(), args.host, args.port)
    print(f"Fake Tally ({COMPANY}) listening on http://{args.host}:{args.port}")
    srv.serve_forever()
