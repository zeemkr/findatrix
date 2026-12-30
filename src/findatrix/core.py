"""Provider selection, date normalization and multi-symbol alignment."""
from datetime import date, datetime, timezone
import json
from itertools import chain, pairwise, repeat
from math import isfinite, log, prod
from numbers import Real

import pandas as pd

from .providers.alpaca import AlpacaProvider
from .providers.alpha_vantage import AlphaVantageProvider
from .providers.base import DataError, FIELDS, empty_prices
from .providers.excel import ExcelProvider
from .providers.fred import FredProvider
from .providers.sec_edgar import SecEdgarProvider
from .providers.sec_filings import FILING_COLUMNS
from .providers.yahoo import YahooProvider
from .providers.yahoo_transport import CONFIGURED_YAHOO_PROXY, _proxy_prefix, default_yahoo_proxy

DEFAULT_MARKET_PROVIDER = "alpaca"
FALLBACK_MARKET_PROVIDER = "yahoo"
_MARKET_METHODS = ("fields", "field_names", "price", "snapshot", "history")
DEFAULT_FINANCIALS_PROVIDER = "edgar"
DEFAULT_PROVIDERS = {
    **dict.fromkeys(_MARKET_METHODS, DEFAULT_MARKET_PROVIDER),
    "financials": DEFAULT_FINANCIALS_PROVIDER,
    "filings": DEFAULT_FINANCIALS_PROVIDER,
    "shares": "edgar",
    "dividends": "alpaca",
    "actions": "alpaca",
    "splits": "alpaca",
    "marketcap": "alpaca",
    "fred": "fred",
    "fred_info": "fred",
}


def as_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(value)


def _parse_symbols(symbols):
    if isinstance(symbols, str):
        symbols = symbols.replace(",", " ").split()
    symbols = list(dict.fromkeys(symbol.strip() for symbol in symbols))
    if not symbols:
        raise ValueError("Supply at least one symbol")
    return symbols


def _symbol_window(symbols, start, end):
    try:
        first, stop = as_date(start), as_date(end)
    except (TypeError, ValueError) as exc:
        raise ValueError("Supply ISO dates or Excel dates for start and end") from exc
    if first >= stop:
        raise ValueError("start must precede end")
    names = list(dict.fromkeys(s.upper() for s in _parse_symbols(symbols)))
    if any(len(s.split()) != 1 or "," in s for s in names):
        raise ValueError("Supply individual symbols in an iterable")
    return names, first, stop


def _dated_table(rows, *fields):
    data = pd.DataFrame(rows, columns=["Symbol", "Date", *fields])
    for column in ("Date", "FilingDate"):
        if column in data:
            data[column] = pd.to_datetime(data[column])
    return data


def _known_shares(reports, days):
    """Never use a filing at the same day's close or regress to an older period."""
    pending = iter(sorted(reports, key=lambda row: row[2]))
    upcoming = next(pending, None)
    current = None
    for day in sorted(days):
        while upcoming and upcoming[2] < day:
            if current is None or upcoming[0] >= current[0]:
                current = upcoming
            upcoming = next(pending, None)
        yield day, current


def _utc_time(stamp):
    if not stamp:
        return None
    if type(stamp) is date:
        return stamp.isoformat()
    return datetime.fromisoformat(stamp).astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _snapshot_number(value):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if isfinite(number) and not isinstance(value, bool) else None


def _history_rows(data, symbol=None):
    if isinstance(data.columns, pd.MultiIndex):
        symbols = data.columns.get_level_values("Symbol").unique()
        histories = ((item, data.xs(item, axis=1, level="Symbol")) for item in symbols)
    else:
        if not isinstance(symbol, str) or not symbol.strip():
            raise ValueError("Supply symbol for single-symbol history")
        histories = [(symbol.strip(), data)]

    rows = [["Symbol", "Date", *FIELDS]]
    for item, history in histories:
        values = history.loc[:, list(FIELDS)].astype(object)
        values = values.where(values.notna(), None)
        rows.extend([item, day, *fields] for day, *fields in values.itertuples(name=None))
    return rows


def _info_rows(data):
    return [["Field", "Value"], *(
        [name, json.dumps(value, ensure_ascii=False, default=str)
         if isinstance(value, (dict, list)) else value]
        for name, value in data.items()
    )]


def _option(value):
    """Normalize option tokens without changing omitted or non-text values."""
    return value.strip().casefold() if isinstance(value, str) else value


def _provider_or_default(value, default=None):
    """Preserve nonblank names for exact matching against registered providers."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return default
    return value


def _match_option(value, choices):
    """Keep the original spelling of registered names and worksheet headers."""
    if not isinstance(value, str) or value in choices:
        return value
    key = _option(value)
    matches = [name for name in choices if _option(name) == key]
    if len(matches) > 1:
        raise ValueError(f"Ambiguous option {value!r}. Use the exact name.")
    return matches[0] if matches else value


def _validate_returns(column, display_name, type):
    column = _match_option(column, ("Close", "AdjClose"))
    type = _option(type)
    if type not in ("arith", "log"):
        raise ValueError("type must be arith or log")
    if column not in ("Close", "AdjClose"):
        raise ValueError("column must be Close or AdjClose")
    if not isinstance(display_name, str) or not display_name.strip():
        raise ValueError("Supply a display name for the return column")
    return column, type


def _return_values(observations, type):
    """Yield one result per (symbol, price) row, including Excel error values."""
    observations = iter(observations)
    first = next(observations, None)
    if first is None:
        return
    yield ""
    for (previous_symbol, previous), (symbol, current) in pairwise(chain((first,), observations)):
        if previous_symbol != symbol or previous in (None, "") or current in (None, ""):
            yield ""
        elif not all(isinstance(item, Real) and not isinstance(item, bool)
                     and isfinite(item) for item in (previous, current)):
            yield "#VALUE!"
        elif previous == 0:
            yield "#DIV/0!"
        elif type == "log" and (current == 0 or (current < 0) != (previous < 0)):
            yield "#NUM!"
        elif type == "log":
            yield log(abs(current)) - log(abs(previous))
        else:
            yield current / previous - 1


def _return_series(prices, symbols, type, *, excel_output=False):
    values = prices.astype(object).where(prices.notna(), None)
    results = _return_values(zip(symbols, values), type)
    if excel_output:
        return list(results)
    return [float("nan") if isinstance(value, str) else value
            for value in results]


def aggregate(frame, frequency):
    if frame.empty or frequency == "d":
        return frame
    # Calendar weeks include weekend-traded assets.
    period = "W-SUN" if frequency == "w" else "M"
    groups = frame.groupby(frame.index.to_period(period), sort=True)
    result = groups.agg({"Open": lambda s: s.iloc[0], "High": "max", "Low": "min", "Close": lambda s: s.iloc[-1],
                         "AdjClose": lambda s: s.iloc[-1], "Volume": lambda s: s.sum(min_count=1)})
    result.index = result.index.to_timestamp(how="start").rename("Date")
    return result.loc[:, list(FIELDS)]


class AsyncClient:
    def __init__(self, *, provider=None, providers=None,
                 timeout=30, chunk_days=60, alpaca_api_key=None, alpaca_api_secret=None,
                 alpha_vantage_api_key=None, edgar_user_agent=None, cors_dev_key=None,
                 yahoo_proxy=CONFIGURED_YAHOO_PROXY, alpha_vantage_requests_per_minute=None,
                 alpha_vantage_premium_data=None, alpaca_requests_per_minute=None,
                 alpaca_realtime_sip=None):
        """Configure providers. Explicit credentials override environment variables."""
        if not isfinite(timeout) or timeout <= 0:
            raise ValueError("timeout must be positive and finite")
        if type(chunk_days) is not int or not 1 <= chunk_days <= 180:
            raise ValueError("chunk_days must be an integer from 1 through 180")
        self.providers = {"excel": ExcelProvider(timeout=timeout)}
        if yahoo_proxy is CONFIGURED_YAHOO_PROXY:
            yahoo_proxy = default_yahoo_proxy()
        self.providers.update(
            yahoo=YahooProvider(timeout, chunk_days, proxy=yahoo_proxy, cors_dev_key=cors_dev_key),
            alpaca=AlpacaProvider(
                timeout, api_key=alpaca_api_key, api_secret=alpaca_api_secret,
                requests_per_minute=alpaca_requests_per_minute,
                realtime_sip=alpaca_realtime_sip,
            ),
            alpha_vantage=AlphaVantageProvider(
                timeout, api_key=alpha_vantage_api_key, requests_per_minute=alpha_vantage_requests_per_minute,
                premium_data=alpha_vantage_premium_data,
            ),
            edgar=SecEdgarProvider(timeout, user_agent=edgar_user_agent, cors_dev_key=cors_dev_key),
            fred=FredProvider(timeout, cors_dev_key=cors_dev_key),
        )
        self.providers.update(providers or {})
        self.provider = provider

    @property
    def provider(self) -> str | None:
        """Selected provider, or None for method-specific defaults."""
        return self._provider

    @provider.setter
    def provider(self, value: str | None):
        value = _provider_or_default(value)
        if value is not None:
            value = _match_option(value, self.providers)
            self._source(value)
        self._provider = value

    def _source(self, name):
        if not isinstance(name, str) or not name.strip() or name not in self.providers:
            raise ValueError(f"Unknown or unconfigured provider {name!r}. "
                             f"Configured providers: {list(self.providers)}")
        return self.providers[name]

    def _yahoo_source(self):
        source = self._source("yahoo")
        if not isinstance(source, YahooProvider):
            raise DataError("Yahoo proxy configuration requires the built-in Yahoo provider")
        return source

    @property
    def yahoo_proxy(self):
        """The configured Yahoo CORS proxy URL, or None when disabled."""
        return self._yahoo_source().proxy

    @yahoo_proxy.setter
    def yahoo_proxy(self, proxy):
        source = self._yahoo_source()
        if proxy is not None:
            _proxy_prefix(proxy)
        source.proxy = proxy

    def reset_yahoo_proxy(self):
        """Restore the default proxy on this client's built-in Yahoo provider."""
        self.yahoo_proxy = default_yahoo_proxy()

    def _resolve_provider(self, method):
        name = DEFAULT_PROVIDERS[method] if self.provider is None else self.provider
        source = self._source(name)
        if method in _MARKET_METHODS:
            check = getattr(source, "has_credentials", None)
            if callable(check) and not check():
                if self.provider is not None or name == FALLBACK_MARKET_PROVIDER:
                    raise DataError(getattr(source, "credential_error", f"Missing credentials for {name}"))
                name = FALLBACK_MARKET_PROVIDER
                source = self._source(name)
        operation = {"fred": "observations", "fred_info": "info", "marketcap": "closes"}.get(method, method)
        if not callable(getattr(source, operation, None)):
            raise DataError(f"Provider {name!r} does not support {method}()")
        return name, source

    async def field_names(self, symbol):
        """Return the field names available for this instrument."""
        _, source = self._resolve_provider("field_names")
        return await source.field_names(symbol.strip())

    async def fields(self, symbol, names=None):
        """Read all, selected, or one named field into an ordered dictionary."""
        _, source = self._resolve_provider("fields")
        return await source.fields(symbol.strip(), names)

    async def price(self, symbol):
        """Return latest prices in a DataFrame indexed by Symbol."""
        symbols = _parse_symbols(symbol)
        name, source = self._resolve_provider("price")
        values = [await self._price(source, name, item) for item in symbols]
        return pd.DataFrame({"Price": values}, index=pd.Index(symbols, name="Symbol"))

    async def snapshot(self, symbols):
        """Return a watchlist with price, quote time, daily change, and per-symbol status."""
        _, source = self._resolve_provider("snapshot")
        rows = [["Symbol", "Price", "Time", "Previous Close", "Daily Change", "Status"]]
        for symbol in _parse_symbols(symbols):
            try:
                price, stamp, previous = await source.snapshot(symbol)
                price, previous = _snapshot_number(price), _snapshot_number(previous)
                stamp = _utc_time(stamp)
            except DataError as exc:
                rows.append([symbol, None, None, None, None, f"Error: {exc}"])
                continue
            except (ValueError, TypeError, KeyError, IndexError, OverflowError, OSError):
                rows.append([symbol, None, None, None, None, "Error: invalid quote or provider settings"])
                continue
            change = _snapshot_number(price / previous - 1) if price is not None and previous else None
            missing = [label for label, value in (
                ("price", price), ("quote time", stamp), ("previous close", previous or None),
            ) if value is None]
            status = f"Unavailable: {', '.join(missing)}" if missing else "OK"
            rows.append([symbol, price, stamp, previous, change, status])
        return pd.DataFrame(rows[1:], columns=rows[0])

    async def _price(self, source, name, symbol, *, with_time=False):
        try:
            if with_time:
                price, stamp = await source.price_and_time(symbol)
            else:
                price = await source.price(symbol)
            value = float(price)
            if not isfinite(value):
                raise DataError("Price is missing")
            return (value, stamp) if with_time else value
        except (DataError, KeyError, ValueError, TypeError) as exc:
            raise DataError(f"{name} / {symbol}: {exc}") from exc

    async def write_price(self, data, *, target, retrieved_on=None):
        """Write a price() table, optionally with its retrieval date."""
        if (not isinstance(data, pd.DataFrame) or data.columns.tolist() != ["Price"]
                or data.index.name != "Symbol"):
            raise ValueError("write_price() expects a price() result")
        quotes = data.itertuples(name=None)
        if retrieved_on is None:
            target.value = [["Symbol", "Price"], *map(list, quotes)]
        else:
            day = as_date(retrieved_on)
            target.value = [["Symbol", "Date", "Price"], *(
                [symbol, day, price] for symbol, price in quotes
            )]
        await target.sheet.book.flush()

    async def write_history(self, data, *, target, symbol=None):
        """Write historical prices with one row per symbol and date."""
        target.value = _history_rows(data, symbol)
        await target.sheet.book.flush()

    async def write_info(self, data, *, target):
        """Write instrument information as a Field/Value table."""
        target.value = _info_rows(data)
        await target.sheet.book.flush()

    async def dividends(self, symbols, start, end):
        """List Alpaca cash and stock dividends by ex-date. End is exclusive."""
        names, first, stop = _symbol_window(symbols, start, end)
        _, source = self._resolve_provider("dividends")
        return await source.dividends(names, first, stop)

    async def actions(self, symbols, start, end):
        """List all Alpaca corporate actions by event date. End is exclusive."""
        names, first, stop = _symbol_window(symbols, start, end)
        _, source = self._resolve_provider("actions")
        return await source.actions(names, first, stop)

    async def splits(self, symbols, start, end):
        """Forward and reverse splits by ex-date, with an exclusive end."""
        names, first, stop = _symbol_window(symbols, start, end)
        _, source = self._resolve_provider("splits")
        events = await source.splits(names, first, stop)
        order = {name: i for i, name in enumerate(names)}
        rows = [(symbol, day, old, new, new / old)
                for (symbol, day), (old, new) in sorted(
                    events.items(), key=lambda item: (order[item[0][0]], item[0][1]))]
        return _dated_table(rows, "SplitFrom", "SplitTo", "Factor")

    async def shares(self, symbols, start, end):
        """Reported shares outstanding by measurement date, without forward filling."""
        names, first, stop = _symbol_window(symbols, start, end)
        _, source = self._resolve_provider("shares")
        rows = []
        for symbol in names:
            reports = await source.shares(symbol)
            rows.extend((symbol, day, count, filed) for day, count, filed in reports
                        if first <= day < stop)
        return _dated_table(rows, "Shares", "FilingDate")

    async def marketcap(self, symbols, start, end):
        """Estimate EOD market cap from raw Alpaca closes and prior EDGAR reports."""
        names, first, stop = _symbol_window(symbols, start, end)
        _, prices = self._resolve_provider("marketcap")
        edgar = self._source(DEFAULT_PROVIDERS["shares"])
        observations = []
        earliest = None
        for symbol in names:
            closes = await prices.closes(symbol, first, stop)
            if not closes:
                continue
            reports = await edgar.shares(symbol)
            for day, report in _known_shares(reports, closes):
                observations.append((symbol, day, closes[day], report))
                if report and (earliest is None or report[0] < earliest):
                    earliest = report[0]
        # A split before the requested window may still affect its opening count.
        events = await prices.splits(names, earliest, stop) if earliest else {}
        factors = {symbol: [] for symbol in names}
        for (symbol, ex_date), (old, new) in events.items():
            factors[symbol].append((ex_date, new / old))
        rows = []
        for symbol, day, close, report in observations:
            shares = cap = None
            if report:
                measured, count, _ = report
                shares = count * prod(ratio for ex, ratio in factors[symbol] if measured < ex <= day)
                cap = close * shares
            rows.append((symbol, day, cap, close, shares))
        return _dated_table(rows, "MarketCap", "Close", "Shares")

    async def financials(self, symbol, *, statement="income", frequency="a",
                         start=None, end=None, fields=None):
        """Retrieve reported financial statement observations."""
        name, source = self._resolve_provider("financials")
        statement, frequency = _option(statement), _option(frequency)
        if name == "edgar" and isinstance(fields, str):
            fields = {"all": "all", "default": None}.get(_option(fields), fields)
        return await source.financials(
            symbol, statement=statement, frequency=frequency, start=start, end=end, fields=fields
        )

    async def filings(self, symbol, forms="all", start=None, end=None):
        """Return matching SEC EDGAR filings as a DataFrame, newest first."""
        _, source = self._resolve_provider("filings")
        if isinstance(forms, str):
            forms = _option(forms)
        elif forms is not None:
            forms = [_option(item) for item in forms]
        rows = await source.filings(symbol, start=start, end=end, forms=forms)
        result = pd.DataFrame(rows, columns=FILING_COLUMNS)
        for column in ("Filing date", "Reporting date"):
            result[column] = pd.to_datetime(result[column])
        return result

    async def fred(self, series_ids, start=None, end=None, frequency="native"):
        """Return FRED series aligned on the union of observation dates."""
        start = as_date(start) if start is not None else None
        end = as_date(end) if end is not None else None
        try:
            requested = list(dict.fromkeys(item.upper() for item in _parse_symbols(series_ids)))
        except (TypeError, AttributeError):
            raise ValueError("Supply FRED series IDs as text") from None
        _, source = self._resolve_provider("fred")
        frequency = _option(frequency)
        frames = [await source.observations(item, start, end, frequency) for item in requested]
        return pd.concat(frames, axis=1, sort=False).sort_index()

    async def fred_info(self, series_id):
        """Return the public FRED metadata for one series."""
        _, source = self._resolve_provider("fred_info")
        return await source.info(series_id)

    async def write_financials(self, data, *, target, transpose=True):
        """Write a financial statement to Excel, with measures as rows by default."""
        target.value = data.T if transpose else data
        await target.sheet.book.flush()

    @staticmethod
    async def plot(fd, column=None):
        """Return a Matplotlib figure for a numeric column, grouped by symbol."""
        return AsyncClient._plot_figure(fd, column)

    @staticmethod
    def _plot_columns(fd, column):
        if not isinstance(fd, pd.DataFrame):
            raise ValueError("Supply a DataFrame")
        if column is not None:
            if not isinstance(column, str) or not column.strip():
                raise ValueError("Supply a column name")
            headers = fd.columns.get_level_values(0).unique().tolist()
            return [_match_option(column, headers)]
        if not isinstance(fd.columns, pd.MultiIndex) and "Symbol" not in fd:
            headers = fd.columns.tolist()
            if len(headers) > 1 and headers[0] == "Date" and all(
                isinstance(name, str) and name not in (*FIELDS, "Date") for name in headers[1:]
            ):
                return headers[1:]
            if fd.index.name == "Date" and headers and all(
                isinstance(name, str) and name not in FIELDS for name in headers
            ) and "Date" not in fd:
                return headers
        if not isinstance(fd.columns, pd.MultiIndex) and "Date" in fd.columns:
            headers = fd.columns.tolist()
            if headers.count("Date") == 1:
                next_column = headers[headers.index("Date") + 1:]
                if next_column and isinstance(next_column[0], str):
                    return [next_column[0]]
            raise ValueError("Specify the column to plot")
        if isinstance(fd.columns, pd.MultiIndex) and fd.columns.names == ["Field", "Symbol"]:
            candidates = fd.columns.get_level_values("Field").unique().tolist()
        else:
            candidates = [name for name in fd.columns if name not in ("Symbol", "Date")]
        if fd.index.name == "Date" and candidates and isinstance(candidates[0], str):
            return [candidates[0]]
        if "Close" in candidates:
            return ["Close"]
        if len(candidates) == 1 and isinstance(candidates[0], str):
            return [candidates[0]]
        raise ValueError("Specify the column to plot")

    @staticmethod
    def _plot_figure(fd, column):
        columns = AsyncClient._plot_columns(fd, column)
        column = columns[0]
        multiple = len(columns) > 1
        if isinstance(fd.columns, pd.MultiIndex):
            if fd.columns.names != ["Field", "Symbol"] or column not in fd.columns.get_level_values("Field"):
                raise ValueError(f"Column {column!r} is unavailable")
            series = ((symbol, fd.index, values) for symbol, values in
                      fd.xs(column, axis=1, level="Field").items())
            xlabel = fd.index.name or "Observation"
            by_symbol = True
        else:
            for name in columns:
                if fd.columns.tolist().count(name) != 1:
                    raise ValueError(f"Supply exactly one column named {name!r}")
            by_symbol = "Symbol" in fd
            categorical = by_symbol and "Date" not in fd and fd["Symbol"].is_unique
            groups = fd.groupby("Symbol", sort=False) if by_symbol else [(None, fd)]
            series = ((symbol if by_symbol else name, group["Date"] if "Date" in group else
                       group["Symbol"] if categorical else
                       group.index if fd.index.name else range(1, len(group) + 1), group[name])
                      for symbol, group in groups for name in columns)
            xlabel = "Date" if "Date" in fd else "Symbol" if categorical else fd.index.name or "Observation"

        try:
            from matplotlib.figure import Figure
        except ImportError:
            raise ImportError("Install matplotlib to use Findatrix plotting") from None

        figure = Figure(figsize=(8, 4.5), layout="constrained")
        axes = figure.subplots()
        for symbol, x, values in series:
            numeric = pd.to_numeric(values, errors="coerce").replace([float("inf"), float("-inf")], float("nan"))
            present = numeric.notna().to_numpy()
            if present.any():
                if multiple:
                    x, numeric = pd.Index(x)[present], numeric.iloc[present]
                line, = axes.plot(x, numeric.to_numpy(dtype=float, na_value=float("nan")),
                                  label=str(symbol) if symbol is not None else column, marker=".")
                line.set_markersize(line.get_markersize() * 0.36)
                line.set_linewidth(line.get_linewidth() * 0.6)
        if not axes.lines:
            raise ValueError("The selected columns have no numeric values to plot")
        title = ", ".join(columns)
        axes.set(xlabel=xlabel, ylabel="Value" if multiple else column, title=title)
        if by_symbol or multiple:
            axes.legend()
        return figure

    @staticmethod
    async def returns(fd, column, display_name, type="arith", *, _excel_output=False):
        """Calculate aligned returns from history data without provider requests."""
        column, type = _validate_returns(column, display_name, type)
        if not isinstance(fd, pd.DataFrame):
            raise ValueError("Supply a history DataFrame")
        dtype = object if _excel_output else float
        if isinstance(fd.columns, pd.MultiIndex):
            if fd.columns.names != ["Field", "Symbol"] or column not in fd.columns.get_level_values("Field"):
                raise ValueError(f"Supply history with a {column} field")
            prices = fd.xs(column, axis=1, level="Field")
            result = pd.DataFrame({
                symbol: _return_series(prices[symbol], repeat(symbol), type, excel_output=_excel_output)
                for symbol in prices
            }, index=fd.index, dtype=dtype)
            result.columns = pd.MultiIndex.from_product(
                [[display_name], prices.columns], names=["Field", "Symbol"],
            )
            return result
        if column not in fd:
            raise ValueError(f"Supply history with a {column} column")
        symbols = fd["Symbol"] if "Symbol" in fd else repeat(None)
        values = _return_series(fd[column], symbols, type, excel_output=_excel_output)
        return pd.DataFrame({display_name: values}, index=fd.index, dtype=dtype)

    async def history(self, symbol, *, start, end, frequency="d",
                      on_error="raise"):
        """Return history for one or more symbols, with optional per-symbol errors."""
        frequency, on_error = _option(frequency), _option(on_error)
        if on_error not in ("raise", "collect"):
            raise ValueError("on_error must be raise or collect")
        symbols = _parse_symbols(symbol)
        if any(len(item.split()) != 1 or "," in item for item in symbols):
            raise ValueError("Supply individual symbols in an iterable")
        start, end = as_date(start), as_date(end)
        if start >= end:
            raise ValueError("start must precede end")
        if frequency not in ("d", "w", "m"):
            raise ValueError("frequency must be d, w or m")
        name, source = self._resolve_provider("history")

        frames = {}
        errors = {}
        for item in symbols:
            try:
                frames[item] = await self._history(source, name, item, start, end, frequency)
            except DataError as exc:
                if on_error == "raise":
                    raise
                errors[item] = exc

        if len(symbols) == 1:
            combined = frames[symbols[0]] if frames else empty_prices()
        else:
            columns = pd.MultiIndex.from_product(
                [FIELDS, list(frames)], names=["Field", "Symbol"]
            )
            if frames:
                combined = pd.concat(frames, axis=1, sort=True).swaplevel(axis=1)
                combined = combined.reindex(columns=columns).sort_index()
            else:
                combined = pd.DataFrame(index=pd.DatetimeIndex([], name="Date"), columns=columns)
        return (combined, errors) if on_error == "collect" else combined

    async def _history(self, source, name, symbol, start, end, frequency):
        try:
            frame = await source.history(symbol, start, end)
            if not isinstance(frame.index, pd.DatetimeIndex) or frame.index.tz is not None:
                raise DataError("Expected an exchange-local, timezone-naive DatetimeIndex")
            if frame.index.has_duplicates or frame.index.hasnans:
                raise DataError("Provider returned duplicate or missing dates")
            frame = frame.loc[(frame.index >= pd.Timestamp(start)) &
                              (frame.index < pd.Timestamp(end)), list(FIELDS)].sort_index()
            frame = frame.apply(pd.to_numeric, errors="raise")
            frame.index.name = "Date"
            return aggregate(frame, frequency)
        except (DataError, KeyError, ValueError, TypeError) as exc:
            raise DataError(f"{name} / {symbol} / [{start}, {end}): {exc}") from exc
