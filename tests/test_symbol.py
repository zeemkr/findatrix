import sys
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, MagicMock, patch

from findatrix import ExcelProvider, AsyncClient, DataError, Symbol


class SymbolTests(IsolatedAsyncioTestCase):
    async def test_excel_price_resolves_unmapped_symbol_and_cleans_up(self):
        for state in ("ValidLinkedData", "DisambiguationNeeded"):
            with self.subTest(state=state):
                book = MagicMock()
                book.flush = AsyncMock()
                sheet = book.sheets.add.return_value
                ctx = MagicMock()
                book.officejs.return_value.__aenter__.return_value = ctx
                ctx.sync = AsyncMock()
                cell = ctx.workbook.worksheets.getItem.return_value.getRange.return_value
                cell.linkedDataTypeState = [[state]]
                client = AsyncClient(provider="excel", providers={"excel": ExcelProvider(book)})
                with patch.dict(sys.modules, {"xlwings": MagicMock(OfficeJsError=RuntimeError)}), patch(
                    "findatrix.providers.excel.evaluate",
                    AsyncMock(side_effect=["Apple (XNAS:AAPL)", 123]),
                ) as evaluate:
                    if state == "ValidLinkedData":
                        quote = await client.price("AAPL")
                        self.assertEqual(quote.at["AAPL", "Price"], 123.0)
                        evaluate.assert_awaited_with(book, sheet["B1"], '=FIELDVALUE(A1,"Price")', 30)
                    else:
                        with self.assertRaisesRegex(DataError, "Ambiguous symbol"):
                            await client.price("AAPL")
                        self.assertEqual(evaluate.await_count, 1)
                self.assertEqual(cell.values, [["XNAS:AAPL"]])
                sheet.delete.assert_called_once()

    async def test_automatic_workbook_cache_and_refresh(self):
        xw = MagicMock()
        xw.books.get_active = AsyncMock(return_value=MagicMock())
        with patch.dict(sys.modules, {"xlwings": xw}), patch.object(
            ExcelProvider, "get_info", AsyncMock(side_effect=[{"Change": 0}, {"Change": 2}])
        ) as read:
            ba = Symbol("BA")
            first = await ba.info
            first["Change"] = 99
            self.assertEqual(await ba.info, {"Change": 0})
            self.assertEqual(await ba.get_info(), {"Change": 2})
            self.assertEqual(read.await_count, 2)
            xw.books.get_active.assert_awaited_once()

    async def test_stock_resolution_and_cleanup(self):
        for state in ("ValidLinkedData", "DisambiguationNeeded", "BrokenLinkedData"):
            with self.subTest(state=state), patch(
                "findatrix.providers.excel.evaluate", AsyncMock(return_value="XNYS:BA")
            ):
                book = MagicMock()
                book.flush = AsyncMock()
                sheet = book.sheets.add.return_value
                sheet.name = "temporary"
                ctx = MagicMock()
                book.officejs.return_value.__aenter__.return_value = ctx
                ctx.sync = AsyncMock()
                cell = ctx.workbook.worksheets.getItem.return_value.getRange.return_value
                cell.linkedDataTypeState = [[state]]
                with patch.dict(sys.modules, {"xlwings": MagicMock(OfficeJsError=RuntimeError)}), patch.object(
                    ExcelProvider, "fields", AsyncMock(return_value={"Price": 123})
                ) as fields:
                    ba = Symbol("BA", book=book)
                    if state == "ValidLinkedData":
                        self.assertEqual(await ba.info, {"Price": 123})
                        fields.assert_awaited_once_with("BA")
                    else:
                        with self.assertRaises(DataError):
                            await ba.get_info()
                        fields.assert_not_awaited()
                cell.convertToLinkedDataType.assert_called_once_with(268435456, "en-US")
                self.assertEqual(cell.values, [["XNYS:BA"]])
                sheet.delete.assert_called_once()

    async def test_native_listing_resolution(self):
        provider = ExcelProvider(MagicMock(), 30, {}, "Price")
        sheet = MagicMock()
        for symbol, replies, expected in [
            ("BA", ["Boeing (XNYS:BA)"], "XNYS:BA"),
            ("MSFT", ["MSFT", False, True, False, False, False], "XNAS:MSFT"),
            ("ABC", ["XNAS:ABCD", False, False, False, False, False], "ABC"),
            ("XLON:ABC", [], "XLON:ABC"),
        ]:
            with self.subTest(symbol=symbol), patch(
                "findatrix.providers.excel.evaluate", AsyncMock(side_effect=replies)
            ) as read:
                self.assertEqual(await provider._listing_symbol(symbol, sheet), expected)
                self.assertEqual(read.await_count, len(replies))
                for call in read.await_args_list:
                    self.assertIn("STOCKHISTORY(", call.args[2])
        with patch("findatrix.providers.excel.evaluate",
                   AsyncMock(side_effect=["-", True, True, False, False, False])):
            with self.assertRaisesRegex(DataError, "Multiple Excel listings"):
                await provider._listing_symbol("ABC", sheet)
