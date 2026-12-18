"""Run a custom provider with sample data and write its results to a blank worksheet."""
import pandas as pd

import findatrix as fd
import xlwings as xw
from xlwings import script


class TableProvider:
    def __init__(self, tables):
        self.tables = tables

    async def history(self, symbol, start, end):
        table = self.tables[symbol]
        return table[(table.index.date >= start) & (table.index.date < end)]

    async def price(self, symbol):
        return self.tables[symbol].sort_index()["Close"].dropna().iloc[-1]


@script
async def custom_provider(book: xw.BookAsync):
    output = book.sheets.active
    aapl_daily = pd.DataFrame(
        [[184, 186, 183, 185, None, 1000], [185, 188, 184, 187, None, 1100]],
        columns=fd.FIELDS,
        index=pd.DatetimeIndex(["2024-01-02", "2024-01-03"], name="Date"),
    )
    client = fd.Client(
        provider="table",
        providers={"table": TableProvider({"AAPL": aapl_daily})},
    )

    history = await client.history("AAPL", start="2024-01-01", end="2024-02-01")
    price = await client.price("AAPL")

    output["A1"].value = "Sample AAPL history"
    output["A2"].value = history
    output["I1"].value = "Sample AAPL price"
    output["I2"].value = price
    await book.flush()
