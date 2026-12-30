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
        """Accept the same provider configuration as Client."""
        self._client = Client(provider=provider, **options)

    @property
    def provider(self) -> str | None:
        """Selected provider, or None for method-specific defaults."""
        return self._client.provider

    @provider.setter
    def provider(self, value: str | None):
        self._client.provider = value

    def price(self, symbol):
        """Return latest prices in a DataFrame indexed by symbol."""
        return _run(self._client.price, symbol)

    def snapshot(self, symbols):
        """Return a watchlist with market prices and per-symbol status."""
        return _run(self._client.snapshot, symbols)

    def history(self, symbol, *, start, end, frequency="d", on_error="raise"):
        """Return historical prices for the requested date range."""
        return _run(self._client.history, symbol, start=start, end=end, frequency=frequency,
                    on_error=on_error)

    def dividends(self, symbols, start, end):
        """List Alpaca cash and stock dividends by ex-date. End is exclusive."""
        return _run(self._client.dividends, symbols, start, end)

    def actions(self, symbols, start, end):
        """List all Alpaca corporate actions by event date. End is exclusive."""
        return _run(self._client.actions, symbols, start, end)

    def splits(self, symbols, start, end):
        """List Alpaca forward and reverse splits by ex-date. End is exclusive."""
        return _run(self._client.splits, symbols, start, end)

    def shares(self, symbols, start, end):
        """List SEC EDGAR shares outstanding by measurement date. End is exclusive."""
        return _run(self._client.shares, symbols, start, end)

    def marketcap(self, symbols, start, end):
        """Estimate daily market cap from Alpaca closes, splits and prior EDGAR filings. End is exclusive."""
        return _run(self._client.marketcap, symbols, start, end)

    def fields(self, symbol, names=None):
        """Return instrument metadata from the selected provider."""
        return _run(self._client.fields, symbol, names)

    def field_names(self, symbol):
        """Return the metadata field names for the instrument."""
        return _run(self._client.field_names, symbol)

    def returns(self, fd, column, display_name, type="arith"):
        """Calculate aligned returns from history data without provider requests."""
        return _run(self._client.returns, fd, column, display_name, type)

    def plot(self, fd, column=None):
        """Return a Matplotlib figure for a numeric column, grouped by symbol."""
        return _run(self._client.plot, fd, column)

    def financials(self, symbol, *, statement="income", frequency="a",
                   start=None, end=None, fields=None):
        """Return financial statement observations with one row per date."""
        return _run(self._client.financials, symbol, statement=statement, frequency=frequency,
                    start=start, end=end, fields=fields)

    def filings(self, symbol, forms="all", start=None, end=None):
        """Return matching SEC EDGAR filings as a DataFrame, newest first."""
        return _run(self._client.filings, symbol, start=start, end=end, forms=forms)

    def fred(self, series_ids, start=None, end=None, frequency="native"):
        """Return FRED series aligned on the union of observation dates."""
        return _run(self._client.fred, series_ids, start, end, frequency)

    def fred_info(self, series_id):
        """Return the public FRED metadata for one series."""
        return _run(self._client.fred_info, series_id)
