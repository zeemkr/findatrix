"""US equity prices and history using Alpaca's Basic or real-time SIP feeds."""

from datetime import date, datetime, time, timedelta, timezone
from math import isfinite
import json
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


def _event_frame(symbols, rows, columns):
    order = {symbol: i for i, symbol in enumerate(symbols)}
    rows.sort(key=lambda row: (order[row[0]], row[1]))
    frame = pd.DataFrame(rows, columns=columns)
    for column in columns:
        if column.endswith("Date"):
            frame[column] = pd.to_datetime(frame[column])
    return frame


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

    async def _action_pages(self, symbols, start, end, types=None):
        lower = max(start, date.min + timedelta(days=7)) - timedelta(days=7)
        upper = min(end, date.max - timedelta(days=7)) + timedelta(days=7)
        for offset in range(0, len(symbols), 50):
            batch = symbols[offset:offset + 50]
            # Alpaca filters on process dates. Include a margin around ex-dates.
            params = dict(symbols=",".join(batch),
                          start=lower.isoformat(), end=upper.isoformat(), limit=100)
            if types:
                params["types"] = types
            seen = set()
            while True:
                data = await self._request("/v1/corporate-actions?" + urlencode(params))
                groups = data.get("corporate_actions") if isinstance(data, dict) else None
                if not isinstance(groups, dict):
                    raise DataError("Invalid Alpaca corporate actions response")
                yield batch, groups
                token = data.get("next_page_token")
                if not token:
                    break
                if token in seen:
                    raise DataError("Alpaca repeated a corporate actions page token")
                seen.add(token)
                params["page_token"] = token

    async def splits(self, symbols, start, end):
        """Read both split directions in batches, keyed by ex-date."""
        events = {}
        async for batch, groups in self._action_pages(symbols, start, end, "forward_split,reverse_split"):
            try:
                for kind in ("forward_splits", "reverse_splits"):
                    for event in groups.get(kind) or []:
                        symbol = event["symbol"].upper()
                        day = date.fromisoformat(event["ex_date"])
                        if symbol not in batch or not start <= day < end:
                            continue
                        old, new = float(event["old_rate"]), float(event["new_rate"])
                        if not (isfinite(old) and isfinite(new) and old > 0 and new > 0):
                            raise ValueError
                        if events.setdefault((symbol, day), (old, new)) != (old, new):
                            raise DataError(f"Conflicting Alpaca splits for {symbol} on {day}")
            except (KeyError, TypeError, AttributeError, ValueError) as exc:
                raise DataError("Invalid Alpaca split record") from exc
        return events

    async def _events(self, symbols, start, end, types=None):
        async for batch, groups in self._action_pages(symbols, start, end, types):
            for group, records in groups.items():
                kind = group.removesuffix("s")
                if types and kind not in types.split(","):
                    continue
                for event in records or []:
                    try:
                        tickers = {v.upper() for k, v in event.items()
                                   if (k == "symbol" or k.endswith("_symbol")) and v}
                        if not tickers:
                            raise ValueError
                        stamp = event.get("ex_date")
                        if not types:
                            stamp = stamp or event.get("effective_date") or event.get("process_date")
                        day = date.fromisoformat(stamp)
                    except (AttributeError, TypeError, ValueError) as exc:
                        raise DataError(f"Invalid Alpaca {kind} record") from exc
                    if start <= day < end:
                        for symbol in batch:
                            if symbol in tickers:
                                yield symbol, day, kind, event

    async def dividends(self, symbols, start, end):
        """Cash amounts and additional shares per share on the ex-date."""
        rows = []
        types = "cash_dividend,stock_dividend"
        async for symbol, day, kind, event in self._events(symbols, start, end, types):
            cash = kind == "cash_dividend"
            try:
                rate = float(event["rate"])
                if not isfinite(rate) or rate < 0:
                    raise ValueError
            except (KeyError, ValueError, TypeError) as exc:
                raise DataError(f"Invalid Alpaca {kind} rate for {symbol} on {day}") from exc
            rows.append((symbol, day, rate if cash else None, event.get("declaration_date"),
                         event.get("record_date"), event.get("payable_date"), kind,
                         event.get("currency"), None if cash else rate, event.get("special")))
        return _event_frame(symbols, rows, ["Symbol", "ExDate", "Amount", "DeclarationDate",
                                           "RecordDate", "PaymentDate", "Type", "Currency",
                                           "StockRate", "Special"])

    async def actions(self, symbols, start, end):
        """All action types, including the original provider fields."""
        rows = []
        async for symbol, day, kind, event in self._events(symbols, start, end):
            rows.append((symbol, day, kind, event.get("rate"), event.get("old_rate"),
                         event.get("new_rate"), event.get("process_date"),
                         json.dumps(event, sort_keys=True, ensure_ascii=False)))
        return _event_frame(symbols, rows, ["Symbol", "Date", "Action", "Rate", "OldRate",
                                           "NewRate", "ProcessDate", "Details"])

    def _history_window(self, start, end):
        exchange = ZoneInfo("America/New_York")
        first = datetime.combine(start, time.min, exchange)
        # Alpaca includes its end timestamp. Use the last second before our
        # exclusive end, and keep recent requests outside the Basic SIP delay.
        cutoff = datetime.now(timezone.utc)
        if not self._use_realtime_sip():
            cutoff -= SIP_DELAY
        last = min(datetime.combine(end, time.min, exchange) - timedelta(seconds=1), cutoff)
        return first, last, exchange

    async def closes(self, symbol, start, end):
        """Only completed regular sessions, respecting the delayed SIP cutoff."""
        first, last, exchange = self._history_window(start, end)
        local = last.astimezone(exchange)
        if local.time() < time(16):
            last = datetime.combine(local.date(), time.min, exchange) - timedelta(seconds=1)
        if first >= last:
            return {}
        bars = await self._bars(symbol, first, last, "raw")
        if not bars:
            return {}
        try:
            frame = self._bar_frame(bars, exchange, {"c": "Close"})
            if frame.index.has_duplicates or frame.index.hasnans:
                raise ValueError
            closes = {}
            final_day = last.astimezone(exchange).date()
            for stamp, value in frame["Close"].items():
                if first.date() <= stamp.date() <= final_day:
                    close = float(value)
                    if not isfinite(close) or close <= 0:
                        raise ValueError
                    closes[stamp.date()] = close
            return closes
        except (KeyError, TypeError, ValueError) as exc:
            raise DataError(f"Invalid Alpaca daily closing data for {symbol}") from exc

    async def history(self, symbol, start, end):
        first, last, exchange = self._history_window(start, end)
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
