"""TallyPrime MCP server.

Read tools are always available. ``tally_create_voucher`` previews by default and
only writes when both the operator (TALLY_ALLOW_WRITES=1) and the caller
(dry_run=false) allow it.
"""

from __future__ import annotations

import logging
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from . import tally_xml as tx
from .client import Settings, TallyClient, TallyError

READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=True)
WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=True)

Company = Annotated[
    str | None,
    Field(description="Company name exactly as in Tally. Omit to use TALLY_COMPANY or the open company."),
]
Limit = Annotated[int, Field(ge=1, le=500, description="Maximum rows to return.")]
Offset = Annotated[int, Field(ge=0, description="Rows to skip, for paging. Use next_offset from the last call.")]


# --------------------------------------------------------------------------- #
# Output models
# --------------------------------------------------------------------------- #


class Money(BaseModel):
    amount: float = Field(description="Absolute value.")
    side: Literal["Dr", "Cr", ""] = Field(description="Debit or credit; empty when zero.")

    @classmethod
    def of(cls, signed: Decimal) -> Money:
        # Tally convention: debit negative, credit positive.
        side = "" if signed == 0 else ("Dr" if signed < 0 else "Cr")
        return cls(amount=float(abs(signed).quantize(Decimal("0.01"))), side=side)


class LedgerOut(BaseModel):
    name: str
    group: str
    opening_balance: Money
    closing_balance: Money


class LedgerPage(BaseModel):
    company: str | None
    total: int
    ledgers: list[LedgerOut]
    has_more: bool
    next_offset: int | None


class TrialBalanceRow(BaseModel):
    ledger: str
    group: str
    debit: float
    credit: float


class TrialBalance(BaseModel):
    company: str | None
    rows: list[TrialBalanceRow]
    total_debit: float
    total_credit: float
    difference: float = Field(description="total_debit - total_credit. Non-zero means books do not tally.")


class EntryOut(BaseModel):
    ledger: str
    amount: Money


class VoucherOut(BaseModel):
    date: date | None
    voucher_type: str
    voucher_number: str
    party: str
    narration: str
    entries: list[EntryOut]


class VoucherPage(BaseModel):
    company: str | None
    from_date: date
    to_date: date
    total: int
    vouchers: list[VoucherOut]
    has_more: bool
    next_offset: int | None


class EntryIn(BaseModel):
    ledger: str = Field(description="Ledger name exactly as in Tally.")
    amount: float = Field(gt=0, description="Positive amount.")
    side: Literal["Dr", "Cr"]


class VoucherResult(BaseModel):
    dry_run: bool
    request_xml: str = Field(description="The XML sent (or that would be sent) to Tally.")
    created: int = 0
    message: str


# --------------------------------------------------------------------------- #
# Server
# --------------------------------------------------------------------------- #


def _page(total: int, offset: int, limit: int) -> tuple[bool, int | None]:
    more = offset + limit < total
    return more, (offset + limit if more else None)


def create_server(settings: Settings | None = None, client: TallyClient | None = None) -> MCPServer:
    settings = settings or Settings.from_env()
    tally = client or TallyClient(settings)
    mcp = MCPServer(
        "tally_mcp",
        instructions=(
            "Read and (optionally) post accounting data in TallyPrime. Amounts are shown with a Dr/Cr side. "
            "Ledger and company names must match Tally exactly: call tally_list_ledgers to find them. "
            "tally_create_voucher always previews first; only set dry_run=false after the user confirms."
        ),
    )

    async def call(coro):
        try:
            return await coro
        except TallyError as e:
            raise ToolError(str(e)) from e

    @mcp.tool(name="tally_list_companies", annotations=READ_ONLY)
    async def list_companies() -> list[str]:
        """List the companies currently loaded in TallyPrime."""
        return await call(tally.list_companies())

    @mcp.tool(name="tally_list_ledgers", annotations=READ_ONLY)
    async def list_ledgers(
        company: Company = None,
        search: Annotated[str | None, Field(description="Case-insensitive text to match in the ledger name.")] = None,
        group: Annotated[
            str | None, Field(description="Only ledgers directly under this group, e.g. 'Sundry Debtors'.")
        ] = None,
        limit: Limit = 100,
        offset: Offset = 0,
    ) -> LedgerPage:
        """List ledgers with their group and opening/closing balances."""
        ledgers = await call(tally.list_ledgers(company))
        if search:
            ledgers = [lg for lg in ledgers if search.lower() in lg.name.lower()]
        if group:
            ledgers = [lg for lg in ledgers if lg.parent.lower() == group.lower()]
        ledgers.sort(key=lambda lg: lg.name.lower())
        more, nxt = _page(len(ledgers), offset, limit)
        return LedgerPage(
            company=company or settings.company,
            total=len(ledgers),
            ledgers=[
                LedgerOut(
                    name=lg.name,
                    group=lg.parent,
                    opening_balance=Money.of(lg.opening_balance),
                    closing_balance=Money.of(lg.closing_balance),
                )
                for lg in ledgers[offset : offset + limit]
            ],
            has_more=more,
            next_offset=nxt,
        )

    @mcp.tool(name="tally_trial_balance", annotations=READ_ONLY)
    async def trial_balance(
        company: Company = None,
        include_zero: Annotated[bool, Field(description="Include ledgers with a zero closing balance.")] = False,
    ) -> TrialBalance:
        """Closing trial balance: every ledger's closing balance split into debit and credit columns."""
        ledgers = await call(tally.list_ledgers(company))
        rows = [
            TrialBalanceRow(
                ledger=lg.name,
                group=lg.parent,
                debit=float(-lg.closing_balance) if lg.closing_balance < 0 else 0.0,
                credit=float(lg.closing_balance) if lg.closing_balance > 0 else 0.0,
            )
            for lg in sorted(ledgers, key=lambda lg: (lg.parent.lower(), lg.name.lower()))
            if include_zero or lg.closing_balance != 0
        ]
        dr = round(sum(r.debit for r in rows), 2)
        cr = round(sum(r.credit for r in rows), 2)
        return TrialBalance(
            company=company or settings.company,
            rows=rows,
            total_debit=dr,
            total_credit=cr,
            difference=round(dr - cr, 2),
        )

    @mcp.tool(name="tally_list_vouchers", annotations=READ_ONLY)
    async def list_vouchers(
        from_date: Annotated[date, Field(description="Start date, YYYY-MM-DD (inclusive).")],
        to_date: Annotated[date, Field(description="End date, YYYY-MM-DD (inclusive).")],
        company: Company = None,
        voucher_type: Annotated[
            str | None, Field(description="Only this voucher type, e.g. 'Sales', 'Payment'.")
        ] = None,
        ledger: Annotated[str | None, Field(description="Only vouchers that touch this ledger.")] = None,
        limit: Limit = 50,
        offset: Offset = 0,
    ) -> VoucherPage:
        """List vouchers (transactions) in a date range, oldest first, with their ledger entries."""
        if to_date < from_date:
            raise ToolError("to_date is before from_date.")
        vouchers = await call(tally.list_vouchers(from_date, to_date, company))
        if voucher_type:
            vouchers = [v for v in vouchers if v.voucher_type.lower() == voucher_type.lower()]
        if ledger:
            want = ledger.lower()
            vouchers = [
                v for v in vouchers if v.party.lower() == want or any(e.ledger.lower() == want for e in v.entries)
            ]
        more, nxt = _page(len(vouchers), offset, limit)
        return VoucherPage(
            company=company or settings.company,
            from_date=from_date,
            to_date=to_date,
            total=len(vouchers),
            vouchers=[
                VoucherOut(
                    date=v.date,
                    voucher_type=v.voucher_type,
                    voucher_number=v.voucher_number,
                    party=v.party,
                    narration=v.narration,
                    entries=[EntryOut(ledger=e.ledger, amount=Money.of(e.amount)) for e in v.entries],
                )
                for v in vouchers[offset : offset + limit]
            ],
            has_more=more,
            next_offset=nxt,
        )

    @mcp.tool(name="tally_create_voucher", annotations=WRITE)
    async def create_voucher(
        voucher_type: Annotated[str, Field(description="Voucher type, e.g. 'Payment', 'Receipt', 'Journal'.")],
        voucher_date: Annotated[date, Field(description="Voucher date, YYYY-MM-DD.")],
        entries: Annotated[
            list[EntryIn],
            Field(min_length=2, description="Ledger lines. Total Dr must equal total Cr."),
        ],
        narration: str | None = None,
        voucher_number: str | None = None,
        company: Company = None,
        dry_run: Annotated[
            bool,
            Field(description="True (default) only previews the XML. Set false to post, after the user confirms."),
        ] = True,
    ) -> VoucherResult:
        """Create a voucher in Tally. Previews by default; posting needs dry_run=false and TALLY_ALLOW_WRITES=1."""
        signed = [(e.ledger, -Decimal(str(e.amount)) if e.side == "Dr" else Decimal(str(e.amount))) for e in entries]
        dr = -sum(a for _, a in signed if a < 0)
        cr = sum(a for _, a in signed if a > 0)
        if dr != cr:
            raise ToolError(f"Voucher does not balance: Dr {dr} vs Cr {cr}.")
        body = tx.voucher_import_request(
            company or settings.company, voucher_type, voucher_date, signed, narration, voucher_number
        )
        xml = body.decode("utf-8")
        if dry_run:
            note = "" if settings.allow_writes else " Note: writes are disabled on this server (TALLY_ALLOW_WRITES)."
            return VoucherResult(dry_run=True, request_xml=xml, message="Preview only; nothing was posted." + note)
        result = await call(tally.create_voucher(body))
        return VoucherResult(
            dry_run=False, request_xml=xml, created=result["created"], message="Voucher created in Tally."
        )

    return mcp


def main() -> None:
    logging.getLogger("httpx").setLevel(logging.WARNING)
    create_server().run()
