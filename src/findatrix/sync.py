"""Blocking access to Findatrix's workbook-independent providers."""

import asyncio

from .core import Client


def _run(method, *args, **kwargs):
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        pass
    else:
        raise RuntimeError("SyncClient needs a blocking Python context. Use await with Client here.")
    return asyncio.run(method(*args, **kwargs))


class SyncClient:
    """Read financial data from desktop Python without awaiting each call."""

    def __init__(self, *, provider=None, **options):
        """Accept the same provider configuration as a workbook-free Client."""
        self._client = Client(provider=provider, **options)

    def price(self, symbol, *, provider=None):
        """Return latest prices in a DataFrame indexed by symbol."""
        return _run(self._client.price, symbol, provider=provider)

    def snapshot(self, symbols, *, provider=None):
        """Return a watchlist with market prices and per-symbol status."""
        return _run(self._client.snapshot, symbols, provider=provider)

    def history(self, symbol, *, start, end, interval="d", provider=None, on_error="raise"):
        """Return historical prices for the requested date range."""
        return _run(self._client.history, symbol, start=start, end=end, interval=interval,
                    provider=provider, on_error=on_error)

    def fields(self, symbol, names=None, *, provider=None):
        """Return instrument metadata from the selected provider."""
        return _run(self._client.fields, symbol, names, provider=provider)

    def field_names(self, symbol, *, provider=None):
        """Return the metadata field names for the instrument."""
        return _run(self._client.field_names, symbol, provider=provider)

    def returns(self, fd, column, display_name, type="arith"):
        """Calculate aligned returns from history data without provider requests."""
        return _run(self._client.returns, fd, column, display_name, type)

    def plot(self, fd, column=None):
        """Return a Matplotlib figure for a numeric column, grouped by symbol."""
        return _run(self._client.plot, fd, column)

    def financials(self, symbol, *, statement="income", frequency="annual",
                   start=None, end=None, fields=None, provider=None):
        """Return financial statement observations with one row per date."""
        return _run(self._client.financials, symbol, statement=statement, frequency=frequency,
                    start=start, end=end, fields=fields, provider=provider)

    def filings(self, symbol, types="all", start=None, end=None, *, provider=None):
        """Return matching SEC EDGAR filings as a DataFrame, newest first."""
        return _run(self._client.filings, symbol, start=start, end=end, types=types,
                    provider=provider)

    def fred(self, series_ids, start=None, end=None, frequency="native"):
        """Return FRED series aligned on the union of observation dates."""
        return _run(self._client.fred, series_ids, start, end, frequency)

    def fred_info(self, series_id):
        """Return the public FRED metadata for one series."""
        return _run(self._client.fred_info, series_id)
