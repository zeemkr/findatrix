"""Synchronous access to Findatrix providers and Studio workbook exports."""

import asyncio
from importlib import import_module
from inspect import CORO_CREATED, getcoroutinestate
import sys

from .core import AsyncClient


_PYODIDE_ERROR = (
    "Synchronous calls require pyodide.ffi.run_sync and a JSPI-enabled calling context. "
    "Use await with AsyncClient or AsyncSymbol here."
)


def _run_pyodide(method, *args, **kwargs):
    try:
        run_sync = getattr(import_module("pyodide.ffi"), "run_sync", None)
    except ImportError as exc:
        raise RuntimeError(_PYODIDE_ERROR) from exc
    if not callable(run_sync):
        raise RuntimeError(_PYODIDE_ERROR)

    coro = method(*args, **kwargs)
    try:
        return run_sync(coro)
    except Exception as exc:
        # An unsupported calling context rejects the coroutine before it starts.
        # Preserve exceptions from the provider once execution has begun.
        if getcoroutinestate(coro) == CORO_CREATED:
            coro.close()
            raise RuntimeError(_PYODIDE_ERROR) from exc
        raise


def _run(method, *args, **kwargs):
    if sys.platform == "emscripten":
        return _run_pyodide(method, *args, **kwargs)
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        pass
    else:
        raise RuntimeError("Use a blocking Python context or await with AsyncClient or AsyncSymbol.")
    return asyncio.run(method(*args, **kwargs))


class Client:
    """Call AsyncClient synchronously in desktop scripts and compatible Pyodide hosts."""

    def __init__(self, *, provider=None, **options):
        """Accept the same provider configuration as AsyncClient."""
        self._client = AsyncClient(provider=provider, **options)

    @property
    def provider(self) -> str | None:
        """Selected provider, or None for method-specific defaults."""
        return self._client.provider

    @provider.setter
    def provider(self, value: str | None):
        self._client.provider = value

    @property
    def providers(self):
        """Live provider registry, including the configurable Excel provider."""
        return self._client.providers

    @property
    def yahoo_proxy(self):
        """Return the Yahoo CORS proxy URL, or None when disabled."""
        return self._client.yahoo_proxy

    @yahoo_proxy.setter
    def yahoo_proxy(self, proxy):
        self._client.yahoo_proxy = proxy

    def reset_yahoo_proxy(self):
        """Reload the configured Yahoo proxy for this client."""
        self._client.reset_yahoo_proxy()

    def write_price(self, data, *, target, retrieved_on=None):
        """Write price rows with an optional retrieval date to a Studio range."""
        return _run(self._client.write_price, data, target=target, retrieved_on=retrieved_on)

    def write_history(self, data, *, target, symbol=None):
        """Write one row per symbol and date to a Studio range."""
        return _run(self._client.write_history, data, target=target, symbol=symbol)

    def write_info(self, data, *, target):
        """Write a Field and Value table to a Studio range."""
        return _run(self._client.write_info, data, target=target)

    def write_financials(self, data, *, target, transpose=True):
        """Write a statement with measures down the rows by default."""
        return _run(self._client.write_financials, data, target=target, transpose=transpose)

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
