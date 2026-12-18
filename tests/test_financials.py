import json
from contextlib import asynccontextmanager
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
import pandas as pd

from findatrix import Client
from findatrix.providers import financials as f
from findatrix.providers import yahoo_transport

class FinancialTests(IsolatedAsyncioTestCase):
    async def test_statement_defaults_through_client(self):
        @asynccontextmanager
        async def transport(book, timeout, proxy, *, worksheet, use_webservice):
            async def fetch(url):
                key = parse_qs(urlsplit(url).query)['type'][0]
                calls.append(key)
                rows = [{'asOfDate': '2024-12-31', 'reportedValue': {'raw': 42}}]
                return json.dumps({'timeseries': {'error': None, 'result': [{key: rows}]}})
            yield fetch

        client = Client(object())
        cases = (
            ('balance_sheet', 'quarterly', 'TotalAssets'),
            ('cash_flow', 'trailing', 'OperatingCashFlow'),
        )
        with patch.object(f, 'yahoo_transport', transport):
            for statement, frequency, first_field in cases:
                with self.subTest(statement=statement):
                    calls = []
                    result = await client.financials(
                        'AAPL', statement=statement, frequency=frequency, provider='yahoo',
                        start='2024-01-01', end='2025-01-01',
                    )
                    self.assertEqual(list(result.columns), list(f.STATEMENTS[statement]))
                    self.assertEqual(calls, [frequency + field for field in result.columns])
                    self.assertEqual(calls[0], frequency + first_field)
                    self.assertIsInstance(result.index, pd.DatetimeIndex)
                    self.assertEqual(result.index.name, 'Date')
                    self.assertEqual(result.index.tolist(), [pd.Timestamp('2024-12-31')])
                    self.assertEqual(result.iloc[0][first_field], 42)

    async def test_balance_sheet_rejects_trailing(self):
        with self.assertRaisesRegex(ValueError, 'annual or quarterly'):
            await f.retrieve_financials(None, 'AAPL', 1,
                                        statement='balance_sheet', frequency='trailing')

    async def test_retrieval(self):
        calls = []
        @asynccontextmanager
        async def scratch(book):
            yield {'A1': object()}
        async def evaluate(book, cell, formula, timeout):
            key = parse_qs(urlsplit(formula.split('"')[1]).query)['type'][0]
            calls.append(key)
            return json.dumps({'timeseries': {'error': None, 'result': [{key: [None,
                {'asOfDate': '2024-12-31', 'reportedValue': {'raw': 0}},
                {'asOfDate': '2025-12-31', 'reportedValue': {'raw': 42}}]}]}})

        with (
            patch.object(yahoo_transport, 'office_platform', return_value='PC'),
            patch.object(yahoo_transport, 'scratch', scratch),
            patch.object(yahoo_transport, 'evaluate', evaluate),
        ):
            result = await f.retrieve_financials(object(), 'AAPL', 1, frequency='quarterly',
                start='2024-01-01', end='2026-01-01', fields=['TotalRevenue', 'NetIncome'], use_webservice=True)
        self.assertEqual(result.shape, (2, 2))
        self.assertEqual(result.iloc[:, 0].tolist(), [0, 42])
        self.assertEqual(calls, ['quarterlyTotalRevenue', 'quarterlyNetIncome'])

    async def test_invalid_frequency(self):
        with self.assertRaises(ValueError):
            await f.retrieve_financials(None, 'AAPL', 1, frequency='daily')

    async def test_api_error(self):
        from datetime import date
        with self.assertRaises(f.DataError):
            list(f._observations('{"timeseries":{"error":{"code":"Unauthorized"}}}',
                                 'annualNetIncome', date(2024,1,1), date(2026,1,1)))
