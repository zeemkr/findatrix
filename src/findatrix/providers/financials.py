"""Financial statement retrieval through the Yahoo transport."""
from datetime import date, datetime, timedelta, timezone
import json
import re
from urllib.parse import quote, urlencode

import pandas as pd

from .yahoo_transport import DEFAULT_YAHOO_PROXY, yahoo_transport
from .base import DataError

# Conventional accounting measures; Yahoo identifiers are transport keys.
STATEMENTS = {
    'income': (
        'TotalRevenue', 'CostOfRevenue', 'GrossProfit',
        'ResearchAndDevelopment', 'SellingGeneralAndAdministration',
        'OperatingExpense', 'OperatingIncome', 'InterestIncome',
        'InterestExpense', 'PretaxIncome', 'TaxProvision', 'NetIncome',
        'BasicEPS', 'DilutedEPS', 'BasicAverageShares', 'DilutedAverageShares',
        'EBIT', 'EBITDA',
    ),
    'balance_sheet': (
        'TotalAssets', 'CurrentAssets', 'TotalNonCurrentAssets',
        'CashAndCashEquivalents', 'Receivables', 'Inventory', 'NetPPE',
        'TotalLiabilitiesNetMinorityInterest', 'CurrentLiabilities',
        'TotalNonCurrentLiabilitiesNetMinorityInterest', 'StockholdersEquity',
        'TotalDebt', 'NetDebt', 'WorkingCapital',
    ),
    'cash_flow': (
        'OperatingCashFlow', 'InvestingCashFlow', 'FinancingCashFlow',
        'CapitalExpenditure', 'FreeCashFlow', 'CashDividendsPaid',
        'RepurchaseOfCapitalStock', 'ChangesInCash', 'BeginningCashPosition',
        'EndCashPosition',
    ),
}
FREQUENCIES = {'annual', 'quarterly', 'trailing'}
ROOT = 'https://query2.finance.yahoo.com/ws/fundamentals-timeseries/v1/finance/timeseries/'


def _day(value):
    return date.fromisoformat(value) if isinstance(value, str) else value


def statement_dates(start, end):
    end = _day(end) if end is not None else datetime.now(timezone.utc).date() + timedelta(days=1)
    start = _day(start) if start is not None else end - timedelta(days=366 * 6)
    if type(start) is not date or type(end) is not date or start >= end:
        raise ValueError('Use ISO dates or date objects with start before end')
    return start, end


def _epoch(day):
    return int(datetime(day.year, day.month, day.day, tzinfo=timezone.utc).timestamp())


def _request_url(symbol, key, start, end):
    query = urlencode([('symbol', symbol), ('type', key),
                       ('period1', _epoch(start)), ('period2', _epoch(end))])
    return ROOT + quote(symbol, safe='') + '?' + query


def _observations(raw, key, start, end):
    """Yield date/value pairs for exactly one requested measure."""
    try:
        envelope = json.loads(raw)['timeseries']
        if envelope.get('error'):
            raise DataError(f"Yahoo financials: {envelope['error']}")
        for series in envelope['result'] or ():
            for point in series.get(key) or ():
                if point is None:
                    continue
                day = date.fromisoformat(point['asOfDate'])
                number = (point.get('reportedValue') or {}).get('raw')
                if start <= day < end and isinstance(number, (int, float)) and not isinstance(number, bool):
                    yield day, number
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise DataError(f'Unexpected Yahoo response for {key}: {exc}') from exc


async def retrieve_financials(book, symbol, timeout, *, statement='income',
                              frequency='annual', start=None, end=None, fields=None,
                              proxy=DEFAULT_YAHOO_PROXY, worksheet=False, use_webservice=False):
    """Return dates as rows, measures as columns, in original reported units."""
    if statement not in STATEMENTS:
        raise ValueError('statement must be income, balance_sheet or cash_flow')
    if frequency not in FREQUENCIES:
        raise ValueError('frequency must be annual, quarterly or trailing')
    if statement == 'balance_sheet' and frequency == 'trailing':
        raise ValueError('balance_sheet frequency must be annual or quarterly')
    if not isinstance(symbol, str) or not symbol.strip() or len(symbol.split()) != 1 or ',' in symbol:
        raise ValueError('Supply one symbol')
    symbol = symbol.strip()
    start, end = statement_dates(start, end)
    selected = STATEMENTS[statement] if fields is None else ((fields,) if isinstance(fields, str) else tuple(fields))
    if not selected or any(not isinstance(x, str) or not re.fullmatch('[A-Za-z][A-Za-z0-9]{0,149}', x) for x in selected):
        raise ValueError('Supply unprefixed Yahoo field identifiers')
    selected = list(dict.fromkeys(selected))
    records = []
    async with yahoo_transport(book, timeout, proxy, worksheet=worksheet, use_webservice=use_webservice) as fetch:
        # One measure per request, with bounded date windows to limit cell size.
        for field in selected:
            key = frequency + field
            left = start
            while left < end:
                right = min(left + timedelta(days=366 * 2), end)
                url = _request_url(symbol, key, left, right)
                raw = await fetch(url)
                records.extend((day, field, value) for day, value in _observations(raw, key, left, right))
                left = right
    if not records:
        return pd.DataFrame(index=pd.DatetimeIndex([], name='Date'), columns=selected, dtype=float)
    table = pd.DataFrame(records, columns=['Date', 'Measure', 'Value'])
    table['Date'] = pd.to_datetime(table['Date'])
    table = table.drop_duplicates(['Date', 'Measure'], keep='last')
    result = table.pivot(index='Date', columns='Measure', values='Value')
    return result.reindex(columns=selected).sort_index().rename_axis(columns=None)
