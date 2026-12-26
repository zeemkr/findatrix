"""Yahoo chart history fetched through a platform-aware transport."""
import json
from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote, urlencode

import pandas as pd

from .yahoo_transport import DEFAULT_YAHOO_PROXY, yahoo_transport
from .base import DataError, check_history_start, empty_prices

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


def _first_trade_date(meta):
    if not isinstance(meta, dict):
        return None
    stamp = meta.get("firstTradeDate")
    zone = meta.get("exchangeTimezoneName")
    if type(stamp) not in (int, float) or not isinstance(zone, str) or not zone:
        return None
    try:
        return pd.Timestamp(stamp, unit="s", tz="UTC").tz_convert(zone).date()
    except (KeyError, ValueError, OverflowError, TypeError):
        return None


def parse_chart(raw, start, end, *, symbol=None, request_end=None):
    try:
        chart = json.loads(raw)["chart"]
        if chart.get("error"):
            raise DataError(f"Yahoo: {chart['error']}")
        result = chart["result"][0]
        # Chart requests are padded and chunked. Only the full request end matters.
        earliest = _first_trade_date(result.get("meta"))
        if earliest is not None and symbol is not None:
            check_history_start("Yahoo Finance", symbol, request_end or end, earliest)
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
        columns["AdjClose"] = adjusted[0]["adjclose"] if adjusted else None
        frame = pd.DataFrame(columns, index=dates)
        frame.index.name = "Date"
        return frame[(frame.index >= pd.Timestamp(start)) & (frame.index < pd.Timestamp(end))]
    except (IndexError, KeyError, TypeError, ValueError) as exc:
        raise DataError(f"Invalid Yahoo chart response: {exc}") from exc


class YahooProvider:
    @staticmethod
    def has_credentials():
        """Yahoo requires no API key."""
        return True

    def __init__(self, timeout=30, chunk_days=60, *, proxy=DEFAULT_YAHOO_PROXY, cors_dev_key=None):
        self.cors_dev_key = cors_dev_key
        self.timeout = timeout
        self.chunk_days = chunk_days
        self.proxy = proxy

    async def get_info(self, symbol):
        path = quote(symbol, safe="")
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{path}?range=1d&interval=1d"
        async with yahoo_transport(
            self.timeout, self.proxy, cors_dev_key=self.cors_dev_key,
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
            symbol, self.timeout, proxy=self.proxy, cors_dev_key=self.cors_dev_key, **options
        )

    async def history(self, symbol, start, end):
        chunks = []
        async with yahoo_transport(
            self.timeout, self.proxy, cors_dev_key=self.cors_dev_key,
        ) as fetch:
            while start < end:
                stop = min(start + self.chunk_days * DAY, end)
                url = chart_url(symbol, start, stop)
                raw = await fetch(url)
                chunks.append(parse_chart(raw, start, stop, symbol=symbol, request_end=end))
                start = stop
        populated = [frame for frame in chunks if not frame.empty]
        return pd.concat(populated) if populated else empty_prices()
