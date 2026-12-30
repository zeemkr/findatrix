"""Write successful closing prices and any symbol failures to a blank worksheet."""

import findatrix as fd
import xlwings as xw
from xlwings import script


@script
async def history_collect_errors(book: xw.BookAsync):
    output = book.sheets.active
    client = fd.AsyncClient(provider="excel")
    client.providers["excel"].book = book
    dates = {"start": "2024-01-01", "end": "2024-02-01"}

    history, errors = await client.history("AAPL, MSFT", **dates, on_error="collect")

    output["A1"].value = "Successful closes"
    if len(history.columns):
        output["A2"].value = history["Close"]
    else:
        output["A2"].value = "No symbols returned data"
    output["E1"].value = [["Symbol", "Error"]] + [
        [symbol, str(error)] for symbol, error in errors.items()
    ]
    await book.flush()
