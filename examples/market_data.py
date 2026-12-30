import xlwings as xw
from findatrix import Client
from xlwings import script


@script
def load_market_data(book: xw.Book):
    client = Client()
    sheet = book.sheets.active

    prices = client.price(["AAPL", "MSFT"])
    yields = client.fred("DGS10", start="2025-01-01", end="2025-02-01")

    sheet["A1"].value = prices
    sheet["D1"].value = yields
