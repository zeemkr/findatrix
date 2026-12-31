"""Write single-symbol history and batch closing prices to a blank worksheet."""

import findatrix as fd
import xlwings as xw
from xlwings import script


@script
def historical_prices(book: xw.Book):
    output = book.sheets.active
    client = fd.Client(provider="excel")
    client.providers["excel"].book = book
    dates = {"start": "2024-01-01", "end": "2024-02-01"}

    # Date is the index, followed by Close, AdjClose, Open, High, Low and Volume.
    apple_history = client.history("AAPL", **dates)
    history = client.history("AAPL, MSFT", **dates)

    output["A1"].value = "AAPL history"
    output["A2"].value = apple_history
    output["I1"].value = "AAPL and MSFT closes"
    output["I2"].value = history["Close"]
