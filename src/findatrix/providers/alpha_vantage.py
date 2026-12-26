"""Quotes, daily history, company information, and statements from Alpha Vantage."""

from datetime import date
import os
from urllib.parse import urlencode

import pandas as pd

from .base import DataError, FIELDS, check_history_start, empty_prices
from .direct_http import get_json
from .financials import statement_dates
from .request_pacing import RequestPacer


STATEMENT_ENDPOINTS = {
    "income": "INCOME_STATEMENT",
    "balance_sheet": "BALANCE_SHEET",
    "cash_flow": "CASH_FLOW",
}
REPORTS = {"a": "annualReports", "q": "quarterlyReports"}
OHLC_FIELDS = {"1. open": "Open", "2. high": "High", "3. low": "Low", "4. close": "Close"}
DAILY_FIELDS = {**OHLC_FIELDS, "5. volume": "Volume"}
ADJUSTED_FIELDS = {**OHLC_FIELDS, "5. adjusted close": "AdjClose", "6. volume": "Volume"}

# Excel can evaluate several Alpha Vantage formulas in the same Python session.
_REQUEST_INTERVAL = 1.1
_wait_for_request_slot = RequestPacer().wait


class AlphaVantageProvider:
    credential_error = "Set FD_ALPHA_VANTAGE_API_KEY to use Alpha Vantage"

    def __init__(self, timeout=30, *, api_key=None, requests_per_minute=None, premium_data=None):
        if requests_per_minute is not None and (
            type(requests_per_minute) is not int or requests_per_minute <= 0
        ):
            raise ValueError("alpha_vantage_requests_per_minute must be a positive integer")
        if premium_data is not None and type(premium_data) is not bool:
            raise ValueError("alpha_vantage_premium_data must be True or False")
        self.timeout = timeout
        self.api_key = api_key
        self.requests_per_minute = requests_per_minute
        self.premium_data = premium_data

    def _request_interval(self):
        limit = self.requests_per_minute
        if limit is None:
            configured = os.getenv("FD_ALPHA_VANTAGE_REQUESTS_PER_MINUTE", "").strip()
            if not configured:
                return _REQUEST_INTERVAL
            try:
                limit = int(configured)
            except ValueError:
                limit = 0
            if limit <= 0:
                raise ValueError("FD_ALPHA_VANTAGE_REQUESTS_PER_MINUTE must be a positive integer")
        return 60 / limit

    def _use_premium_data(self):
        if self.premium_data is not None:
            return self.premium_data
        configured = os.getenv("FD_ALPHA_VANTAGE_PREMIUM_DATA", "").strip().lower()
        if configured in ("", "false", "0"):
            return False
        if configured in ("true", "1"):
            return True
        raise ValueError("FD_ALPHA_VANTAGE_PREMIUM_DATA must be true or false")

    def _api_key(self):
        key = self.api_key if self.api_key is not None else os.getenv("FD_ALPHA_VANTAGE_API_KEY")
        return key if key and key.strip() else None

    def has_credentials(self):
        return self._api_key() is not None

    async def _query(self, endpoint, symbol, *, minimum_interval=0.0, **options):
        key = self._api_key()
        if not key:
            raise DataError(self.credential_error)
        params = urlencode({"function": endpoint, "symbol": symbol.strip().upper(),
                            "apikey": key, **options})
        await _wait_for_request_slot(max(self._request_interval(), minimum_interval))
        payload = await get_json("www.alphavantage.co", f"/query?{params}",
                                 self.timeout, provider="Alpha Vantage")
        for label in ("Error Message", "Note", "Information"):
            if label in payload:
                message = str(payload[label]).replace(key, "[redacted]")
                raise DataError(f"Alpha Vantage: {message}")
        return payload

    async def _quote(self, symbol, *, minimum_interval=0.0):
        payload = await self._query("GLOBAL_QUOTE", symbol, minimum_interval=minimum_interval)
        quote = payload.get("Global Quote")
        if not isinstance(quote, dict) or not quote:
            raise DataError("Alpha Vantage returned no end-of-day quote; check the symbol")
        return quote

    async def price(self, symbol):
        price, _ = await self.price_and_time(symbol)
        return price

    async def price_and_time(self, symbol):
        quote = await self._quote(symbol)
        day = quote.get("07. latest trading day")
        return float(quote["05. price"]), date.fromisoformat(day) if day else None

    async def snapshot(self, symbol):
        quote = await self._quote(symbol, minimum_interval=_REQUEST_INTERVAL)
        day = quote.get("07. latest trading day")
        return quote.get("05. price"), date.fromisoformat(day) if day else None, quote.get("08. previous close")

    async def field_names(self, symbol):
        return list(await self.fields(symbol))

    async def fields(self, symbol, names=None):
        if names is not None:
            names = [names] if isinstance(names, str) else list(names)
            if any(not isinstance(name, str) or not name.strip() for name in names):
                raise ValueError("Field names must be nonempty strings")
            if not names:
                return {}
        if self._use_premium_data():
            info = await self._query("OVERVIEW", symbol)
            if not info.get("Symbol"):
                raise DataError("Alpha Vantage returned no company overview; check the symbol")
        else:
            info = await self._quote_fields(symbol)
        return info if names is None else {name: info.get(name) for name in names}

    async def _quote_fields(self, symbol):
        quote = await self._quote(symbol)
        info = {}
        for key, value in quote.items():
            name = key.split(". ", 1)[-1].title()
            if name in {
                "Open", "High", "Low", "Price", "Volume", "Previous Close", "Change",
            }:
                number = pd.to_numeric(value, errors="coerce")
                value = float(number) if pd.notna(number) else None
            info[name] = value
        return info

    async def history(self, symbol, start, end):
        premium = self._use_premium_data()
        if premium:
            payload = await self._query("TIME_SERIES_DAILY_ADJUSTED", symbol, outputsize="full")
            columns = ADJUSTED_FIELDS
        else:
            payload = await self._query("TIME_SERIES_DAILY", symbol)
            columns = DAILY_FIELDS
        series = payload.get("Time Series (Daily)")
        if not isinstance(series, dict):
            raise DataError("Alpha Vantage returned no daily history; check the symbol")
        if not series:
            return empty_prices()
        frame = pd.DataFrame.from_dict(series, orient="index").rename(columns=columns)
        frame.index = pd.to_datetime(frame.index).rename("Date")
        check_history_start(
            "Alpha Vantage", symbol, end, frame.index.min().date(),
            hint="" if premium else " Compact history covers only the latest 100 trading days.",
        )
        frame = frame.reindex(columns=list(FIELDS)).apply(pd.to_numeric, errors="coerce")
        return frame.loc[(frame.index >= pd.Timestamp(start)) &
                         (frame.index < pd.Timestamp(end))].sort_index()

    async def financials(self, symbol, *, statement="income", frequency="a",
                         start=None, end=None, fields=None):
        if statement not in STATEMENT_ENDPOINTS:
            raise ValueError("statement must be income, balance_sheet or cash_flow")
        if frequency not in REPORTS:
            raise ValueError("Alpha Vantage frequency must be a or q")
        if not isinstance(symbol, str) or len(symbol.split()) != 1 or "," in symbol:
            raise ValueError("Supply one symbol")
        start, end = statement_dates(start, end)
        selected = None
        if fields is not None:
            names = [fields] if isinstance(fields, str) else list(fields)
            if not names or any(not isinstance(name, str) or not name.strip() for name in names):
                raise ValueError("Supply Alpha Vantage field names")
            selected = list(dict.fromkeys(names))
        payload = await self._query(STATEMENT_ENDPOINTS[statement], symbol)
        try:
            reports = payload[REPORTS[frequency]]
            if not isinstance(reports, list):
                raise TypeError
            records = {}
            for report in reports:
                day = date.fromisoformat(report["fiscalDateEnding"])
                if start <= day < end and day not in records:
                    records[day] = {name: value for name, value in report.items()
                                    if name not in ("fiscalDateEnding", "reportedCurrency")}
        except (KeyError, TypeError, ValueError):
            raise DataError("Unexpected Alpha Vantage financial statement response") from None
        frame = pd.DataFrame.from_dict(records, orient="index")
        frame.index = pd.DatetimeIndex(frame.index, name="Date")
        if selected is not None:
            frame = frame.reindex(columns=selected)
        return frame.apply(pd.to_numeric, errors="coerce").sort_index()
