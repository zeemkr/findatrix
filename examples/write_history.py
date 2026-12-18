"""Export price history from Excel and Yahoo to a blank worksheet."""

import findatrix as fd
import xlwings as xw
from xlwings import script


@script
async def write_history(book: xw.BookAsync):
    sheet = book.sheets.active
    client = fd.Client(book, provider="excel")
    dates = {"start": "2024-01-01", "end": "2024-02-01"}

    excel_history = await client.history("AAPL, MSFT", **dates)
    yahoo_history = await client.history("AAPL, MSFT", **dates, provider="yahoo")

    sheet["A1"].value = "Excel"
    sheet["J1"].value = "Yahoo"
    await client.write_history(excel_history, target=sheet["A2"])
    await client.write_history(yahoo_history, target=sheet["J2"])
