"""A symbol-first interface for one instrument in xlwings Lite."""
from .core import Client
from .providers.yahoo_transport import CONFIGURED_YAHOO_PROXY


class Symbol:
    def __init__(self, symbol, *, book=None, provider="excel",
                 yahoo_proxy=CONFIGURED_YAHOO_PROXY):
        if not isinstance(symbol, str) or not symbol.strip():
            raise ValueError("Supply a symbol")
        self.symbol = symbol.strip()
        self._book = book
        self._provider = provider
        self._yahoo_proxy = yahoo_proxy
        self._client = None
        self._info = None

    async def _get_client(self):
        if self._client is None:
            book = self._book
            if book is None:
                import xlwings as xw
                book = await xw.books.get_active()
            self._client = Client(book, provider=self._provider, yahoo_proxy=self._yahoo_proxy)
        return self._client

    async def get_info(self):
        """Fetch a fresh provider snapshot and cache it on this object."""
        client = await self._get_client()
        self._info = await client.providers[self._provider].get_info(self.symbol)
        return self._info.copy()

    @property
    async def info(self):
        """Await to load the first snapshot or read the cached one."""
        if self._info is None:
            return await self.get_info()
        return self._info.copy()

    async def financials(self, *, statement="income", frequency="annual",
                         start=None, end=None, fields=None):
        client = await self._get_client()
        return await client.financials(self.symbol, statement=statement,
                                       frequency=frequency, start=start,
                                       end=end, fields=fields)

    async def history(self, *, start, end, interval="1d"):
        client = await self._get_client()
        return await client.history(self.symbol, start=start, end=end, interval=interval)
