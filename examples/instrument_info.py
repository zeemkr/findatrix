"""Write Excel and Yahoo instrument snapshots to a blank worksheet."""

import findatrix as fd
import xlwings as xw
from xlwings import script


@script
async def instrument_info(book: xw.BookAsync):
    output = book.sheets.active
    client = fd.Client(book, provider="excel")
    excel_symbol = fd.Symbol("AAPL", book=book)
    excel_info = await excel_symbol.info
    fresh_excel_info = await excel_symbol.get_info()

    yahoo_symbol = fd.Symbol("AAPL", book=book, provider="yahoo")
    yahoo_info = await yahoo_symbol.info

    output["A1"].value = [["Excel info (change)", excel_info.get("Change")]]
    await client.write_info(fresh_excel_info, target=output["A3"])
    output["D1"].value = [["Yahoo info (price)", yahoo_info.get("regularMarketPrice")]]
    await client.write_info(yahoo_info, target=output["D3"])
