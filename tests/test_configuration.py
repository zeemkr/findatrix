import unittest
from unittest.mock import AsyncMock, patch
from urllib.parse import parse_qs, urlsplit

from findatrix import DEFAULT_PROVIDERS, AsyncClient, DataError, Client, udfs
from findatrix.providers import alpaca, alpha_vantage, sec_edgar
from findatrix.providers.cors_proxy import cors_dev_headers


class ConfigurationTests(unittest.IsolatedAsyncioTestCase):
    async def test_excel_requires_book_only_on_use(self):
        client = AsyncClient(provider="excel")
        for operation in (client.price, client.fields, client.field_names):
            with self.assertRaisesRegex(DataError, "book"):
                await operation("AAPL")
        with self.assertRaisesRegex(DataError, "book"):
            await client.history("AAPL", start="2024-01-01", end="2024-01-05")
        with self.assertRaises(TypeError):
            AsyncClient(object())
        for name in ("book", "stock_cells", "price_field"):
            with self.assertRaises(TypeError):
                AsyncClient(**{name: object()})

    async def test_credentials_are_independent_per_client_and_per_setting(self):
        env = {"FD_ALPACA_API_KEY": "env-key", "FD_ALPACA_API_SECRET": "env-secret"}
        with (patch.dict("os.environ", env, clear=True),
              patch.object(alpaca, "get_json", AsyncMock(return_value={})) as fetch):
            first = AsyncClient(alpaca_api_key="first")
            second = AsyncClient(alpaca_api_secret="second")
            for client, key, secret in [(first, "first", "env-secret"),
                                        (second, "env-key", "second")]:
                await client.providers["alpaca"]._request("/test")
                self.assertEqual(fetch.await_args.kwargs["headers"], {
                    "APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret,
                })

    async def test_edgar_and_proxy_credentials(self):
        env = {"FD_EDGAR_USER_AGENT": "environment", "FD_CORS_DEV_KEY": "env-key"}
        with (patch.dict("os.environ", env, clear=True),
              patch.object(sec_edgar, "_cached_json", AsyncMock(return_value={})) as fetch):
            client = AsyncClient(edgar_user_agent="Example test@example.org")
            client.providers["excel"].book = object()
            await client.providers["edgar"]._fetch("https://data.sec.gov/test", 60)
            self.assertEqual(fetch.await_args.args[3], "Example test@example.org")
            self.assertEqual(cors_dev_headers("proxy.cors.dev", "explicit"),
                             {"X-Cors-Key": "explicit"})
            self.assertEqual(cors_dev_headers("other.example", "explicit"), {})
            self.assertEqual(cors_dev_headers("proxy.cors.dev", ""), {})

    def test_sync_client_supplies_alpha_vantage_key(self):
        quote = {"Global Quote": {"05. price": "42", "07. latest trading day": "2025-01-02"}}
        with (patch.dict("os.environ", {"FD_ALPHA_VANTAGE_API_KEY": "env-key"}, clear=True),
              patch.object(alpha_vantage, "_wait_for_request_slot", AsyncMock()),
              patch.object(alpha_vantage, "get_json", AsyncMock(return_value=quote)) as fetch):
            client = Client(provider="alpha_vantage", alpha_vantage_api_key="explicit")
            client.price("IBM")
            self.assertEqual(parse_qs(urlsplit(fetch.await_args.args[1]).query)["apikey"], ["explicit"])


class MarketFallbackTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        env = patch.dict("os.environ", {"FD_ALPACA_API_KEY": "", "FD_ALPACA_API_SECRET": ""})
        env.start()
        self.addCleanup(env.stop)

    async def test_market_defaults_and_explicit_selection(self):
        client = AsyncClient()
        market = ("price", "snapshot", "history", "fields", "field_names")
        for method in market:
            self.assertEqual(client._resolve_provider(method)[0], "yahoo")
        self.assertIsNone(client.provider)
        self.assertEqual(client._resolve_provider("financials")[0], "edgar")
        self.assertEqual(client._resolve_provider("fred")[0], "fred")
        client.provider = "alpaca"
        for method in market:
            with self.assertRaisesRegex(DataError, "FD_ALPACA_API_KEY"):
                client._resolve_provider(method)
        client.provider = None
        with patch.object(client.providers["yahoo"], "price", AsyncMock(return_value=12)):
            self.assertEqual((await client.price("AAPL")).at["AAPL", "Price"], 12)

    async def test_partial_credentials_and_provider_errors(self):
        for key, secret in [("key", None), (None, "secret"), (" ", "secret")]:
            client = AsyncClient(alpaca_api_key=key, alpaca_api_secret=secret)
            self.assertEqual(client._resolve_provider("history")[0], "yahoo")
        with patch.dict("os.environ", {"FD_ALPACA_API_SECRET": "secret"}):
            client = AsyncClient(alpaca_api_key="key")
            with patch.object(client.providers["alpaca"], "price", AsyncMock(side_effect=DataError("denied"))), \
                    patch.object(client.providers["yahoo"], "price", AsyncMock()) as yahoo:
                with self.assertRaisesRegex(DataError, "denied"):
                    await client.price("AAPL")
                yahoo.assert_not_awaited()
        self.assertEqual(client._resolve_provider("price")[0], "yahoo")

    async def test_alpha_vantage_as_market_default(self):
        methods = ("fields", "field_names", "price", "snapshot", "history")
        with (patch.dict(DEFAULT_PROVIDERS, dict.fromkeys(methods, "alpha_vantage")),
              patch.dict("os.environ", {"FD_ALPHA_VANTAGE_API_KEY": " ", "FD_ERROR_MODE": "message"}),
              patch("findatrix.providers.yahoo.YahooProvider.get_info", AsyncMock(return_value={
                  "regularMarketPrice": 25, "regularMarketTime": 1704153600,
              })) as yahoo):
            client = AsyncClient()
            configured = AsyncClient(alpha_vantage_api_key="key")
            for method in methods:
                self.assertEqual(client._resolve_provider(method)[0], "yahoo")
                self.assertEqual(configured._resolve_provider(method)[0], "alpha_vantage")
            self.assertEqual((await udfs.price("IBM"))[1][-1], 25)
            guide = dict(await udfs.price("IBM", "alpha_vantage"))
            self.assertEqual(guide["Settings"], "FD_ALPHA_VANTAGE_API_KEY")
            with patch.dict("os.environ", {"FD_ALPHA_VANTAGE_API_KEY": "env-key"}):
                self.assertEqual(client._resolve_provider("price")[0], "alpha_vantage")
                self.assertEqual(AsyncClient(alpha_vantage_api_key="")._resolve_provider("price")[0], "yahoo")
                with patch.object(client.providers["alpha_vantage"], "price", AsyncMock(side_effect=DataError("quota"))):
                    with self.assertRaisesRegex(DataError, "quota"):
                        await client.price("IBM")
            yahoo.assert_awaited_once()

    def test_nonmarket_defaults_never_fall_back(self):
        with (patch.dict(DEFAULT_PROVIDERS, financials="alpha_vantage"),
              patch.dict("os.environ", {"FD_ALPHA_VANTAGE_API_KEY": ""})):
            client = Client()
            with self.assertRaisesRegex(DataError, "FD_ALPHA_VANTAGE_API_KEY"):
                client.financials("IBM")

    def test_custom_market_provider_and_configurable_fallback(self):
        class Custom:
            def has_credentials(self):
                return False

            async def price(self, symbol):
                raise AssertionError("Unconfigured provider should not be called")

        with (patch.dict(DEFAULT_PROVIDERS, price="custom"),
              patch("findatrix.core.FALLBACK_MARKET_PROVIDER", "alpha_vantage"),
              patch.object(alpha_vantage.AlphaVantageProvider, "price", AsyncMock(return_value=15))):
            client = Client(providers={"custom": Custom()}, alpha_vantage_api_key="key")
            self.assertEqual(client.price("IBM").at["IBM", "Price"], 15)
            client.provider = "custom"
            with self.assertRaisesRegex(DataError, "Missing credentials for custom"):
                client.price("IBM")

    def test_sync_market_fallback(self):
        with patch("findatrix.providers.yahoo.YahooProvider.get_info", AsyncMock(return_value={"symbol": "IBM"})):
            client = Client()
            self.assertEqual(client.field_names("IBM"), ["symbol"])
            self.assertEqual(client.fields("IBM"), {"symbol": "IBM"})
            with self.assertRaisesRegex(DataError, "FD_ALPACA_API_KEY"):
                Client(provider="alpaca").price("IBM")
