import asyncio
import inspect
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch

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
                self.assertTrue(inspect.iscoroutinefunction(getattr(AsyncClient, name)))


class PyodideSyncTests(TestCase):
    def setUp(self):
        self.client = Client(provider="alpaca")
        self.ffi = SimpleNamespace(run_sync=asyncio.run)
        self.enterContext(patch("findatrix.sync.sys", SimpleNamespace(platform="emscripten")))
        self.loader = self.enterContext(patch("findatrix.sync.import_module", return_value=self.ffi))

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
