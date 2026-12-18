"""Microsoft 365 STOCKHISTORY provider."""
import asyncio
from time import monotonic
from datetime import date, datetime, timedelta
from numbers import Real
import re

import pandas as pd

from ..workbook import evaluate, scratch
from .base import DataError

DAY = timedelta(days=1)


def excel_date(value):
    return f"DATE({value.year},{value.month},{value.day})"


class ExcelProvider:
    def __init__(self, book=None, timeout=30, stock_cells=None, price_field="Price"):
        self.book = book
        self.timeout = timeout
        self.stock_cells = dict(stock_cells or {})
        self.price_field = price_field

    def _require_book(self):
        if self.book is None:
            raise DataError('Set client.providers["excel"].book before using the Excel provider')

    def _stock_cell(self, symbol):
        self._require_book()
        if symbol not in self.stock_cells:
            raise DataError("Configure stock_cells with this symbol's linked Stocks cell")
        sheet_name, address = self.stock_cells[symbol]
        if not re.fullmatch(r"\$?[A-Za-z]{1,3}\$?[1-9][0-9]{0,6}", address):
            raise ValueError("stock_cells requires a single A1-style address")
        return sheet_name, address

    def _stock_reference(self, symbol):
        sheet_name, address = self._stock_cell(symbol)
        return "'" + sheet_name.replace("'", "''") + "'!" + address

    async def field_names(self, symbol):
        """Discover the linked entity's own fields; never assume a fixed catalog."""
        sheet_name, address = self._stock_cell(symbol)
        officejs = getattr(self.book, "officejs", None)
        if officejs is not None:
            # Released Excel hosts can expose linked properties even without dot functions.
            from xlwings import OfficeJsError

            try:
                async with officejs() as ctx:
                    cell = ctx.workbook.worksheets.getItem(sheet_name).getRange(address)
                    cell.load("valuesAsJsonLocal")
                    await ctx.sync()
                    entity = cell.valuesAsJsonLocal[0][0]
            except OfficeJsError:
                entity = {}
            properties = entity.get("properties")
            if properties:
                return sorted(properties, key=str.casefold)

        reference = self._stock_reference(symbol)
        async with scratch(self.book) as sheet:
            await evaluate(self.book, sheet["A1"], f"={reference}.GetFieldNames()", self.timeout)
            count = int(await evaluate(self.book, sheet["B1"], "=ROWS(A1#)", self.timeout))
            rows = await sheet[f"A1:A{count}"].options(ndim=2, err_to_str=True).get_value()
        return [row[0] for row in rows]

    async def fields(self, symbol, names=None):
        reference = self._stock_reference(symbol)
        if names is None:
            names = await self.field_names(symbol)
        elif isinstance(names, str):
            names = [names]
        else:
            names = list(names)
        if not all(isinstance(name, str) and name.strip() for name in names):
            raise ValueError("Field names must be nonempty strings")
        names = list(dict.fromkeys(names))
        if not names:
            return {}
        async with scratch(self.book) as sheet:
            for row, name in enumerate(names, start=1):
                escaped = name.replace('"', '""')
                sheet[f"A{row}"].formula = f'=FIELDVALUE({reference},"{escaped}")'
            await self.book.flush()
            cells = sheet[f"A1:A{len(names)}"].options(ndim=2, err_to_str=True)
            deadline = monotonic() + self.timeout
            while True:
                rows = await cells.get_value()
                if all(row[0] not in (None, "#BUSY!", "#GETTING_DATA") for row in rows):
                    return dict(zip(names, (row[0] for row in rows), strict=True))
                if monotonic() >= deadline:
                    raise DataError(f"Excel fields for {symbol} timed out")
                await asyncio.sleep(0.25)

    async def _listing_symbol(self, symbol, sheet):
        if ":" in symbol:
            return symbol
        quoted = symbol.replace('"', '""')
        header = await evaluate(
            self.book, sheet["D1"],
            f'=IFERROR(INDEX(STOCKHISTORY("{quoted}",TODAY()-30,TODAY(),0,2,1),1,1),"-")',
            self.timeout,
        )
        # Excel builds may include a company name or label around the identifier.
        pattern = r"(?<![A-Z0-9])([A-Z0-9]{4}):" + re.escape(symbol) + r"(?![A-Z0-9.\-])"
        match = re.search(pattern, str(header), re.IGNORECASE)
        if match:
            return f"{match[1].upper()}:{symbol.upper()}"

        # Test the supported US primary listings when the header lacks a MIC.
        matches = []
        for mic in ("XNYS", "XNAS", "XASE", "ARCX", "BATS"):
            formula = (f'=IFERROR(COUNT(STOCKHISTORY("{mic}:{quoted}",'
                       'TODAY()-30,TODAY(),0,0,1))>0,FALSE)')
            if await evaluate(self.book, sheet["D1"], formula, self.timeout):
                matches.append(f"{mic}:{symbol.upper()}")
        if len(matches) > 1:
            raise DataError(f"Multiple Excel listings for {symbol}: {', '.join(matches)}. "
                            "Pass the intended qualified symbol.")
        return matches[0] if matches else symbol

    async def _link_stock(self, symbol, sheet):
        from xlwings import OfficeJsError

        lookup = await self._listing_symbol(symbol, sheet)
        try:
            async with self.book.officejs() as ctx:
                cell = ctx.workbook.worksheets.getItem(sheet.name).getRange("A1")
                cell.numberFormat = [["@"]]
                cell.values = [[lookup]]
                cell.convertToLinkedDataType(268435456, "en-US")
                deadline = monotonic() + self.timeout
                while True:
                    cell.load("linkedDataTypeState")
                    await ctx.sync()
                    state = cell.linkedDataTypeState[0][0]
                    if state == "ValidLinkedData":
                        return
                    if state == "DisambiguationNeeded":
                        raise DataError(f"Ambiguous symbol {symbol!r}. Try an exchange-qualified symbol.")
                    if state not in ("None", "FetchingData"):
                        raise DataError(f"Excel could not resolve {symbol!r}: {state}")
                    if monotonic() >= deadline:
                        raise DataError(f"Excel timed out resolving {symbol!r}: {state}")
                    await asyncio.sleep(0.25)
        except OfficeJsError as exc:
            raise DataError(f"Excel Stocks lookup failed for {symbol!r}: {exc}") from exc

    async def get_info(self, symbol):
        """Resolve a symbol to a Stocks entity and return all its fields."""
        self._require_book()
        if symbol in self.stock_cells:
            return await self.fields(symbol)

        async with scratch(self.book) as sheet:
            await self._link_stock(symbol, sheet)
            # Limit this binding to the current request, including concurrent lookups.
            reader = ExcelProvider(self.book, self.timeout, {symbol: (sheet.name, "A1")},
                                   self.price_field)
            return await reader.fields(symbol)

    async def price(self, symbol):
        self._require_book()
        field = self.price_field.replace('"', '""')
        async with scratch(self.book) as sheet:
            if symbol in self.stock_cells:
                reference = self._stock_reference(symbol)
            else:
                await self._link_stock(symbol, sheet)
                reference = "A1"
            return await evaluate(self.book, sheet["B1"], f'=FIELDVALUE({reference},"{field}")',
                                  self.timeout)

    async def history(self, symbol, start, end):
        self._require_book()
        escaped = symbol.replace('"', '""')
        formula = (f'=STOCKHISTORY("{escaped}",{excel_date(start)},'
                   f'{excel_date(end - DAY)},0,0,0,2,3,4,1,5)')
        async with scratch(self.book) as sheet:
            # Measure the spill with Excel, avoiding an oversized range read.
            await evaluate(self.book, sheet["A1"], formula, self.timeout)
            count = int(await evaluate(self.book, sheet["H1"], "=ROWS(A1#)", self.timeout))
            epoch = await evaluate(self.book, sheet["H2"], "=N(DATE(1970,1,1))", self.timeout)
            rows = await sheet[f"A1:F{count}"].options(ndim=2, err_to_str=True).get_value()
        dates, values = [], []
        for day, *row in rows:
            if isinstance(day, Real):
                day = date(1970, 1, 1) + timedelta(days=int(day - epoch))
            if not isinstance(day, (date, datetime)):
                raise DataError(f"Unexpected STOCKHISTORY date {day!r}")
            dates.append(day)
            values.append(row)
        frame = pd.DataFrame(values, index=pd.DatetimeIndex(dates, name="Date"),
                             columns=["Open", "High", "Low", "Close", "Volume"])
        frame["Adj Close"] = float("nan")
        return frame
