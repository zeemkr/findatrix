"""List the Yahoo Finance fields available for a ticker."""

import findatrix as fd
import xlwings as xw
from xlwings import script


@script
async def instrument_field_names(book: xw.BookAsync, symbol: str = "MSFT"):
    client = fd.Client(book, provider="yahoo")
    names = await client.field_names(symbol)
    book.sheets.active["A1"].value = [["Field name"], *([name] for name in names)]
    await book.flush()
