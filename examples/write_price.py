"""Export latest quotes from Excel and Yahoo to a blank worksheet."""

from datetime import datetime, timezone

import findatrix as fd
import xlwings as xw
from xlwings import script


@script
async def write_price(book: xw.BookAsync):
    sheet = book.sheets.active
    client = fd.Client(provider="excel")
    client.providers["excel"].book = book
    excel_quote = await client.price("AAPL")
    yahoo_quote = await client.price("AAPL", provider="yahoo")
    excel_watchlist = await client.price("AAPL, MSFT")
    yahoo_watchlist = await client.price("AAPL, MSFT", provider="yahoo")

    retrieved_on = datetime.now(timezone.utc).date()

    sheet["A1"].value = "Excel AAPL"
    await client.write_price(
        excel_quote, target=sheet["A2"], retrieved_on=retrieved_on
    )
    sheet["E1"].value = "Yahoo AAPL"
    await client.write_price(
        yahoo_quote, target=sheet["E2"], retrieved_on=retrieved_on
    )

    sheet["A5"].value = "Excel watchlist"
    await client.write_price(excel_watchlist, target=sheet["A6"], retrieved_on=retrieved_on)
    sheet["E5"].value = "Yahoo watchlist"
    await client.write_price(yahoo_watchlist, target=sheet["E6"], retrieved_on=retrieved_on)
