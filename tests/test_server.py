from mcp import Client

from tallymcp.client import Settings, TallyClient
from tallymcp.server import create_server


async def call(server, name, **args):
    """Call a tool through a real in-memory MCP client, as Claude would."""
    async with Client(server) as client:
        return await client.call_tool(name, args)


def data(result):
    assert not result.is_error, result.content
    return result.structured_content


async def test_tools_have_safety_annotations(server):
    async with Client(server) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
    for name, tool in tools.items():
        assert tool.annotations is not None, name
        assert tool.annotations.read_only_hint is (name != "tally_create_voucher"), name


async def test_list_companies(server):
    assert data(await call(server, "tally_list_companies"))["result"] == ["Demo Traders Pvt Ltd"]


async def test_list_ledgers_paging_and_filters(server):
    page = data(await call(server, "tally_list_ledgers", limit=3))
    assert page["total"] == 9 and len(page["ledgers"]) == 3 and page["next_offset"] == 3
    creditors = data(await call(server, "tally_list_ledgers", group="sundry creditors"))
    assert {lg["name"] for lg in creditors["ledgers"]} == {"Gupta Suppliers", "M&M Logistics"}
    cash = data(await call(server, "tally_list_ledgers", search="cash"))["ledgers"][0]
    assert cash["closing_balance"] == {"amount": 5000.0, "side": "Dr"}


async def test_trial_balance_tallies(server):
    tb = data(await call(server, "tally_trial_balance"))
    assert tb["difference"] == 0
    assert tb["total_debit"] == tb["total_credit"] == 180000.0
    assert "M&M Logistics" not in {r["ledger"] for r in tb["rows"]}


async def test_list_vouchers_filters(server):
    page = data(await call(server, "tally_list_vouchers", from_date="2025-04-01", to_date="2025-04-20"))
    assert [v["voucher_type"] for v in page["vouchers"]] == ["Sales", "Purchase", "Receipt"]
    assert page["vouchers"][2]["narration"] == "Part payment received"
    sharma = data(
        await call(server, "tally_list_vouchers", from_date="2025-04-01", to_date="2025-04-30", ledger="Sharma Traders")
    )
    assert sharma["total"] == 2


async def test_bad_date_range(server):
    r = await call(server, "tally_list_vouchers", from_date="2025-05-01", to_date="2025-04-01")
    assert r.is_error


async def test_unknown_company_is_actionable(server):
    r = await call(server, "tally_list_ledgers", company="Nope Ltd")
    assert r.is_error and "Could not find Company" in r.content[0].text


async def test_create_voucher_dry_run_does_not_post(server, fake):
    entries = [{"ledger": "Rent", "amount": 1000, "side": "Dr"}, {"ledger": "Cash", "amount": 1000, "side": "Cr"}]
    r = data(
        await call(server, "tally_create_voucher", voucher_type="Payment", voucher_date="2025-05-01", entries=entries)
    )
    assert r["dry_run"] and "<AMOUNT>-1000.00</AMOUNT>" in r["request_xml"]
    assert not any("<TALLYREQUEST>Import" in q for q in fake.requests)


async def test_create_voucher_posts(server, fake):
    entries = [{"ledger": "Rent", "amount": 1000, "side": "Dr"}, {"ledger": "Cash", "amount": 1000, "side": "Cr"}]
    r = data(
        await call(
            server,
            "tally_create_voucher",
            voucher_type="Payment",
            voucher_date="2025-05-01",
            entries=entries,
            narration="May rent",
            dry_run=False,
        )
    )
    assert r["created"] == 1
    page = data(await call(server, "tally_list_vouchers", from_date="2025-05-01", to_date="2025-05-31"))
    assert page["vouchers"][0]["narration"] == "May rent"


async def test_create_voucher_must_balance(server):
    entries = [{"ledger": "Rent", "amount": 1000, "side": "Dr"}, {"ledger": "Cash", "amount": 999, "side": "Cr"}]
    r = await call(
        server,
        "tally_create_voucher",
        voucher_type="Payment",
        voucher_date="2025-05-01",
        entries=entries,
        dry_run=False,
    )
    assert r.is_error and "does not balance" in r.content[0].text


async def test_create_voucher_unknown_ledger(server):
    entries = [{"ledger": "Ghost", "amount": 10, "side": "Dr"}, {"ledger": "Cash", "amount": 10, "side": "Cr"}]
    r = await call(
        server,
        "tally_create_voucher",
        voucher_type="Payment",
        voucher_date="2025-05-01",
        entries=entries,
        dry_run=False,
    )
    assert r.is_error and "does not exist" in r.content[0].text


async def test_writes_disabled_by_default(fake):
    server = create_server(Settings(url=fake.url))
    entries = [{"ledger": "Rent", "amount": 10, "side": "Dr"}, {"ledger": "Cash", "amount": 10, "side": "Cr"}]
    r = await call(
        server,
        "tally_create_voucher",
        voucher_type="Payment",
        voucher_date="2025-05-01",
        entries=entries,
        dry_run=False,
    )
    assert r.is_error and "TALLY_ALLOW_WRITES" in r.content[0].text
    assert not any("<TALLYREQUEST>Import" in q for q in fake.requests)


async def test_connection_refused_is_actionable():
    server = create_server(Settings(url="http://127.0.0.1:1"), client=TallyClient(Settings(url="http://127.0.0.1:1")))
    r = await call(server, "tally_list_companies")
    assert r.is_error and "Could not connect to Tally" in r.content[0].text
