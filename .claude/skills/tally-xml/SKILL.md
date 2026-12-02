---
name: tally-xml
description: TallyPrime XML request/response formats, sign conventions and quirks. Use whenever writing or debugging code that builds Tally XML requests, parses Tally responses, adds a new Tally tool, or interprets amounts/dates coming from Tally.
user-invocable: false
---

# TallyPrime XML interface

TallyPrime exposes an HTTP server (default `http://localhost:9000`) that takes an XML
`ENVELOPE` in a POST body and answers in XML. It only runs while TallyPrime is open
with a company loaded, and must be enabled in **F1 Help > Settings > Connectivity >
Client/Server configuration** ("TallyPrime acts as" = Server or Both).

In this repo, requests are built in `src/tallymcp/tally_xml.py` with ElementTree.
**Never build XML with f-strings**: company/ledger names contain `&`, quotes, etc.

## Rules that bite

| Rule | Detail |
|---|---|
| Sign convention | **Debit = negative, Credit = positive** in every `AMOUNT`, `OPENINGBALANCE`, `CLOSINGBALANCE`. Convert to `Money(amount, side)` only at the tool boundary. |
| Dates | `YYYYMMDD` in requests and responses (`20250401`). Some reports return `1-Apr-2025`; `from_tally_date` handles both. |
| Amount strings | May contain commas, `Dr`/`Cr` suffixes, or forex text (`$ 100.00 @ ₹ 83.00/$ = 8300.00`). Always use `parse_amount`. |
| Illegal chars | Tally emits `&#4;` and other control-char references that are illegal XML. `decode_response` strips them; keep that. |
| Encoding | Usually UTF-8; may be UTF-16 with BOM. `decode_response` handles both. |
| Names | Object name is in a `NAME` attribute, a `<NAME>` child, or `<NAME.LIST><NAME>`. Use `name_of`. |
| Errors | Tally returns HTTP 200 even on failure. Look for `<LINEERROR>` (raised by `parse_response`) and `<ERRORS>` counts on imports. |
| Company | `SVCURRENTCOMPANY` must match a *loaded* company exactly, otherwise Tally errors or silently uses the active one. |
| Booleans | `Yes` / `No`, not true/false. |

## Request shapes

- **Read masters / vouchers:** inline-TDL *Collection* export -> [templates/collection_export.xml](templates/collection_export.xml).
  `TYPE` is the object (`Ledger`, `Group`, `Voucher`, `StockItem`, `Company`, `CostCentre`, `Godown`, `Unit`).
  `FETCH` lists the fields; nested fields use dots (`AllLedgerEntries.Amount`).
- **Built-in report:** `TYPE=Data`, `ID=<report name>` -> [templates/report_export.xml](templates/report_export.xml).
  Reports (`Trial Balance`, `Day Book`, `Balance Sheet`, `Profit and Loss`) return flat `DSP*` tags
  (e.g. `DSPACCNAME/DSPDISPNAME`, `DSPCLDRAMTA`, `DSPCLCRAMTA`) that are harder to parse; prefer collections.
- **Date range:** `SVFROMDATE` / `SVTODATE` static variables. Custom voucher collections do not always
  honour them, so also filter client-side (`TallyClient.list_vouchers` does).
- **Create / alter:** `TALLYREQUEST=Import`, `TYPE=Data`, `ID=Vouchers` (or `All Masters`) ->
  [templates/voucher_import.xml](templates/voucher_import.xml). `ACTION="Create" | "Alter" | "Delete"`.
  For each ledger line, `ISDEEMEDPOSITIVE=Yes` for debit (negative amount), `No` for credit.
- **Import response:** `<RESPONSE><CREATED>1</CREATED>…<ERRORS>0</ERRORS></RESPONSE>`, older builds wrap
  it in `ENVELOPE/BODY/DATA/IMPORTRESULT`. `import_result` reads both.

Response examples: [templates/responses.xml](templates/responses.xml).

## Verifying

The XML shapes here are from Tally's documented integration format but this repo is
tested against `tests/fake_tally.py`, not a live Tally. When you add a request shape:
1. Add it to `tally_xml.py` and teach `FakeTally.handle` to answer it in Tally's shape.
2. Note in the PR that it needs checking against a real TallyPrime, and how.
