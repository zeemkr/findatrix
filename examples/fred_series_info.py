"""Write the public metadata for the FRED unemployment rate series."""

import findatrix as fd
import xlwings as xw
from xlwings import script


@script
async def fred_series_info(book: xw.BookAsync):
    sheet = book.sheets.active
    client = fd.Client(book, provider="fred")
    metadata = await client.fred_info("UNRATE")
    sheet["A1"].options(index=False).value = metadata
    await book.flush()
