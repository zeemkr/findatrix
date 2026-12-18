"""Write Yahoo income, balance sheet, and cash flow data to a blank worksheet."""

import findatrix as fd
import xlwings as xw
from xlwings import script


@script
async def financial_statements(book: xw.BookAsync):
    output = book.sheets.active
    client = fd.Client(book)

    income = await client.financials("AAPL", provider="yahoo")
    balance_sheet = await client.financials(
        "AAPL", statement="balance_sheet", frequency="quarterly", provider="yahoo"
    )
    cash_flows = {
        symbol: await client.financials(symbol, statement="cash_flow", provider="yahoo")
        for symbol in ("AAPL", "MSFT")
    }

    row = 1
    for title, data in (
        ("AAPL annual income", income),
        ("AAPL quarterly balance sheet", balance_sheet),
        ("AAPL annual cash flow", cash_flows["AAPL"]),
        ("MSFT annual cash flow", cash_flows["MSFT"]),
    ):
        output[f"A{row}"].value = title
        target = output[f"A{row + 1}"]
        if data.empty:
            target.value = "No observations returned"
            row += 3
        else:
            await client.write_financials(data, target=target)
            row += len(data.columns) + 3

    await book.flush()
