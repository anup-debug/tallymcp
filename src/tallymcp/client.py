"""Async client for TallyPrime's XML-over-HTTP interface."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

import httpx

from . import tally_xml as tx


class TallyError(Exception):
    """Any failure talking to Tally. Messages are written for an LLM to act on."""


@dataclass(frozen=True)
class Settings:
    url: str = "http://localhost:9000"
    company: str | None = None
    allow_writes: bool = False
    timeout: float = 30.0

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            url=os.environ.get("TALLY_URL", cls.url).rstrip("/"),
            company=os.environ.get("TALLY_COMPANY") or None,
            allow_writes=os.environ.get("TALLY_ALLOW_WRITES", "").lower() in {"1", "true", "yes"},
            timeout=float(os.environ.get("TALLY_TIMEOUT", cls.timeout)),
        )


@dataclass
class Ledger:
    name: str
    parent: str
    opening_balance: Decimal
    closing_balance: Decimal


@dataclass
class LedgerEntry:
    ledger: str
    amount: Decimal


@dataclass
class Voucher:
    date: date | None
    voucher_type: str
    voucher_number: str
    party: str
    narration: str
    amount: Decimal
    entries: list[LedgerEntry]


class TallyClient:
    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None):
        self.settings = settings
        self._transport = transport

    def _company(self, company: str | None) -> str | None:
        return company or self.settings.company

    async def post(self, body: bytes) -> tx.ET.Element:
        try:
            async with httpx.AsyncClient(timeout=self.settings.timeout, transport=self._transport) as http:
                r = await http.post(
                    self.settings.url,
                    content=body,
                    headers={"Content-Type": "text/xml; charset=utf-8"},
                )
        except httpx.ConnectError as e:
            raise TallyError(
                f"Could not connect to Tally at {self.settings.url}. Check that TallyPrime is running "
                "on that machine, a company is open, and the HTTP server is on "
                "(F1 Help > Settings > Connectivity > Client/Server configuration: "
                "'TallyPrime acts as' = Server or Both, port 9000)."
            ) from e
        except httpx.TimeoutException as e:
            raise TallyError(
                f"Tally at {self.settings.url} did not answer within {self.settings.timeout}s. "
                "It may be busy or showing a dialog; try a shorter date range."
            ) from e
        if r.status_code != 200:
            raise TallyError(f"Tally returned HTTP {r.status_code}.")
        try:
            return tx.parse_response(r.content)
        except tx.TallyXMLError as e:
            raise TallyError(str(e)) from e

    # ------------------------------------------------------------------ reads

    async def list_companies(self) -> list[str]:
        root = await self.post(tx.companies_request())
        return sorted({n for c in root.iter("COMPANY") if (n := tx.name_of(c))})

    async def list_ledgers(self, company: str | None = None) -> list[Ledger]:
        root = await self.post(tx.ledgers_request(self._company(company)))
        return [
            Ledger(
                name=tx.name_of(el),
                parent=tx.text_of(el, "PARENT"),
                opening_balance=tx.parse_amount(el.findtext("OPENINGBALANCE")),
                closing_balance=tx.parse_amount(el.findtext("CLOSINGBALANCE")),
            )
            for el in root.iter("LEDGER")
            if tx.name_of(el)
        ]

    async def list_vouchers(self, from_date: date, to_date: date, company: str | None = None) -> list[Voucher]:
        root = await self.post(tx.vouchers_request(self._company(company), from_date, to_date))
        out = []
        for el in root.iter("VOUCHER"):
            vdate = tx.from_tally_date(el.findtext("DATE"))
            # Tally may ignore SVFROMDATE/SVTODATE for custom collections; filter here too.
            if vdate and not (from_date <= vdate <= to_date):
                continue
            entries = [
                LedgerEntry(tx.text_of(le, "LEDGERNAME"), tx.parse_amount(le.findtext("AMOUNT")))
                for le in el.iter("ALLLEDGERENTRIES.LIST")
            ]
            out.append(
                Voucher(
                    date=vdate,
                    voucher_type=tx.text_of(el, "VOUCHERTYPENAME") or el.get("VCHTYPE", ""),
                    voucher_number=tx.text_of(el, "VOUCHERNUMBER"),
                    party=tx.text_of(el, "PARTYLEDGERNAME"),
                    narration=tx.text_of(el, "NARRATION"),
                    amount=tx.parse_amount(el.findtext("AMOUNT")),
                    entries=entries,
                )
            )
        out.sort(key=lambda v: (v.date or date.min, v.voucher_number))
        return out

    # ----------------------------------------------------------------- writes

    async def create_voucher(self, body: bytes) -> dict[str, int]:
        if not self.settings.allow_writes:
            raise TallyError(
                "Writing to Tally is disabled. The server operator must set TALLY_ALLOW_WRITES=1 to allow it."
            )
        result = tx.import_result(await self.post(body))
        if result["errors"] or not result["created"]:
            raise TallyError(f"Tally did not create the voucher: {result}")
        return result
