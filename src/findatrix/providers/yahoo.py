"""Yahoo chart history fetched through a platform-aware transport."""
import json
from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote, urlencode

import pandas as pd

from .yahoo_transport import DEFAULT_YAHOO_PROXY, yahoo_transport
from .base import DataError, empty_prices

DAY = timedelta(days=1)
EPOCH = date(1970, 1, 1)


def chart_url(symbol, start, end):
    # UTC padding covers exchanges on either side of midnight UTC.
    params = urlencode({
        "period1": ((start - EPOCH).days - 1) * 86400,
        "period2": ((end - EPOCH).days + 1) * 86400,
        "interval": "1d", "includeAdjustedClose": "true",
    })
    return f"https://query1.finance.yahoo.com/v8/finance/chart/{quote(symbol, safe='')}?{params}"


def parse_chart(raw, start, end):
    try:
        chart = json.loads(raw)["chart"]
        if chart.get("error"):
            raise DataError(f"Yahoo: {chart['error']}")
        result = chart["result"][0]
        stamps = result.get("timestamp")
        if not stamps:
            return empty_prices()
        dates = (pd.to_datetime(stamps, unit="s", utc=True)
                 .tz_convert(result["meta"]["exchangeTimezoneName"])
                 .tz_localize(None).normalize())
        indicators = result["indicators"]
        prices = indicators["quote"][0]
        columns = {name.title(): prices[name] for name in
                   ("open", "high", "low", "close", "volume")}
        adjusted = indicators.get("adjclose")
        columns["Adj Close"] = adjusted[0]["adjclose"] if adjusted else None
        frame = pd.DataFrame(columns, index=dates)
        frame.index.name = "Date"
        return frame[(frame.index >= pd.Timestamp(start)) & (frame.index < pd.Timestamp(end))]
    except (IndexError, KeyError, TypeError, ValueError) as exc:
        raise DataError(f"Invalid Yahoo chart response: {exc}") from exc


class YahooProvider:
    def __init__(self, book, timeout, chunk_days, *, proxy=DEFAULT_YAHOO_PROXY, worksheet=False):
        self.book = book
        self.timeout = timeout
        self.chunk_days = chunk_days
        self.proxy = proxy
        self.worksheet = worksheet
        self._use_webservice = False

    def use_webservice(self, enabled: bool):
        """Opt into Excel WEBSERVICE on Windows for this Yahoo provider."""
        if not isinstance(enabled, bool):
            raise ValueError("use_webservice must be True or False")
        self._use_webservice = enabled

    async def get_info(self, symbol):
        path = quote(symbol, safe="")
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{path}?range=1d&interval=1d"
        async with yahoo_transport(
            self.book, self.timeout, self.proxy, worksheet=self.worksheet, use_webservice=self._use_webservice,
        ) as fetch:
            raw = await fetch(url)
        chart = json.loads(raw)["chart"]
        if chart.get("error"):
            raise DataError(f"Yahoo: {chart['error']}")
        if not chart.get("result"):
            raise DataError("Yahoo returned no quote")
        return chart["result"][0]["meta"]

    async def field_names(self, symbol):
        return list(await self.get_info(symbol))

    async def fields(self, symbol, names=None):
        if names is None:
            return await self.get_info(symbol)
        names = [names] if isinstance(names, str) else list(names)
        if not all(isinstance(name, str) and name.strip() for name in names):
            raise ValueError("Field names must be nonempty strings")
        if not names:
            return {}
        info = await self.get_info(symbol)
        return {name: info.get(name) for name in names}

    async def price(self, symbol):
        return (await self.get_info(symbol))["regularMarketPrice"]

    async def price_and_time(self, symbol):
        info = await self.get_info(symbol)
        return info["regularMarketPrice"], self._quote_time(info)

    @staticmethod
    def _quote_time(info):
        seconds = info.get("regularMarketTime")
        return datetime.fromtimestamp(seconds, timezone.utc).isoformat() if seconds is not None else None

    async def snapshot(self, symbol):
        info = await self.get_info(symbol)
        previous = info.get("previousClose")
        if previous is None:
            previous = info.get("chartPreviousClose")
        return info.get("regularMarketPrice"), self._quote_time(info), previous

    async def financials(self, symbol, **options):
        from .financials import retrieve_financials
        return await retrieve_financials(
            self.book, symbol, self.timeout, proxy=self.proxy, worksheet=self.worksheet,
            use_webservice=self._use_webservice, **options
        )

    async def history(self, symbol, start, end):
        chunks = []
        async with yahoo_transport(
            self.book, self.timeout, self.proxy, worksheet=self.worksheet, use_webservice=self._use_webservice,
        ) as fetch:
            while start < end:
                stop = min(start + self.chunk_days * DAY, end)
                url = chart_url(symbol, start, stop)
                raw = await fetch(url)
                chunks.append(parse_chart(raw, start, stop))
                start = stop
        populated = [frame for frame in chunks if not frame.empty]
        return pd.concat(populated) if populated else empty_prices()
