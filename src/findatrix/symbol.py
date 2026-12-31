"""Synchronous and asynchronous access to one instrument."""
from .core import AsyncClient, _option
from .providers.yahoo_transport import CONFIGURED_YAHOO_PROXY
from .sync import _run


class AsyncSymbol:
    """Access a single instrument with awaitable requests and cached info."""

    def __init__(self, symbol, *, book=None, provider="excel",
                 yahoo_proxy=CONFIGURED_YAHOO_PROXY):
        if not isinstance(symbol, str) or not symbol.strip():
            raise ValueError("Supply a symbol")
        self.symbol = symbol.strip()
        self._book = book
        self._provider = _option(provider)
        self._yahoo_proxy = yahoo_proxy
        self._client = None
        self._info = None

    async def _get_client(self):
        if self._client is None:
            book = self._book
            if self._provider == "excel" and book is None:
                import xlwings as xw
                book = await xw.books.get_active()
            self._client = AsyncClient(provider=self._provider, yahoo_proxy=self._yahoo_proxy)
            if self._provider == "excel":
                self._client.providers["excel"].book = book
        return self._client

    async def get_info(self):
        """Fetch a fresh provider snapshot and cache it on this object."""
        client = await self._get_client()
        self._info = await client.providers[self._provider].get_info(self.symbol)
        return self._info.copy()

    @property
    async def info(self):
        """Await to load the first snapshot or read the cached one."""
        return await self._read_info()

    async def _read_info(self):
        if self._info is None:
            return await self.get_info()
        return self._info.copy()

    async def financials(self, *, statement="income", frequency="a",
                         start=None, end=None, fields=None):
        client = await self._get_client()
        return await client.financials(self.symbol, statement=statement,
                                       frequency=frequency, start=start,
                                       end=end, fields=fields)

    async def history(self, *, start, end, frequency="d"):
        client = await self._get_client()
        return await client.history(self.symbol, start=start, end=end, frequency=frequency)


class Symbol:
    """Access one instrument synchronously, using Excel Stocks by default."""

    def __init__(self, symbol, *, book=None, provider="excel",
                 yahoo_proxy=CONFIGURED_YAHOO_PROXY):
        self._async = AsyncSymbol(symbol, book=book, provider=provider, yahoo_proxy=yahoo_proxy)

    @property
    def symbol(self):
        """The ticker bound to this instance."""
        return self._async.symbol

    @property
    def info(self):
        """Load the first snapshot or return a copy of the cached one."""
        return _run(self._async._read_info)

    def get_info(self):
        """Refresh the cached snapshot and return a copy."""
        return _run(self._async.get_info)

    def history(self, *, start, end, frequency="d"):
        """Return price history for this instrument."""
        return _run(self._async.history, start=start, end=end, frequency=frequency)

    def financials(self, *, statement="income", frequency="a",
                   start=None, end=None, fields=None):
        """Return financial statements for this instrument."""
        return _run(self._async.financials, statement=statement, frequency=frequency,
                    start=start, end=end, fields=fields)
