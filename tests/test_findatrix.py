import inspect
import json
import unittest
from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch
from urllib.parse import parse_qs, urlsplit

import pandas as pd

from findatrix import DEFAULT_PROVIDERS, ExcelProvider, AsyncClient, DataError, FIELDS, Client
from findatrix.providers.base import empty_prices
from findatrix.providers.yahoo import chart_url, parse_chart
from findatrix.workbook import evaluate


def chart(dates, zone="America/New_York", adj=True):
    stamps = [int(pd.Timestamp(text, tz="UTC").timestamp()) for text in dates]
    quote = {f: [20 + i for i in range(len(stamps))] for f in
             ("open", "high", "low", "close", "volume")}
    indicators = {"quote": [quote]}
    if adj:
        indicators["adjclose"] = [{"adjclose": [19] * len(stamps)}]
    return json.dumps({"chart": {"error": None, "result": [{
        "timestamp": stamps, "indicators": indicators, "meta": {"exchangeTimezoneName": zone}
    }]}})


class ProviderSelectionTests(unittest.TestCase):
    def test_validation_and_signatures(self):
        for cls in (AsyncClient, Client):
            client = cls(provider="custom", providers={"custom": ToyProvider()})
            self.assertEqual(client.provider, "custom")
            for invalid in ("unknown", [], 42, 0, False):
                with self.assertRaises(ValueError):
                    client.provider = invalid
                self.assertEqual(client.provider, "custom")
                with self.assertRaises(ValueError):
                    cls(provider=invalid)
            client.provider = None
            self.assertIsNone(client.provider)
            for name in DEFAULT_PROVIDERS:
                self.assertNotIn("provider", inspect.signature(getattr(cls, name)).parameters)

    def test_unsupported_methods_do_not_fall_back(self):
        client = Client(provider="edgar")
        with self.assertRaisesRegex(DataError, "edgar.*price"):
            client.price("AAPL")
        with self.assertRaisesRegex(DataError, "edgar.*history"):
            client.history("AAPL", start="2025-01-01", end="2025-02-01")
        client.provider = "alpaca"
        for name in ("financials", "filings", "fred", "fred_info"):
            with self.assertRaisesRegex(DataError, f"alpaca.*{name}"):
                getattr(client, name)("AAPL")

    def test_default_mapping_is_used_by_both_clients(self):
        with patch.dict(DEFAULT_PROVIDERS, price="fixture"):
            source = MagicMock(price=AsyncMock(return_value=25))
            client = Client(providers={"fixture": source})
            self.assertEqual(client.price("AAPL").at["AAPL", "Price"], 25)


class ProviderTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.book = MagicMock()
        self.book.flush = AsyncMock()
        self.sheet = self.book.sheets.add.return_value
        self.client = AsyncClient(provider="excel", chunk_days=2, alpaca_api_key="key", alpaca_api_secret="secret", providers={"excel": ExcelProvider(self.book)})

    async def test_yahoo_first_trade_uses_exchange_date_and_full_request(self):
        def response(dates):
            payload = json.loads(chart(dates, "Asia/Tokyo"))
            meta = payload["chart"]["result"][0]["meta"]
            meta["firstTradeDate"] = int(pd.Timestamp("2024-01-03 23:30", tz="UTC").timestamp())
            return json.dumps(payload)

        with patch("findatrix.providers.yahoo_transport.get_text", new_callable=AsyncMock,
                   return_value=response([])) as fetch:
            self.client.provider = "yahoo"
            with self.assertRaisesRegex(DataError, "Yahoo Finance history for ABC starts on 2024-01-04"):
                await self.client.history("ABC", start="2024-01-01", end="2024-01-04")
            fetch.side_effect = [response([]), response(["2024-01-04 01:00"])]
            frame = await self.client.history("ABC", start="2024-01-01", end="2024-01-05")
            self.assertEqual(frame.index.tolist(), [pd.Timestamp("2024-01-04")])

    async def test_history_preserves_nontrading_dates(self):
        # The next trading day may be present in Yahoo's padded response.
        with patch("findatrix.providers.yahoo_transport.get_text", new_callable=AsyncMock,
                   return_value=chart(["2024-01-02 15:30"])), patch(
            "findatrix.providers.alpaca.AlpacaProvider._bars", return_value=[]
        ):
            for provider in ("yahoo", "alpaca"):
                self.client.provider = provider
                frame = await self.client.history("ABC",
                                                  start="2024-01-01", end="2024-01-02")
                self.assertTrue(frame.empty)
        with patch("findatrix.providers.yahoo_transport.get_text", new_callable=AsyncMock,
                   return_value=chart([])):
            self.client.provider = "yahoo"
            frame = await self.client.history("ABC",
                                              start="2024-01-06", end="2024-01-08")
            self.assertTrue(frame.empty)

    async def test_yahoo_chunks_and_timezone(self):
        raw = chart(["2024-01-01 15:30", "2024-01-02 15:30", "2024-01-03 15:30"],
                    "Asia/Tokyo")
        with (
            patch("findatrix.providers.yahoo_transport.get_text", new_callable=AsyncMock,
                  return_value=raw) as fetch,
        ):
            self.client.provider = "yahoo"
            frame = await self.client.history("AAPL",
                                              start="2024-01-02", end="2024-01-05")
        self.assertEqual(fetch.await_count, 2)
        self.assertEqual(fetch.await_args.args[0], "query1.finance.yahoo.com")
        self.assertEqual(list(frame.index.day), [2, 3, 4])
        self.assertEqual(list(frame["AdjClose"]), [19] * 3)
        self.assertEqual(list(frame["Close"]), [20, 21, 22])
        self.book.sheets.add.assert_not_called()

    def test_yahoo_url(self):
        parts = urlsplit(chart_url("^GSPC", date(2024, 1, 2), date(2024, 1, 5)))
        self.assertTrue(parts.path.endswith("/%5EGSPC"))
        params = parse_qs(parts.query)
        self.assertEqual(params["period1"], ["1704067200"])
        self.assertEqual(params["interval"], ["1d"])

    def test_yahoo_missing_adjustments(self):
        frame = parse_chart(chart(["2024-01-02 15:30"], adj=False),
                            date(2024, 1, 1), date(2024, 1, 3))
        self.assertTrue(frame["AdjClose"].isna().all())

    async def test_bad_json_does_not_touch_workbook(self):
        with (
            patch("findatrix.providers.yahoo_transport.get_text", new_callable=AsyncMock,
                  return_value="<html>"),
            self.assertRaisesRegex(DataError, "yahoo / AAPL"),
        ):
            self.client.provider = "yahoo"
            await self.client.history("AAPL",
                                      start="2024-01-01", end="2024-01-02")
        self.book.sheets.add.assert_not_called()

    async def test_excel_both_date_systems(self):
        for epoch in (25569, 24107):
            row = [epoch + 19724, 20, 21, 19, 20.5, 4000]
            self.sheet.__getitem__.return_value.options.return_value.get_value = AsyncMock(
                return_value=[row])
            with patch("findatrix.providers.excel.evaluate", new_callable=AsyncMock,
                       side_effect=[row[0], 1, epoch]) as fetch:
                frame = await self.client.history('XNAS:MSFT',
                                                  start="2024-01-02", end="2024-01-03")
            self.assertEqual(fetch.await_args_list[0].args[2],
                             '=STOCKHISTORY("XNAS:MSFT",DATE(2024,1,2),DATE(2024,1,2),0,0,0,2,3,4,1,5)')
            self.assertEqual(frame.index[0], pd.Timestamp("2024-01-02"))
            self.assertEqual(frame.iloc[0]["Close"], 20.5)
            self.assertTrue(frame["AdjClose"].isna().all())

    async def test_pending_read_and_error(self):
        cell = MagicMock()
        reader = AsyncMock(side_effect=["#BUSY!", None, "ok", "#VALUE!"])
        cell.options.return_value.get_value = reader
        with patch("findatrix.workbook.asyncio.sleep", new_callable=AsyncMock):
            self.assertEqual(await evaluate(self.book, cell, "=1", 2), "ok")
            with self.assertRaisesRegex(DataError, "#VALUE!"):
                await evaluate(self.book, cell, "=1", 2)

    async def test_timeout(self):
        cell = MagicMock()
        cell.options.return_value.get_value = AsyncMock(return_value=None)
        with patch("findatrix.workbook.monotonic", side_effect=[0, 2]):
            with self.assertRaisesRegex(DataError, "timed out"):
                await evaluate(self.book, cell, "=1", 1)


class ToyProvider:
    async def history(self, symbol, start, end):
        if symbol in ("FAIL", "ALSOFAIL"):
            raise DataError("History unavailable")
        if symbol == "EMPTY":
            return empty_prices()
        dates = ["2024-01-31", "2024-02-01", "2024-02-05"]
        if symbol == "B":
            dates.pop(1)
        return pd.DataFrame([[10+i, 12+i, 9+i, 11+i, None, 100] for i in range(len(dates))],
                            index=pd.to_datetime(dates),
                            columns=["Open", "High", "Low", "Close", "AdjClose", "Volume"])


class HistoryOrderTests(unittest.TestCase):
    def test_sync_history_order(self):
        client = Client(provider="fixture", providers={"fixture": ToyProvider()})
        fields = ["Close", "AdjClose", "Open", "High", "Low", "Volume"]
        for frequency in ("d", "w", "m"):
            dates = dict(start="2024-01-31", end="2024-02-06", frequency=frequency)
            with self.subTest(frequency=frequency):
                single = client.history("A", **dates)
                self.assertEqual(single.reset_index().columns.tolist(), ["Date", *fields])
                multi = client.history("B,A", **dates)
                self.assertEqual(multi.columns.tolist(), [(f, s) for f in fields for s in ("B", "A")])
                self.assertEqual(client.history("EMPTY", **dates).columns.tolist(), fields)


class ClientTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.client = AsyncClient(provider="fixture", providers={"fixture": ToyProvider()})
        self.bounds = {"start": "2024-01-31", "end": "2024-02-06"}

    async def test_history_alignment(self):
        frame = await self.client.history("B, A B", **self.bounds)
        self.assertEqual(frame.columns.names, ["Field", "Symbol"])
        self.assertEqual(list(frame["Close"].columns), ["B", "A"])
        self.assertTrue(pd.isna(frame.loc["2024-02-01", ("Close", "B")]))
        self.assertEqual(frame.loc["2024-02-01", ("Close", "A")], 12)

    async def test_write_history_exports_all_history_fields(self):
        target = MagicMock()
        target.sheet.book.flush = AsyncMock()
        frame = await self.client.history("B, A", **self.bounds)
        await self.client.write_history(frame, target=target)
        rows = target.value
        self.assertEqual(rows[0], ["Symbol", "Date", *FIELDS])
        self.assertEqual(rows[1], ["B", pd.Timestamp("2024-01-31"), 11, None, 10, 12, 9, 100])
        self.assertEqual(rows[2], ["B", pd.Timestamp("2024-02-01"), *([None] * 6)])
        self.assertEqual(rows[4][0], "A")
        target.sheet.book.flush.assert_awaited_once()

        single = await self.client.history("A", **self.bounds)
        await self.client.write_history(single, target=target, symbol="A")
        self.assertEqual(target.value[1][0], "A")

    async def test_write_price_exports_latest_quotes(self):
        target = MagicMock()
        target.sheet.book.flush = AsyncMock()
        prices = pd.DataFrame({"Price": [12.5, 42.0]}, index=pd.Index(["A", "B"], name="Symbol"))
        await self.client.write_price(prices, target=target)
        self.assertEqual(target.value, [["Symbol", "Price"], ["A", 12.5], ["B", 42.0]])
        await self.client.write_price(prices, target=target, retrieved_on="2024-02-05")
        day = date(2024, 2, 5)
        self.assertEqual(target.value, [["Symbol", "Date", "Price"], ["A", day, 12.5], ["B", day, 42.0]])
        await self.client.write_price(prices.loc[["A"]], target=target, retrieved_on=day)
        self.assertEqual(target.value, [["Symbol", "Date", "Price"], ["A", day, 12.5]])

    async def test_write_info_exports_fields_and_nested_values(self):
        target = MagicMock()
        target.sheet.book.flush = AsyncMock()
        data = {"Price": 12.5, "Details": {"venues": ["Nasdaq"]}, "Missing": None}
        await self.client.write_info(data, target=target)
        self.assertEqual(target.value, [
            ["Field", "Value"], ["Price", 12.5],
            ["Details", '{"venues": ["Nasdaq"]}'], ["Missing", None],
        ])
        target.sheet.book.flush.assert_awaited_once()

    async def test_write_financials_supports_both_orientations(self):
        target = MagicMock()
        target.sheet.book.flush = AsyncMock()
        dates = pd.DatetimeIndex(["2024-12-31", "2025-12-31"], name="Date")
        data = pd.DataFrame({"TotalRevenue": [10, 12], "NetIncome": [2, None]}, index=dates)
        original = data.copy()

        await self.client.write_financials(data, target=target)
        pd.testing.assert_frame_equal(target.value, original.T)
        await self.client.write_financials(data, target=target, transpose=False)
        pd.testing.assert_frame_equal(target.value, original)
        pd.testing.assert_frame_equal(data, original)
        self.assertEqual(target.sheet.book.flush.await_count, 2)

    async def test_history_collect_partial_failure(self):
        frame, errors = await self.client.history("B FAIL A FAIL", on_error=" CoLLeCt ",
                                                   **self.bounds)
        expected = await self.client.history("B A", **self.bounds)
        pd.testing.assert_frame_equal(frame, expected)
        self.assertEqual(list(errors), ["FAIL"])
        self.assertIsInstance(errors["FAIL"], DataError)
        self.assertIn("History unavailable", str(errors["FAIL"]))
        with self.assertRaisesRegex(DataError, "History unavailable"):
            await self.client.history("B FAIL A", **self.bounds)

    async def test_history_collect_all_failed(self):
        frame, errors = await self.client.history("FAIL ALSOFAIL", on_error="collect", **self.bounds)
        self.assertEqual(frame.shape, (0, 0))
        self.assertEqual(frame.columns.names, ["Field", "Symbol"])
        pd.testing.assert_index_equal(frame.index, pd.DatetimeIndex([], name="Date"))
        self.assertEqual(list(errors), ["FAIL", "ALSOFAIL"])

    async def test_history_collect_without_errors(self):
        frame, errors = await self.client.history(["A", " A "], on_error="collect", **self.bounds)
        self.assertEqual(list(frame.columns), list(FIELDS))
        pd.testing.assert_frame_equal(frame, await self.client.history("A", **self.bounds))
        self.assertEqual(errors, {})
        with self.assertRaisesRegex(ValueError, "on_error"):
            await self.client.history("A", on_error="ignore", **self.bounds)

    async def test_weekly_ohlcv(self):
        frame = await self.client.history("A", frequency="w", **self.bounds)
        self.assertEqual(list(frame.index.day), [29, 5])
        self.assertEqual(list(frame.iloc[0][["Open", "High", "Low", "Close", "Volume"]]),
                         [10, 13, 9, 12, 200])
        self.assertTrue(frame["AdjClose"].isna().all())

    async def test_monthly_and_empty(self):
        frame = await self.client.history("A", frequency="m", **self.bounds)
        self.assertEqual(list(frame.index.day), [1, 1])
        self.assertEqual(list(frame.Volume), [100, 200])
        empty = await self.client.history("EMPTY", **self.bounds)
        self.assertEqual(empty.shape, (0, 6))

    async def test_history_rejects_unsupported_frequencies(self):
        for frequency in ("wk", "mo", "1d", "1wk", "1mo"):
            with self.subTest(frequency=frequency), self.assertRaisesRegex(ValueError, "frequency must be d, w or m"):
                await self.client.history("A", frequency=frequency, **self.bounds)

    async def test_validation(self):
        with self.assertRaisesRegex(TypeError, "provider"):
            await self.client.history("A", provider="missing", **self.bounds)
        for kwargs in ({"frequency": "1h"}, {"end": "2024-01-01"}):
            with self.assertRaises(ValueError):
                await self.client.history("A", **(self.bounds | kwargs))


class PriceTests(unittest.IsolatedAsyncioTestCase):
    async def test_default_providers_and_reset(self):
        client = AsyncClient(alpaca_api_key="key", alpaca_api_secret="secret")
        alpaca = client.providers["alpaca"]
        edgar = client.providers["edgar"]
        yahoo = client.providers["yahoo"]
        with (
            patch.object(alpaca, "price", AsyncMock(return_value=42)),
            patch.object(edgar, "financials", AsyncMock(return_value=pd.DataFrame({"Revenue": [10]}))),
            patch.object(edgar, "filings", AsyncMock(return_value=[])) as filings,
            patch.object(yahoo, "price", AsyncMock(return_value=43)),
        ):
            self.assertEqual((await client.price("AAPL")).at["AAPL", "Price"], 42)
            self.assertEqual((await client.financials("AAPL")).at[0, "Revenue"], 10)
            self.assertTrue((await client.filings("AAPL")).empty)
            filings.assert_awaited_once_with("AAPL", start=None, end=None, forms="all")
            client.provider = "yahoo"
            self.assertEqual((await client.price("AAPL")).at["AAPL", "Price"], 43)
            client.provider = None
            self.assertEqual((await client.price("AAPL")).at["AAPL", "Price"], 42)

    async def test_price_reuses_symbol_order_and_provider_selection(self):
        yahoo = MagicMock()
        yahoo.price = AsyncMock(side_effect=[23.75, 42])
        client = AsyncClient(providers={"yahoo": yahoo})
        client.provider = "yahoo"
        frame = await client.price(" MSFT, AAPL MSFT ")
        expected = pd.DataFrame({"Price": [23.75, 42.0]},
                                index=pd.Index(["MSFT", "AAPL"], name="Symbol"))
        pd.testing.assert_frame_equal(frame, expected)
        self.assertEqual([args.args for args in yahoo.price.await_args_list], [("MSFT",), ("AAPL",)])

    async def test_price_single_unique_symbol_returns_one_row(self):
        yahoo = MagicMock()
        yahoo.price = AsyncMock(return_value=42)
        client = AsyncClient(provider="yahoo", providers={"yahoo": yahoo})
        frame = await client.price([" AAPL ", "AAPL"])
        expected = pd.DataFrame({"Price": [42.0]}, index=pd.Index(["AAPL"], name="Symbol"))
        pd.testing.assert_frame_equal(frame, expected)
        yahoo.price.assert_awaited_once_with("AAPL")

    def test_yahoo_proxy_assignment_and_reset(self):
        client = AsyncClient(yahoo_proxy=None)
        other = AsyncClient()
        default = other.yahoo_proxy
        self.assertIsNone(client.yahoo_proxy)
        client.yahoo_proxy = "https://example.com/prefix"
        for invalid in ("http://example.com", "https://example.com:bad", "https://example.com/#"):
            with self.assertRaises(ValueError):
                client.yahoo_proxy = invalid
        self.assertEqual(client.yahoo_proxy, "https://example.com/prefix")
        self.assertEqual(other.yahoo_proxy, default)
        client.yahoo_proxy = None
        self.assertIsNone(client.yahoo_proxy)
        client.reset_yahoo_proxy()
        self.assertEqual(client.yahoo_proxy, default)

    def test_sync_client_explicit_provider_and_reset(self):
        for default, expected in ((None, 42), ("yahoo", 43)):
            with self.subTest(provider=default):
                alpaca = MagicMock(price=AsyncMock(return_value=42))
                yahoo = MagicMock(price=AsyncMock(return_value=43))
                client = Client(provider=default, providers={"alpaca": alpaca, "yahoo": yahoo})
                self.assertEqual(client.price("AAPL").at["AAPL", "Price"], expected)
                client.provider = None
                self.assertEqual(client.price("AAPL").at["AAPL", "Price"], 42)

    async def test_common_price_api(self):
        book = MagicMock()
        book.flush = AsyncMock()
        client = AsyncClient(provider="excel", providers={"excel": ExcelProvider(book, stock_cells={"AAPL": ("Don's Stocks", "B2")})})
        raw = '{"chart":{"result":[{"meta":{"regularMarketPrice":23.75}}],"error":null}}'
        with (
            patch("findatrix.providers.yahoo_transport.get_text", new_callable=AsyncMock, return_value=raw),
        ):
            client.provider = "yahoo"
            quote = await client.price("AAPL")
            self.assertEqual(quote.at["AAPL", "Price"], 23.75)
        client.provider = "excel"
        with patch("findatrix.providers.excel.evaluate", new_callable=AsyncMock,
                   return_value=23.5) as fetch:
            quote = await client.price("AAPL")
            self.assertEqual(quote.at["AAPL", "Price"], 23.5)
            self.assertEqual(fetch.await_args.args[2], """=FIELDVALUE('Don''s Stocks'!B2,"Price")""")
        with self.assertRaisesRegex(DataError, "linked Stocks cell"):
            await client.fields("SPY", "Price")
