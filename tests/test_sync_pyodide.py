import asyncio
import inspect
from datetime import date
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, MagicMock, patch

import pandas as pd
import findatrix
from findatrix import AsyncClient, Client, DataError


class PublicClientTests(TestCase):
    def test_synchronous_facade_and_async_methods(self):
        self.assertIsInstance(Client()._client, AsyncClient)
        self.assertFalse(hasattr(findatrix, "SyncClient"))
        for name, method in vars(Client).items():
            if name.startswith("_") or not inspect.isfunction(method):
                continue
            with self.subTest(method=name):
                self.assertFalse(inspect.iscoroutinefunction(method))
                self.assertEqual(inspect.iscoroutinefunction(getattr(AsyncClient, name)),
                                 name != "reset_yahoo_proxy")

    def test_yahoo_proxy_is_local_and_reset_reads_current_environment(self):
        with patch.dict("os.environ", {"FD_CORS_PROXY": "https://shared.example/"}, clear=True):
            client = Client(provider="alpaca", yahoo_proxy=None)
            other = Client()
            self.assertIsNone(client.yahoo_proxy)
            client.yahoo_proxy = "https://custom.example/"
            with self.assertRaises(ValueError):
                client.yahoo_proxy = "http://invalid.example/"
            self.assertEqual(client.providers["yahoo"].proxy, "https://custom.example/")
            self.assertEqual(other.yahoo_proxy, "https://shared.example/")
            client.yahoo_proxy = None
            self.assertIsNone(client.providers["yahoo"].proxy)
            with patch.dict("os.environ", {"FD_YAHOO_PROXY": "https://yahoo.example/"}):
                client.reset_yahoo_proxy()
                self.assertEqual(client.yahoo_proxy, "https://yahoo.example/")
            client.reset_yahoo_proxy()
            self.assertEqual(client.yahoo_proxy, other.yahoo_proxy)
            self.assertEqual(client.provider, "alpaca")

    def test_custom_yahoo_provider_rejects_proxy_configuration(self):
        client = Client(providers={"yahoo": object()})
        with self.assertRaisesRegex(DataError, "built-in Yahoo"):
            client.yahoo_proxy = None
        with self.assertRaisesRegex(DataError, "built-in Yahoo"):
            client.reset_yahoo_proxy()


class PyodideSyncTests(TestCase):
    def setUp(self):
        self.client = Client(provider="alpaca")
        self.ffi = SimpleNamespace(run_sync=asyncio.run)
        self.enterContext(patch("findatrix.sync.sys", SimpleNamespace(platform="emscripten")))
        self.loader = self.enterContext(patch("findatrix.sync.import_module", return_value=self.ffi))

    def test_excel_read_and_export(self):
        book = MagicMock()
        book.flush = AsyncMock()
        sheet = book.sheets.add.return_value
        read = AsyncMock(side_effect=[
            105, [[105]], 45293, 1, 25569, [[45293, 100, 110, 99, 105, 1234]],
        ])
        sheet.__getitem__.return_value.options.return_value.get_value = read
        self.client.provider = "excel"
        excel = self.client.providers["excel"]
        excel.book = book
        excel.stock_cells = {"AAPL": ("Quotes", "A1")}
        quote = self.client.price("AAPL")
        fields = self.client.fields("AAPL", "Price")
        history = self.client.history("AAPL", start="2024-01-02", end="2024-01-03")
        self.assertEqual(sheet.delete.call_count, 3)
        target = book.sheets.active["B2"]
        target.sheet.book = book
        book.flush.reset_mock()
        self.client.write_price(quote, target=target, retrieved_on="2024-01-02")
        self.assertEqual(target.value[1], ["AAPL", date(2024, 1, 2), 105])
        self.client.write_info(fields, target=target)
        self.assertEqual(target.value, [["Field", "Value"], ["Price", 105]])
        self.client.write_history(history, target=target, symbol="AAPL")
        self.assertEqual(target.value[1], ["AAPL", pd.Timestamp("2024-01-02"),
                                           105, None, 100, 110, 99, 1234])
        statement = pd.DataFrame({"Revenue": [10, 12]})
        self.client.write_financials(statement, target=target)
        pd.testing.assert_frame_equal(target.value, statement.T)
        self.client.write_financials(statement, target=target, transpose=False)
        self.assertIs(target.value, statement)
        self.assertEqual(book.flush.await_count, 5)

    def test_excel_registry_and_officejs(self):
        book = MagicMock()
        ctx = MagicMock()
        book.officejs.return_value.__aenter__.return_value = ctx
        ctx.sync = AsyncMock()
        cell = ctx.workbook.worksheets.getItem.return_value.getRange.return_value
        cell.valuesAsJsonLocal = [[{"properties": {"Price": {}}}]]
        provider = findatrix.ExcelProvider(book, stock_cells={"BA": ("Quotes", "B1")})
        client = Client(provider="excel", providers={"excel": provider})
        self.assertIs(client.providers["excel"], provider)
        with patch.dict("sys.modules", {"xlwings": MagicMock(OfficeJsError=RuntimeError)}):
            self.assertEqual(client.field_names("BA"), ["Price"])
        ctx.sync.assert_awaited_once()

    def test_excel_errors_propagate(self):
        self.client.provider = "excel"
        with self.assertRaisesRegex(DataError, "book"):
            self.client.price("MSFT")
        target = MagicMock()
        target.sheet.book.flush = AsyncMock(side_effect=RuntimeError("Excel unavailable"))
        with self.assertRaisesRegex(RuntimeError, "Excel unavailable"):
            self.client.write_info({}, target=target)

    def test_history_arguments_and_result(self):
        expected = object()
        with patch.object(self.client._client, "history", return_value=expected) as history:
            result = self.client.history("AAPL", start="2025-01-01", end="2025-02-01")
        self.assertIs(result, expected)
        self.loader.assert_called_once_with("pyodide.ffi")
        history.assert_awaited_once_with("AAPL", start="2025-01-01", end="2025-02-01",
                                        frequency="d", on_error="raise")

    def test_missing_module_or_function(self):
        self.loader.side_effect = [ImportError(), SimpleNamespace()]
        with patch.object(self.client._client, "price") as price:
            for _ in range(2):
                with self.assertRaisesRegex(RuntimeError, "await with AsyncClient"):
                    self.client.price("AAPL")
            price.assert_not_called()

    def test_rejected_coroutine_closed(self):
        rejected = []

        def reject(coro):
            rejected.append(coro)
            raise RuntimeError("cannot suspend")

        self.ffi.run_sync = reject
        with self.assertRaisesRegex(RuntimeError, "JSPI") as caught:
            self.client.price("AAPL")
        self.assertEqual(str(caught.exception.__cause__), "cannot suspend")
        self.assertEqual(inspect.getcoroutinestate(rejected[0]), inspect.CORO_CLOSED)

    def test_provider_error_preserved(self):
        error = DataError("provider unavailable")
        with patch.object(self.client._client, "price", side_effect=error):
            with self.assertRaises(DataError) as caught:
                self.client.price("AAPL")
        self.assertIs(caught.exception, error)


class RunningLoopTests(IsolatedAsyncioTestCase):
    async def test_platform_selects_bridge_before_loop_guard(self):
        client = Client()

        def bridge(coro):
            coro.close()
            return "bridged"

        with patch.object(client._client, "price", new_callable=AsyncMock) as price:
            with patch("findatrix.sync.sys", SimpleNamespace(platform="win32")):
                with self.assertRaisesRegex(RuntimeError, "blocking Python"):
                    client.price("AAPL")
                price.assert_not_called()
            with (patch("findatrix.sync.sys", SimpleNamespace(platform="emscripten")),
                  patch("findatrix.sync.import_module", return_value=SimpleNamespace(run_sync=bridge))):
                self.assertEqual(client.price("AAPL"), "bridged")
