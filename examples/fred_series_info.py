"""Write the public metadata for the FRED 10-year Treasury constant maturity yield series (DGS10)."""

import findatrix as fd
import xlwings as xw
from xlwings import script


@script
async def fred_series_info(book: xw.BookAsync):
    sheet = book.sheets.active
    client = fd.Client(provider="fred")
    metadata = await client.fred_info("DGS10")
    sheet["A1"].options(index=False).value = metadata
    await book.flush()
