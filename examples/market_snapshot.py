"""Insert a market snapshot for a horizontal watchlist on a blank sheet.

The default provider is Yahoo, which uses the keyless proxy in xlwings Lite.
"""

import findatrix as fd
import xlwings as xw
from xlwings import script


@script
async def market_snapshot(book: xw.BookAsync, provider: str = "yahoo"):
    if provider not in ("alpaca", "alpha_vantage", "yahoo"):
        raise ValueError('Choose "alpaca", "alpha_vantage", or "yahoo"')

    sheet = book.sheets.active
    symbols = ["AAPL", "MSFT", "NVDA"]
    client = fd.Client(book, provider=provider)
    snapshot = await client.snapshot(symbols)
    sheet["A1:C1"].value = [symbols]
    sheet["A3"].options(index=False).value = snapshot
    sheet["E4:E6"].number_format = "0.00%"
    sheet["F4:F6"].wrap_text = True
    await book.flush()
