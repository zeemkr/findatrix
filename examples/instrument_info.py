"""Write Excel and Yahoo instrument snapshots to a blank worksheet."""

import findatrix as fd
import xlwings as xw
from xlwings import script


@script
def instrument_info(book: xw.Book):
    output = book.sheets.active
    client = fd.Client()
    excel_symbol = fd.Symbol("AAPL", book=book)
    excel_info = excel_symbol.info
    fresh_excel_info = excel_symbol.get_info()

    yahoo_symbol = fd.Symbol("AAPL", provider="yahoo")
    yahoo_info = yahoo_symbol.info

    output["A1"].value = [["Excel info (change)", excel_info.get("Change")]]
    client.write_info(fresh_excel_info, target=output["A3"])
    output["D1"].value = [["Yahoo info (price)", yahoo_info.get("regularMarketPrice")]]
    client.write_info(yahoo_info, target=output["D3"])
