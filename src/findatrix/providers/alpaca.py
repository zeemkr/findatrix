"""US equity prices and history using Alpaca's Basic or real-time SIP feeds."""

from datetime import datetime, time, timedelta, timezone
import os
from urllib.parse import quote, urlencode
from zoneinfo import ZoneInfo

import pandas as pd

from .base import DataError, FIELDS, empty_prices
from .direct_http import get_json
from .request_pacing import RequestPacer


MISSING_CREDENTIALS = "Set FD_ALPACA_API_KEY and FD_ALPACA_API_SECRET for Alpaca Basic"
HOST = "data.alpaca.markets"
PAPER_HOST = "paper-api.alpaca.markets"
SIP_DELAY = timedelta(minutes=16)
BAR_COLUMNS = {"o": "Open", "h": "High", "l": "Low", "c": "Close", "v": "Volume"}
_pacer = RequestPacer()


def _credentials(api_key, api_secret):
    key = api_key if api_key is not None else os.getenv("FD_ALPACA_API_KEY")
    secret = api_secret if api_secret is not None else os.getenv("FD_ALPACA_API_SECRET")
    if not key or not key.strip() or not secret or not secret.strip():
        return None
    return key, secret


async def _get_json(path, timeout, *, host=HOST, api_key=None, api_secret=None):
    credentials = _credentials(api_key, api_secret)
    if credentials is None:
        raise DataError(MISSING_CREDENTIALS)
    key, secret = credentials
    headers = {"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret}
    return await get_json(host, path, timeout, provider="Alpaca", headers=headers)


class AlpacaProvider:
    credential_error = MISSING_CREDENTIALS

    def __init__(self, timeout=30, *, api_key=None, api_secret=None, requests_per_minute=None, realtime_sip=None):
        if requests_per_minute is not None and (
            type(requests_per_minute) is not int or requests_per_minute <= 0
        ):
            raise ValueError("alpaca_requests_per_minute must be a positive integer")
        if realtime_sip is not None and type(realtime_sip) is not bool:
            raise ValueError("alpaca_realtime_sip must be True or False")
        self.timeout = timeout
        self.api_key = api_key
        self.api_secret = api_secret
        self.requests_per_minute = requests_per_minute
        self.realtime_sip = realtime_sip

    def has_credentials(self):
        return _credentials(self.api_key, self.api_secret) is not None

    def _use_realtime_sip(self):
        if self.realtime_sip is not None:
            return self.realtime_sip
        value = os.getenv("FD_ALPACA_REALTIME_SIP", "").strip().lower()
        if value in ("", "false", "0"):
            return False
        if value in ("true", "1"):
            return True
        raise ValueError("FD_ALPACA_REALTIME_SIP must be true or false")

    async def _request(self, path, **options):
        limit = self.requests_per_minute
        if limit is None:
            configured = os.getenv("FD_ALPACA_REQUESTS_PER_MINUTE", "").strip()
            if configured:
                try:
                    limit = int(configured)
                except ValueError:
                    limit = 0
                if limit <= 0:
                    raise ValueError("FD_ALPACA_REQUESTS_PER_MINUTE must be a positive integer")
        if limit is not None:
            await _pacer.wait(60 / limit)
        return await _get_json(path, self.timeout, api_key=self.api_key, api_secret=self.api_secret, **options)

    async def field_names(self, symbol):
        return list(await self.fields(symbol))

    async def fields(self, symbol, names=None):
        if names is not None:
            names = [names] if isinstance(names, str) else list(names)
            if any(not isinstance(name, str) or not name.strip() for name in names):
                raise ValueError("Field names must be nonempty strings")
            if not names:
                return {}
        path = f"/v2/assets/{quote(symbol.upper(), safe='')}"
        asset = await self._request(path, host=PAPER_HOST)
        price, stamp = await self.price_and_time(symbol)
        info = {**asset, "Price": price, "Time": stamp}
        return info if names is None else {name: info.get(name) for name in names}

    async def price(self, symbol):
        price, _ = await self.price_and_time(symbol)
        return price

    async def price_and_time(self, symbol):
        symbol = symbol.upper()
        realtime = self._use_realtime_sip()
        params = urlencode({"symbols": symbol, "feed": "sip" if realtime else "iex"})
        data = await self._request(f"/v2/stocks/trades/latest?{params}")
        trade = (data.get("trades") or {}).get(symbol) or {}
        if trade.get("p") is not None:
            return trade["p"], trade.get("t")

        end = datetime.now(timezone.utc)
        if not realtime:
            end -= SIP_DELAY
        params = urlencode({
            "timeframe": "1Min", "start": (end - timedelta(days=7)).isoformat(),
            "end": end.isoformat(), "feed": "sip", "sort": "desc", "limit": 1,
        })
        path = f"/v2/stocks/{quote(symbol, safe='')}/bars?{params}"
        fallback = await self._request(path)
        bars = fallback.get("bars") or []
        if bars and bars[0].get("c") is not None:
            return bars[0]["c"], bars[0].get("t")
        if realtime:
            raise DataError("Alpaca found no SIP trade or bar; check the US stock or ETF symbol")
        raise DataError("Alpaca found no IEX trade or delayed SIP price; check the US stock or ETF symbol")

    async def _bars(self, symbol, start, end, adjustment):
        path = f"/v2/stocks/{quote(symbol.upper(), safe='')}/bars"
        params = {"timeframe": "1Day", "start": start.isoformat(),
                  "end": end.isoformat(), "feed": "sip", "adjustment": adjustment,
                  "limit": 10000}
        rows = []
        seen_tokens = set()
        while True:
            data = await self._request(f"{path}?{urlencode(params)}")
            rows.extend(data["bars"] or [])
            token = data.get("next_page_token")
            if not token:
                return rows
            if token in seen_tokens:
                raise DataError("Alpaca repeated a historical page token")
            seen_tokens.add(token)
            params["page_token"] = token

    async def snapshot(self, symbol):
        price, stamp = await self.price_and_time(symbol)
        if not stamp:
            return price, stamp, None
        exchange = ZoneInfo("America/New_York")
        quote_day = datetime.fromisoformat(stamp).astimezone(exchange).date()
        end = datetime.combine(quote_day, time.min, exchange) - timedelta(seconds=1)
        start = datetime.combine(quote_day - timedelta(days=14), time.min, exchange)
        try:
            bars = await self._bars(symbol, start, end, "raw")
        except DataError:
            return price, stamp, None
        previous = next((bar["c"] for bar in reversed(bars) if bar.get("c") is not None), None)
        return price, stamp, previous

    async def history(self, symbol, start, end):
        exchange = ZoneInfo("America/New_York")
        first = datetime.combine(start, time.min, exchange)
        # Alpaca includes its end timestamp. Use the last second before our
        # exclusive end, and keep recent requests outside the Basic SIP delay.
        cutoff = datetime.now(timezone.utc)
        if not self._use_realtime_sip():
            cutoff -= SIP_DELAY
        last = min(datetime.combine(end, time.min, exchange) - timedelta(seconds=1), cutoff)
        if first >= last:
            return empty_prices()
        raw = await self._bars(symbol, first, last, "raw")
        if not raw:
            return empty_prices()
        adjusted = await self._bars(symbol, first, last, "split,dividend")
        frame = self._bar_frame(raw, exchange, BAR_COLUMNS)
        frame["AdjClose"] = (
            self._bar_frame(adjusted, exchange, {"c": "AdjClose"})["AdjClose"]
            if adjusted else None
        )
        return frame.loc[:, list(FIELDS)]

    @staticmethod
    def _bar_frame(rows, exchange, columns):
        values = pd.DataFrame(rows)
        dates = (pd.to_datetime(values["t"], format="ISO8601", utc=True)
                 .dt.tz_convert(exchange).dt.tz_localize(None).dt.normalize())
        return values[list(columns)].rename(columns=columns).set_index(dates.rename("Date"))
