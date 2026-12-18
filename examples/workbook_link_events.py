"""Optional event bridge for legacy filing-link cleanup."""

import xlwings as xw

from findatrix.udfs import clear_removed_filing_links


@xw.on("sheet.changed")
async def findatrix_link_events(book: xw.BookAsync, event: xw.Event):
    await clear_removed_filing_links(book, event)
