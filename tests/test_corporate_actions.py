import json
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from findatrix import AsyncClient, DataError, Client, udfs
from findatrix.providers.alpaca import AlpacaProvider


CASH = dict(symbol="A", ex_date="2024-01-01", rate=0.25, payable_date="2024-02-01",
            process_date="2023-12-30", special=False)
STOCK = dict(symbol="B", ex_date="2024-01-02", rate=0.05)
PAGE = {"corporate_actions": {"cash_dividends": [CASH], "stock_dividends": [STOCK]}}
DATES = ("2024-01-01", "2024-02-01")


class CorporateActionTests(IsolatedAsyncioTestCase):
    async def test_dividend_pages_and_dates(self):
        second = {"corporate_actions": {"cash_dividends": [
            dict(CASH, ex_date=DATES[1]), dict(CASH, special=True, rate=1)]}}
        with patch.object(AlpacaProvider, "_request", side_effect=[
                dict(PAGE, next_page_token="next"), second]) as request:
            result = await AsyncClient().dividends("b,A,b", *DATES)
        first, last = [parse_qs(urlsplit(c.args[0]).query) for c in request.await_args_list]
        self.assertEqual(first["types"], ["cash_dividend,stock_dividend"])
        self.assertEqual(first["symbols"], ["B,A"])
        self.assertEqual(last["page_token"], ["next"])
        self.assertEqual(result.Symbol.tolist(), ["B", "A", "A"])
        self.assertEqual(result.StockRate[0], 0.05)
        self.assertEqual(result.Amount[1:].tolist(), [0.25, 1])
        self.assertEqual(result.PaymentDate[1].month, 2)

    async def test_actions_all_types(self):
        groups = dict(PAGE["corporate_actions"],
                      name_changes=[dict(old_symbol="A", new_symbol="C", process_date="2024-01-08")],
                      cash_mergers=[dict(acquiree_symbol="B", acquirer_symbol="C",
                                         effective_date="2024-01-03", rate=50)],
                      forward_splits=[dict(symbol="B", ex_date=DATES[1], old_rate=1, new_rate=2)])
        with patch.object(AlpacaProvider, "_request", return_value={"corporate_actions": groups}) as req:
            result = await AsyncClient().actions(["C", "A", "B"], *DATES)
        self.assertNotIn("types", parse_qs(urlsplit(req.await_args.args[0]).query))
        self.assertEqual(result.Symbol.tolist(), ["C", "C", "A", "A", "B", "B"])
        self.assertEqual(result.Action.tolist(), ["cash_merger", "name_change", "cash_dividend",
                                                 "name_change", "stock_dividend", "cash_merger"])
        self.assertEqual(json.loads(result.Details[0])["acquiree_symbol"], "B")

    async def test_excel_range_and_blanks(self):
        for method in (udfs.actions, udfs.dividends):
            with patch.object(AlpacaProvider, "_request", return_value=PAGE) as req:
                header, b, a = await method([["B", "A"], ["A", "B"]], 45292, 45323)
            self.assertEqual((b[0], a[0]), ("B", "A"))
            self.assertIn("symbols=B%2CA", req.await_args.args[0])
            if "Amount" in header:
                self.assertIsNone(b[header.index("Amount")])
                self.assertIsNone(a[header.index("DeclarationDate")])
            with patch.dict("os.environ", {"FD_ERROR_MODE": "message"}, clear=True):
                self.assertIn("FD_ALPACA_API_KEY", dict(await method("A", *DATES))["Settings"])

    async def test_bad_rate_and_repeated_page(self):
        bad = {"corporate_actions": {"cash_dividends": [dict(CASH, rate="nan")]}}
        with patch.object(AlpacaProvider, "_request", return_value=bad):
            with self.assertRaises(DataError):
                await AsyncClient().dividends("A", *DATES)
        with patch.object(AlpacaProvider, "_request", return_value=dict(PAGE, next_page_token="x")):
            with self.assertRaisesRegex(DataError, "page token"):
                await AsyncClient().actions("A", *DATES)


class SyncActionsTests(TestCase):
    def test_multiple_batches_empty(self):
        client = Client(provider="alpaca")
        for method in (client.actions, client.dividends):
            with patch.object(AlpacaProvider, "_request", return_value={"corporate_actions": {}}) as req:
                result = method([f"T{i}" for i in range(51)], *DATES)
            self.assertEqual(req.await_count, 2)
            self.assertTrue(result.empty)
            self.assertEqual(result.columns[0], "Symbol")
