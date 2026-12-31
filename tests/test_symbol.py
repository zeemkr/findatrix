import asyncio
import sys
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, MagicMock, patch

from findatrix import ExcelProvider, AsyncClient, AsyncSymbol, DataError, Symbol
from findatrix.providers.yahoo import YahooProvider


class SymbolTests(TestCase):
    def test_excel_cache_and_refresh_in_pyodide(self):
        book = MagicMock()
        with (patch("findatrix.sync.sys", SimpleNamespace(platform="emscripten")),
              patch("findatrix.sync.import_module", return_value=SimpleNamespace(run_sync=asyncio.run)),
              patch.object(ExcelProvider, "get_info", autospec=True,
                           side_effect=[{"Price": 1}, {"Price": 2}]) as read):
            stock = Symbol(" AAPL ", book=book)
            self.assertEqual(stock.symbol, "AAPL")
            first = stock.info
            first["Price"] = 99
            self.assertEqual(stock.info, {"Price": 1})
            self.assertEqual(stock.get_info(), {"Price": 2})
            self.assertEqual(stock.info, {"Price": 2})
            self.assertEqual(read.await_count, 2)
            self.assertIs(read.await_args.args[0].book, book)

    def test_yahoo_refresh_error_preserves_cache(self):
        with patch.object(YahooProvider, "get_info", side_effect=[
            {"symbol": "BA"}, DataError("offline")
        ]) as read:
            stock = Symbol("BA", provider=" Yahoo ")
            self.assertEqual(stock.info, {"symbol": "BA"})
            with self.assertRaisesRegex(DataError, "offline"):
                stock.get_info()
            self.assertEqual(stock.info, {"symbol": "BA"})
            self.assertEqual(read.await_count, 2)

    def test_bound_requests_for_both_interfaces(self):
        with (patch.object(AsyncClient, "history") as history,
              patch.object(AsyncClient, "financials") as financials):
            dates = dict(start="2025-01-01", end="2025-04-01")
            opts = dict(statement="cash_flow", frequency="q", fields=["Revenue"], **dates)
            for cls in (Symbol, AsyncSymbol):
                stock = cls("AAPL", provider="yahoo")
                result = stock.history(frequency="w", **dates)
                self.assertIs(asyncio.run(result) if cls is AsyncSymbol else result, history.return_value)
                result = stock.financials(**opts)
                self.assertIs(asyncio.run(result) if cls is AsyncSymbol else result, financials.return_value)
                history.assert_awaited_once_with("AAPL", frequency="w", **dates)
                financials.assert_awaited_once_with("AAPL", **opts)
                history.reset_mock()
                financials.reset_mock()


class AsyncSymbolTests(IsolatedAsyncioTestCase):
    async def test_sync_symbol_in_desktop_loop(self):
        with self.assertRaisesRegex(RuntimeError, "AsyncSymbol"):
            Symbol("AAPL").get_info()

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
            ba = AsyncSymbol("BA")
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
                    ba = AsyncSymbol("BA", book=book)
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
