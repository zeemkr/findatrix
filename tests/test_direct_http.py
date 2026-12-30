from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from findatrix import AsyncClient, DataError
from findatrix.providers import direct_http, sec_edgar


class UserAgentTests(IsolatedAsyncioTestCase):
    def setUp(self):
        direct_http._user_agent.cache_clear()
        self.addCleanup(direct_http._user_agent.cache_clear)

    def test_source_version_overrides_stale_metadata(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "pyproject.toml").write_text(
                '[project]\nname = "findatrix"\nversion = "2.3.4"\n', encoding="utf8")
            source = root / "src/findatrix/providers/direct_http.py"
            with (patch.object(direct_http, "__file__", str(source)),
                  patch.object(direct_http.metadata, "version", return_value="1.0.0")):
                self.assertEqual(direct_http._user_agent(), "Findatrix/2.3.4")

    async def test_native_provider_headers(self):
        agent = "Example test@example.org"
        client = AsyncClient(alpaca_api_key="key", alpaca_api_secret="secret",
                        alpha_vantage_api_key="key", edgar_user_agent=agent)
        with (patch.object(direct_http, "__file__", "/site-packages/findatrix/providers/direct_http.py"),
              patch.object(direct_http.metadata, "version", return_value="1.2.3") as version,
              patch.object(direct_http, "HTTPSConnection") as connection,
              patch.object(sec_edgar, "_cache", {})):
            connection.return_value.getresponse.return_value.status = 503
            for provider in ("alpaca", "alpha_vantage", "fred", "edgar", "yahoo"):
                with self.subTest(provider=provider):
                    client.provider = provider
                    request = connection.return_value.request
                    request.reset_mock()
                    with self.assertRaisesRegex(DataError, "503"):
                        if provider == "edgar":
                            await client.fields("320193")
                        elif provider == "fred":
                            await client.fred("DGS10")
                        else:
                            await client.price("AAPL")
                    request.assert_called_once()
                    headers = request.call_args.kwargs["headers"]
                    expected = {"edgar": agent, "yahoo": "Mozilla/5.0"}
                    self.assertEqual(headers["User-Agent"], expected.get(provider, "Findatrix/1.2.3"))
                    if provider == "alpaca":
                        self.assertEqual(headers["APCA-API-SECRET-KEY"], "secret")
            version.assert_called_once_with("findatrix")

    async def test_pyodide_leaves_headers_unchanged(self):
        response = SimpleNamespace(status=200, ok=True, string=AsyncMock(return_value="{}"))
        fetch = AsyncMock(return_value=response)
        with (patch.dict("sys.modules", {"pyodide.http": SimpleNamespace(pyfetch=fetch)}),
              patch.object(direct_http, "_user_agent", side_effect=AssertionError)):
            await direct_http.get_text("example.org", "/", 10, provider="test",
                                       headers={"Accept": "text/csv"})
        self.assertEqual(fetch.await_args.kwargs["headers"], {"Accept": "text/csv"})
