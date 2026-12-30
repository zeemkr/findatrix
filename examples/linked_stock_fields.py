"""Run on a blank worksheet with a linked AAPL Stocks cell in Quotes!A1."""

import findatrix as fd
import xlwings as xw
from xlwings import script


@script
async def linked_stock_fields(book: xw.BookAsync):
    output = book.sheets.active
    excel = fd.ExcelProvider(book, stock_cells={"AAPL": ("Quotes", "A1")})
    client = fd.AsyncClient(provider="excel", providers={"excel": excel})

    names = await client.field_names("AAPL")
    all_values = await client.fields("AAPL")
    selected = await client.fields("AAPL", ["Change", "Market cap", "P/E"])
    change = (await client.fields("AAPL", "Change"))["Change"]

    output["D1"].value = [["Field name"]] + [[name] for name in names]
    output["F1"].value = [["Field", "Value"]] + [[name, str(value)] for name, value in all_values.items()]
    output["I1"].value = [["Selected field", "Value"]] + [[name, str(value)] for name, value in selected.items()]
    output["L1"].value = [["Change", change]]
    await book.flush()
