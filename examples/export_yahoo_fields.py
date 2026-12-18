"""Export Yahoo chart fields to a blank worksheet."""
import json

import findatrix as fd
import xlwings as xw
from xlwings import script


@script
async def export_yahoo_fields(book: xw.BookAsync):
    output = book.sheets.active
    symbol = "MSFT"
    client = fd.Client(book, provider="yahoo")

    names = await client.field_names(symbol)
    fields = await client.fields(symbol)
    selected = await client.fields(symbol, ["symbol", "regularMarketPrice"])

    output["A1"].value = [["Yahoo field", symbol]] + [
        [name, json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else value]
        for name, value in fields.items()
    ]
    output["D1"].value = [["Field name"]] + [[name] for name in names]
    output["F1"].value = [["Selected field", "Value"]] + [[name, value] for name, value in selected.items()]
    await book.flush()
