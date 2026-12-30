"""Worksheet error presentation, independent of live provider accounts."""
import os
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import patch

from findatrix import AsyncClient, DataError, Client, udfs
from findatrix.providers.alpaca import AlpacaProvider


@patch.dict(os.environ, {}, clear=True)
class WorksheetErrors(IsolatedAsyncioTestCase):
    async def test_default_missing_credentials(self):
        for fn in (udfs.price, udfs.info, udfs.snapshot):
            guide = dict(await fn("IBM", "alpaca"))
            self.assertIn("FD_ALPACA_API_KEY", guide["Settings"])
            self.assertIn("FD_ALPACA_API_SECRET", guide["Settings"])
            self.assertIn("app.alpaca.markets", guide["Get key"])
            self.assertIn("Local", guide["Setup"])
        guide = dict(await udfs.financials("IBM", provider="alpha_vantage"))
        self.assertIn("alphavantage.co", guide["Get key"])
        self.assertEqual(guide["Settings"], "FD_ALPHA_VANTAGE_API_KEY")
        with self.assertRaises(DataError):
            await AsyncClient(provider="alpaca").price("IBM")

    async def test_modes_and_unexpected_exceptions(self):
        for mode in (" MeSsAgE ", "", "unknown"):
            os.environ["FD_ERROR_MODE"] = mode
            result = await udfs.history("IBM", "2024-01-01", "2024-01-02", "bad")
            self.assertEqual(result, "Error: frequency must be d, w or m")
        with patch.object(AsyncClient, "fred_info", side_effect=RuntimeError("bug")):
            with self.assertRaisesRegex(RuntimeError, "bug"):
                await udfs.fredinfo("DGS10")
        os.environ["FD_ERROR_MODE"] = " ExCeL "
        with self.assertRaises(DataError):
            await udfs.financials("IBM", provider="alpha_vantage")
        with self.assertRaises(ValueError):
            await udfs.fred("DGS10", frequency="unknown")

    async def test_local_calculations_and_edgar(self):
        self.assertIn("spill", await udfs.returns([["Symbol"]], "Close", "R"))
        self.assertIn("rectangular", await udfs.plot([["Date", "Value"], [1]]))
        self.assertIn("first form", await udfs.filings("IBM", "bad"))
        self.assertEqual(await udfs.fredsearch(False), [["URL"], ["https://fred.stlouisfed.org/"]])

    async def test_provider_errors(self):
        for error, expected in [
            ("FRED history for DGS10 starts on 1962-01-02", "1962-01-02"),
            ("Yahoo Finance returned HTTP 429 via cors.dev", "limit"),
            ("Alpha Vantage: invalid API key", "FD_ALPHA_VANTAGE_API_KEY"),
            ("Alpaca returned HTTP 403", "FD_ALPACA_API_SECRET"),
            ("SEC EDGAR proxy returned HTTP 403", "FD_EDGAR_PROXY"),
            ("Yahoo proxy request failed", "FD_YAHOO_PROXY"),
            ("Unable to reach FRED directly", "FD_FRED_PROXY"),
            ("cors.dev returned HTTP 401", "FD_CORS_DEV_KEY"),
        ]:
            with self.subTest(error=error), patch.object(AsyncClient, "fred_info", side_effect=DataError(error)):
                self.assertIn(expected, str(await udfs.fredinfo("DGS10")))

    async def test_configuration_and_date_guidance(self):
        os.environ["FD_FRED_PROXY"] = "http://insecure.example/"
        with patch("findatrix.providers.fred.get_text", side_effect=DataError("Unexpected fetch")):
            with patch("findatrix.providers.fred.sys") as system:
                system.platform = "emscripten"
                guide = await udfs.fredinfo("DGS10")
                self.assertIn("FD_FRED_PROXY", str(guide))
        self.assertIn("YYYY-MM-DD", await udfs.filings("IBM", start="bad"))

    async def test_snapshot_and_error_redaction(self):
        os.environ.update(FD_ALPACA_API_KEY="key123", FD_ALPACA_API_SECRET="secret456",
                          FD_CORS_DEV_KEY="cors789")
        error = DataError("No quote key123 secret456 cors789 https://example.org/?token=hidden")
        with patch.object(AlpacaProvider, "snapshot", side_effect=[error, (12, None, 10)]):
            rows = await udfs.snapshot("BAD,IBM", "alpaca")
        self.assertEqual(rows[2][1], 12)
        self.assertTrue(rows[1][-1].startswith("Error: No quote"))
        with patch.object(AsyncClient, "fred_info", side_effect=error):
            message = await udfs.fredinfo("DGS10")
        for secret in ("key123", "secret456", "cors789", "hidden"):
            self.assertNotIn(secret, str(rows) + message)


class PythonErrors(TestCase):
    @patch.dict(os.environ, {"FD_ERROR_MODE": "message"}, clear=True)
    def test_sync_client_still_raises(self):
        with self.assertRaises(DataError):
            Client(provider="alpha_vantage").price("IBM")
