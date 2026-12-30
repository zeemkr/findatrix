import unittest
from collections import OrderedDict
from unittest.mock import AsyncMock, patch
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
import json

from findatrix import AsyncClient, Client, udfs
from findatrix.providers import fred, sec_edgar
from findatrix.providers.cors_proxy import cors_dev_headers
from findatrix.providers.base import DataError
from findatrix.providers import yahoo_transport as transport


class TestCorsDevConnection(unittest.IsolatedAsyncioTestCase):
    async def test_pyodide_routes_without_workbook(self):
        raw = json.dumps({"chart": {"result": [{"meta": {"regularMarketPrice": 42}}]}})
        csv = "observation_date,DGS10\n2025-01-02,4.57\n"
        with (patch("sys.platform", "emscripten"),
              patch.object(transport, "_proxy_fetch", AsyncMock(return_value=raw)) as yahoo_proxy,
              patch.object(fred, "get_text", AsyncMock(return_value=csv)) as fred_proxy,
              patch.object(sec_edgar, "_cached_json", AsyncMock(return_value={})) as edgar_proxy,
              patch.dict("os.environ", {"FD_FRED_PROXY": "https://proxy.cors.dev/",
                                       "FD_EDGAR_PROXY": "https://proxy.cors.dev/"})):
            client = AsyncClient(cors_dev_key="override")
            client.provider = "yahoo"
            await client.price("AAPL")
            client.provider = None
            self.assertEqual(yahoo_proxy.await_args.args[2], "override")
            await client.fred("DGS10")
            await client.providers["edgar"]._fetch("https://data.sec.gov/submissions/test.json", 60)
            self.assertEqual(fred_proxy.await_args.kwargs["headers"]["X-Cors-Key"], "override")
            self.assertEqual(edgar_proxy.await_args.args[-1], "override")
            self.assertEqual(fred_proxy.call_args.args[0], "proxy.cors.dev")
            self.assertEqual(edgar_proxy.call_args.args[0][0], "proxy.cors.dev")

    async def test_key_is_sent_by_all_three_proxied_providers(self):
        key = {"X-Cors-Key": "test-connection"}
        response = SimpleNamespace(ok=True, string=AsyncMock(return_value="{}"))
        pyfetch = AsyncMock(return_value=response)
        with patch.dict("os.environ", {"FD_CORS_DEV_KEY": "test-connection"}, clear=True):
            with patch.dict("sys.modules", {"pyodide.http": SimpleNamespace(pyfetch=pyfetch)}):
                await transport._proxy_fetch("https://proxy.cors.dev/https://query1.finance.yahoo.com/", 2)
                self.assertEqual(pyfetch.call_args.kwargs["headers"], key)
                await transport._proxy_fetch("https://other.example/https://proxy.cors.dev/", 2)
                self.assertEqual(pyfetch.call_args.kwargs["headers"], {})
            with (patch.object(sec_edgar, "_cache", OrderedDict()), patch.object(sec_edgar, "get_json", AsyncMock(return_value={})) as fetch,
                  patch.object(sec_edgar, "_pacer", SimpleNamespace(wait=AsyncMock()))):
                await sec_edgar._download(("proxy.cors.dev", "/edgar", False), 2, 60, None)
                self.assertEqual(fetch.call_args.kwargs["headers"], key)
                await sec_edgar._download(("data.sec.gov", "/edgar", False), 2, 60, "Example test@example.com")
                self.assertEqual(fetch.call_args.kwargs["headers"], {"User-Agent": "Example test@example.com"})
            with (patch.object(fred, "sys", SimpleNamespace(platform="emscripten")),
                  patch.object(fred, "get_text", AsyncMock(return_value="observation_date,DGS10\n")) as fetch):
                await fred.FredProvider().observations("DGS10", None, None, "native")
                self.assertEqual(fetch.call_args.kwargs["headers"], {"Accept": "text/csv", **key})

    def test_only_the_exact_proxy_authority_can_receive_a_key(self):
        with patch.dict("os.environ", {"FD_CORS_DEV_KEY": "test-connection"}, clear=True):
            self.assertEqual(cors_dev_headers("PROXY.CORS.DEV:443"), {"X-Cors-Key": "test-connection"})
            for host in ("proxy.cors.dev.other.example", "proxy.cors.dev@other.example",
                         "other.example", "proxy.cors.dev:444"):
                self.assertEqual(cors_dev_headers(host), {})
        with patch.dict("os.environ", {}, clear=True):
            self.assertEqual(cors_dev_headers("proxy.cors.dev"), {})


class TestProxyConfiguration(unittest.TestCase):
    def test_yahoo_and_edgar_choose_provider_then_shared_then_builtin(self):
        shared = "https://shared.example/cors/"
        with patch.dict("os.environ", {
            "FD_CORS_PROXY": shared, "FD_YAHOO_PROXY": " ", "FD_EDGAR_PROXY": "",
        }, clear=True):
            self.assertEqual(udfs._market_client("yahoo").yahoo_proxy, shared)
            client = AsyncClient(provider="yahoo", yahoo_proxy=None)
            self.assertIsNone(client.yahoo_proxy)
            client.reset_yahoo_proxy()
            self.assertEqual(client.yahoo_proxy, shared)
            self.assertEqual(sec_edgar._proxy(), ("shared.example", "/cors/"))

            with patch.dict("os.environ", {
                "FD_YAHOO_PROXY": "https://yahoo-proxy.example/",
                "FD_EDGAR_PROXY": "https://edgar-proxy.example/sec/",
            }):
                self.assertEqual(AsyncClient(provider="yahoo").yahoo_proxy,
                                 "https://yahoo-proxy.example/")
                self.assertEqual(sec_edgar._proxy(), ("edgar-proxy.example", "/sec/"))

        with patch.dict("os.environ", {
            "YAHOO_PROXY": shared, "SEC_EDGAR_PROXY": shared,
        }, clear=True):
            self.assertEqual(udfs._market_client("yahoo").yahoo_proxy,
                             transport.DEFAULT_YAHOO_PROXY)
            self.assertEqual(sec_edgar._proxy(), ("proxy.cors.dev", "/"))


class TestYahooSyncClient(unittest.TestCase):
    def test_desktop_yahoo_uses_direct_https(self):
        def response(host, path, timeout, *, provider, headers):
            self.assertEqual(provider, "Yahoo Finance")
            self.assertEqual(timeout, 10)
            if host == "query2.finance.yahoo.com":
                key = parse_qs(urlsplit(path).query)["type"][0]
                return json.dumps({"timeseries": {"result": [{key: [
                    {"asOfDate": "2024-01-02", "reportedValue": {"raw": 42}},
                ]}]}})
            self.assertEqual(host, "query1.finance.yahoo.com")
            self.assertIn("/v8/finance/chart/AAPL?", path)
            return json.dumps({"chart": {"result": [{
                "meta": {"regularMarketPrice": 100, "exchangeTimezoneName": "UTC"},
                "timestamp": [1704153600],
                "indicators": {
                    "quote": [{"open": [98], "high": [101], "low": [97],
                               "close": [100], "volume": [1000]}],
                    "adjclose": [{"adjclose": [99]}],
                },
            }]}})

        client = Client(provider="yahoo", yahoo_proxy=None, timeout=10)
        with (patch.object(transport, "get_text", AsyncMock(side_effect=response)) as direct,
              patch.object(transport, "_proxy_fetch", AsyncMock()) as proxy):
            self.assertEqual(client.price("AAPL").iloc[0, 0], 100)
            self.assertIn("regularMarketPrice", client.field_names("AAPL"))
            self.assertEqual(client.history("AAPL", start="2024-01-01",
                                            end="2024-01-03")["AdjClose"].iloc[0], 99)
            self.assertEqual(client.financials("AAPL", fields="TotalRevenue",
                                               start="2024-01-01", end="2024-01-03").iloc[0, 0], 42)
            self.assertEqual(direct.await_count, 4)
            proxy.assert_not_awaited()


class TestYahooTransport(unittest.IsolatedAsyncioTestCase):
    async def test_cors_dev_rate_limit_identifies_response_source(self):
        cases = [
            ("proxy.cors.dev", {"X-Cors-Source": "upstream"}, "Yahoo Finance returned HTTP 429 via cors.dev"),
            ("proxy.cors.dev:443", {"x-cors-source": "gateway"}, "cors.dev returned HTTP 429 for a Yahoo Finance request"),
            ("proxy.cors.dev", {}, "Yahoo proxy returned HTTP 429 (source unknown)"),
            ("other.example", {"x-cors-source": "gateway"}, "Yahoo proxy returned HTTP 429"),
        ]
        for host, headers, message in cases:
            response = SimpleNamespace(ok=False, status=429, headers=headers)
            http = SimpleNamespace(pyfetch=AsyncMock(return_value=response))
            with self.subTest(host=host, headers=headers), patch.dict("sys.modules", {"pyodide.http": http}):
                with self.assertRaises(DataError) as error:
                    await transport._proxy_fetch(f"https://{host}/https://query1.finance.yahoo.com/", 2)
                self.assertEqual(str(error.exception), message)

    async def test_pyodide_proxy_configuration(self):
        with (patch.object(transport, "sys", SimpleNamespace(platform="emscripten")),
              patch.object(transport, "_proxy_fetch", AsyncMock(return_value="{}")) as proxy):
            async with transport.yahoo_transport(30, "https://example.org/proxy/") as fetch:
                self.assertEqual(await fetch("https://example.com"), "{}")
            proxy.assert_awaited_once_with("https://example.org/proxy/https://example.com", 30, None)
            with self.assertRaises(DataError):
                async with transport.yahoo_transport(30, None):
                    self.fail("Disabled proxy must not be used")
