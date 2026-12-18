"""Write selected Yahoo Finance fields to the active worksheet."""

import findatrix as fd
import xlwings as xw
from xlwings import script


@script
async def instrument_fields(book: xw.BookAsync, symbol: str = "MSFT"):
    client = fd.Client(book, provider="yahoo")
    fields = await client.fields(symbol, ["symbol", "regularMarketPrice"])
    await client.write_info(fields, target=book.sheets.active["A1"])
