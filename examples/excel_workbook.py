"""Link AAPL as a Stocks data type in Quotes!A1, then run on a blank sheet.

Use the local name for the Price field if Excel displays it in another language.
The statement is sample data so this script needs no third-party API keys.
"""

import pandas as pd
import xlwings as xw
from xlwings import script

from findatrix import Client


@script
def excel_workbook(book: xw.Book, price_field: str = "Price"):
    sheet = book.sheets.active
    if sheet.name.casefold() == "quotes":
        raise ValueError("Select a blank output sheet to preserve Quotes!A1.")

    client = Client(provider="excel")
    excel = client.providers["excel"]
    excel.book = book
    excel.stock_cells = {"AAPL": ("Quotes", "A1")}
    price_field = (price_field or "").strip() or "Price"
    try:
        names = client.field_names("AAPL")
        print("Quotes!A1 fields:", names)
        price_field = next((name for name in names
                            if name.strip().casefold() == price_field.casefold()), price_field)
    except Exception as exc:
        print("Field discovery failed:", exc)
    excel.price_field = price_field
    print("Testing Quotes!A1 with field", repr(price_field))

    try:
        client.write_price(client.price("AAPL"), target=sheet["A1"])
        print("Price written to A1")
    except Exception as exc:
        print("Price failed:", exc)
        print("Check that Quotes!A1 is a linked Apple stock and price_field matches its price label.")

    try:
        history = client.history("AAPL", start="2025-01-01", end="2025-02-01")
        client.write_history(history, symbol="AAPL", target=sheet["E1"])
        print(f"History written to E1 ({len(history)} rows)")
    except Exception as exc:
        print("History failed:", exc)

    sample = pd.DataFrame({"Revenue": [100, 120], "Expenses": [70, 80]},
                          index=pd.Index(["2024", "2025"], name="Year"))
    sheet["A10"].value = "Sample statement"
    client.write_financials(sample, target=sheet["A11"])
    print("Sample statement written to A11")

    try:
        info = client.fields("AAPL", [price_field])
        client.write_info(info, target=sheet["A5"])
        print("Linked field at A5:", info)
    except Exception as exc:
        print("Linked field failed:", exc)
