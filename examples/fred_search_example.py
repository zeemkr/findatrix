"""Write a clickable link to the FRED website using Excel's HYPERLINK."""

import xlwings as xw
from xlwings import script


@script
async def fred_search_example(book: xw.BookAsync):
    sheet = book.sheets.active
    sheet["A1:B2"].value = [
        ["URL", "Link"],
        ["https://fred.stlouisfed.org/", None],
    ]
    sheet["B2"].formula = '=HYPERLINK(A2,"FRED SEARCH")'
    await book.flush()
