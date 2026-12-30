"""Write selected Yahoo Finance fields to the active worksheet."""

import findatrix as fd
import xlwings as xw
from xlwings import script


@script
def instrument_fields(book: xw.Book, symbol: str = "MSFT"):
    client = fd.Client(provider="yahoo")
    fields = client.fields(symbol, ["symbol", "regularMarketPrice"])
    book.sheets.active["A1"].value = [["Field", "Value"], *map(list, fields.items())]
