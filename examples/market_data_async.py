import xlwings as xw
from findatrix import AsyncClient
from xlwings import script


@script
async def load_market_data_async(book: xw.BookAsync):
    client = AsyncClient()
    sheet = book.sheets.active

    prices = await client.price(["AAPL", "MSFT"])
    yields = await client.fred("DGS10", start="2025-01-01", end="2025-02-01")

    sheet["A1"].value = prices
    sheet["D1"].value = yields
