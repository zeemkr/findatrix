import unittest
from unittest.mock import AsyncMock, patch
from urllib.parse import parse_qs, urlsplit

from findatrix import Client, DataError, SyncClient
from findatrix.providers import alpaca, alpha_vantage, sec_edgar
from findatrix.providers.cors_proxy import cors_dev_headers


class ConfigurationTests(unittest.IsolatedAsyncioTestCase):
    async def test_excel_requires_book_only_on_use(self):
        client = Client(provider="excel")
        for operation in (client.price, client.fields, client.field_names):
            with self.assertRaisesRegex(DataError, "book"):
                await operation("AAPL")
        with self.assertRaisesRegex(DataError, "book"):
            await client.history("AAPL", start="2024-01-01", end="2024-01-05")
        with self.assertRaises(TypeError):
            Client(object())
        for name in ("book", "stock_cells", "price_field"):
            with self.assertRaises(TypeError):
                Client(**{name: object()})

    async def test_credentials_are_independent_per_client_and_per_setting(self):
        env = {"FD_ALPACA_API_KEY": "env-key", "FD_ALPACA_API_SECRET": "env-secret"}
        with (patch.dict("os.environ", env, clear=True),
              patch.object(alpaca, "get_json", AsyncMock(return_value={})) as fetch):
            first = Client(alpaca_api_key="first")
            second = Client(alpaca_api_secret="second")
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
            client = Client(edgar_user_agent="Example test@example.org")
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
            client = SyncClient(provider="alpha_vantage", alpha_vantage_api_key="explicit")
            client.price("IBM")
            self.assertEqual(parse_qs(urlsplit(fetch.await_args.args[1]).query)["apikey"], ["explicit"])
