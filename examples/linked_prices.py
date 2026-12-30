"""Run on a blank worksheet with linked Stocks cells in Quotes!A1 (AAPL) and Quotes!A2 (MSFT)."""

import findatrix as fd
import xlwings as xw
from xlwings import script


@script
async def linked_prices(book: xw.BookAsync):
    output = book.sheets.active
    excel = fd.ExcelProvider(book, stock_cells={"AAPL": ("Quotes", "A1"), "MSFT": ("Quotes", "A2")})
    client = fd.AsyncClient(provider="excel", providers={"excel": excel})

    apple_price = await client.price("AAPL")
    watchlist = await client.price("AAPL, MSFT")

    output["D1"].value = "Excel AAPL"
    output["D2"].value = apple_price
    output["D5"].value = "Excel watchlist"
    output["D6"].value = watchlist
    await book.flush()
