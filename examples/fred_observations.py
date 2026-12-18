"""Write two FRED Treasury yield series aligned by observation date."""

import findatrix as fd
import xlwings as xw
from xlwings import script


@script
async def fred_observations(book: xw.BookAsync):
    sheet = book.sheets.active
    client = fd.Client(book, provider="fred")
    observations = await client.fred(
        series_ids=["DGS10", "DGS2"], start="2025-01-01", end="2025-02-01",
    )
    sheet["A1"].options(index=False).value = observations.reset_index()
    await book.flush()
