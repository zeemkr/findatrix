from datetime import date, datetime
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

import pandas as pd

from findatrix import AsyncClient, DataError, Client, udfs
from findatrix.providers.alpaca import AlpacaProvider
from findatrix.providers.sec_edgar import SecEdgarProvider


def day(n):
    return date(2024, 1, n)


def split(symbol, ex, old, new):
    return dict(symbol=symbol, ex_date=day(ex).isoformat(), old_rate=old, new_rate=new)


class MarketCapTests(IsolatedAsyncioTestCase):
    async def test_missing_credentials_and_empty_results(self):
        with patch.dict("os.environ", {"FD_ERROR_MODE": "message"}, clear=True):
            for fn in (udfs.splits, udfs.marketcap):
                guide = dict(await fn("A", day(1), day(5)))
                self.assertIn("FD_ALPACA_API_KEY", guide["Settings"])
        with (patch.object(AlpacaProvider, "_bars", return_value=[]),
              patch.object(SecEdgarProvider, "shares") as shares):
            rows = await udfs.marketcap("A", day(6), day(8))
            self.assertEqual(rows, [["Symbol", "Date", "MarketCap", "Close", "Shares"]])
            shares.assert_not_awaited()

    async def test_no_disclosures_keeps_closes(self):
        with (patch.object(AlpacaProvider, "closes", return_value={day(3): 34}),
              patch.object(AlpacaProvider, "splits") as splits,
              patch.object(SecEdgarProvider, "shares", return_value=[])):
            frame = await AsyncClient(provider="alpaca").marketcap("A", day(2), day(5))
            self.assertTrue(frame.MarketCap.isna().all())
            self.assertEqual(frame.Close.tolist(), [34])
            splits.assert_not_awaited()

    async def test_paginated_splits_filter_on_ex_date(self):
        client = AsyncClient(provider="alpaca")
        pages = [
            {"corporate_actions": {"forward_splits": [split("A", 2, 1, 4), split("B", 6, 1, 2)]},
             "next_page_token": "another"},
            {"corporate_actions": {"reverse_splits": [split("B", 4, 10, 1)]}},
        ]
        with patch.object(AlpacaProvider, "_request", side_effect=pages) as request:
            result = await client.splits("b,A,B", "2024-01-02", day(6))
        self.assertEqual(result.Symbol.tolist(), ["B", "A"])
        self.assertEqual(result.Factor.tolist(), [0.1, 4])
        first, second = [parse_qs(urlsplit(c.args[0]).query) for c in request.await_args_list]
        self.assertEqual(first["symbols"], ["B,A"])
        self.assertEqual(first["types"], ["forward_split,reverse_split"])
        self.assertEqual(second["page_token"], ["another"])

    async def test_invalid_split_fails_instead_of_mispricing(self):
        payload = {"corporate_actions": {"forward_splits": [split("A", 2, 0, 2)]}}
        with patch.object(AlpacaProvider, "_request", return_value=payload):
            with self.assertRaisesRegex(DataError, "split record"):
                await AsyncClient().splits("A", day(1), day(5))

    async def test_share_facts(self):
        def fact(end, filed, val):
            return dict(end=day(end).isoformat(), filed=day(filed).isoformat(), val=val)

        facts = {"dei": {"EntityCommonStockSharesOutstanding": {"units": {"shares": [
            fact(3, 4, 120), fact(3, 4, 120), fact(9, 10, 100)]}}},
            "us-gaap": {"CommonStockSharesOutstanding": {"units": {"shares": [
                fact(2, 4, 115), fact(1, 8, 110), fact(6, 8, 125)]}}}}
        with (patch.object(SecEdgarProvider, "_resolve_cik", return_value="123"),
              patch.object(SecEdgarProvider, "_fetch", return_value={"facts": facts}) as fetch):
            frame = await AsyncClient().shares(["a", "B"], day(3), day(9))
        self.assertEqual(frame.Shares.tolist(), [120, 125, 120, 125])
        self.assertEqual(frame.FilingDate.dt.day.tolist(), [4, 8, 4, 8])
        self.assertTrue(fetch.await_args.args[0].endswith("CIK0000000123.json"))

    async def test_marketcap_no_lookahead_or_double_adjustment(self):
        # The Jan 2 split predates the price window. A newer report already
        # reflects it, and the Jan 5 reverse split must apply exactly once.
        reports = [(day(1), 100, day(2)), (day(2), 390, day(3)), (day(1), 99, day(4))]
        events = {("A", day(2)): (1, 4), ("A", day(5)): (10, 1)}
        bars = [{"t": f"2024-01-0{i}T05:00:00Z", "c": price}
                for i, price in [(3, 10), (4, 11), (5, 110)]]
        with (patch.object(AlpacaProvider, "_bars", return_value=bars) as fetch,
              patch.object(AlpacaProvider, "splits", return_value=events) as splits,
              patch.object(SecEdgarProvider, "shares", side_effect=[reports, [(day(2), 10, day(4))]])):
            rows = await udfs.marketcap([["a", "A"], ["b", ""]], 45294, 45297)
        self.assertEqual(rows[0], ["Symbol", "Date", "MarketCap", "Close", "Shares"])
        self.assertEqual([r[2] for r in rows[1:]], [4000, 4290, 4290, None, None, 1100])
        self.assertEqual(rows[4][3:], [10, None])
        self.assertEqual([r[0] for r in rows[1:]], list("AAABBB"))
        self.assertEqual([c.args[-1] for c in fetch.await_args_list], ["raw", "raw"])
        splits.assert_awaited_once_with(["A", "B"], day(1), day(6))
        self.assertEqual(AsyncClient._plot_columns(pd.DataFrame(rows[1:], columns=rows[0]), None), ["MarketCap"])

    async def test_incomplete_day(self):
        ny = ZoneInfo("America/New_York")
        provider = AlpacaProvider()
        with (patch.object(provider, "_history_window", return_value=(
                datetime(2024, 1, 3, tzinfo=ny), datetime(2024, 1, 3, 15, 59, tzinfo=ny), ny)),
              patch.object(provider, "_bars") as fetch):
            self.assertEqual(await provider.closes("A", day(3), day(4)), {})
            fetch.assert_not_awaited()

    async def test_excel_and_validation(self):
        for name in ("splits", "shares", "marketcap"):
            with self.assertRaisesRegex(ValueError, "precede"):
                await getattr(AsyncClient(), name)("A", day(2), day(2))
            with self.assertRaisesRegex(DataError, "does not support"):
                await getattr(AsyncClient(provider="yahoo"), name)("A", day(1), day(2))
            with patch.object(AsyncClient, name, return_value=pd.DataFrame(columns=["Symbol", "Date"])) as fn:
                result = await getattr(udfs, name)([["a", "c"], ["b", "d"]], 45292, 45294)
                fn.assert_awaited_once_with(["a", "b", "c", "d"], day(1), day(3))
                self.assertEqual(result, [["Symbol", "Date"]])


class SyncTests(TestCase):
    def test_delegation(self):
        for name in ("shares", "splits", "marketcap"):
            with patch.object(AsyncClient, name, new_callable=AsyncMock) as method:
                result = getattr(Client(), name)("A,B", start=day(1), end=day(5))
                method.assert_awaited_once_with("A,B", day(1), day(5))
                self.assertIs(result, method.return_value)
