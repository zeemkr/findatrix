"""Write Excel and Yahoo quotes to a blank worksheet."""

import findatrix as fd
import xlwings as xw
from xlwings import script


@script
async def latest_prices(book: xw.BookAsync):
    output = book.sheets.active
    client = fd.AsyncClient(provider="excel")
    client.providers["excel"].book = book

    apple_price = await client.price("AAPL")
    watchlist = await client.price(["AAPL", "MSFT"])
    client.provider = "yahoo"
    yahoo_watchlist = await client.price("AAPL, MSFT")

    output["A1"].value = "Excel AAPL"
    output["A2"].value = apple_price
    output["A5"].value = "Excel watchlist"
    output["A6"].value = watchlist
    output["D5"].value = "Yahoo watchlist"
    output["D6"].value = yahoo_watchlist
    await book.flush()
