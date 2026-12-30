"""Excel worksheet functions registered by the Findatrix wheel."""

from datetime import date, datetime, timedelta
from hashlib import sha256
from itertools import chain
import json
from math import isfinite
from numbers import Real
from os import getenv
from typing import TYPE_CHECKING, Annotated, Any, Literal, cast, get_args, get_origin

import pandas as pd
import xlwings as xw
from xlwings import arg, func, script

from ._udf_errors import worksheet_errors, snapshot_status
from .core import (
    DEFAULT_FINANCIALS_PROVIDER, AsyncClient,
    _history_rows, _info_rows, _option, _parse_symbols, _provider_or_default,
    _utc_time, _validate_returns,
)
from .providers.base import DataError
from .providers.fred import FredFrequency
from .providers.sec_edgar import SecEdgarProvider
from .providers.sec_filings import FILING_COLUMNS

if TYPE_CHECKING:
    from xlwings.pro.caller import Caller
else:
    # Desktop xlwings may not expose the Studio caller type.
    Caller = getattr(xw, "Caller", object)

FilingType = Literal["all", "8-k", "10-k", "10-q", "proxy", "ownership"]
# Keep Literal metadata for Studio while distinguishing omission from explicit Alpaca.
_OMITTED_PROVIDER = cast(Any, None)
_OMITTED_CALLER = cast(Caller, None)
_filing_link_ranges = {}
_latest_plot_updates = {}
_FRED_URL = "https://fred.stlouisfed.org/"
_LINK_HEADER = "Link (delete manually)"


HistoryFrequency = Annotated[
    Literal["d", "w", "m"],
    {"tooltips": {"d": "Daily", "w": "Weekly", "m": "Monthly"}},
]
FinancialStatement = Annotated[
    Literal["income", "balance_sheet", "cash_flow"],
    {"tooltips": {
        "income": "Income statement (default).",
        "balance_sheet": "Balance sheet. Choose annual or quarterly frequency.",
        "cash_flow": "Cash flow statement.",
    }},
]
FinancialFrequency = Annotated[
    Literal["a", "q", "ttm"],
    {"tooltips": {
        "a": "Annual reporting periods (default).",
        "q": "Quarterly reporting periods.",
        "ttm": "Trailing twelve months (Yahoo income and cash flow only).",
    }},
]


def _market_client(provider):
    provider = _option(_provider_or_default(provider))
    if provider is not None and provider not in ("alpaca", "alpha_vantage", "yahoo"):
        raise ValueError('Choose provider="alpaca", "alpha_vantage", or "yahoo"')
    return AsyncClient(provider=provider)


def _sec_client():
    return AsyncClient(provider="edgar", providers={"edgar": SecEdgarProvider(use_proxy=True)})


def _worksheet_symbols(values):
    if isinstance(values, str):
        return _parse_symbols(values)
    parts = []
    for cell in chain.from_iterable(zip(*values)):
        # Excel passes empty cells as zero to custom functions.
        if cell in (None, "", 0):
            continue
        if not isinstance(cell, str):
            raise ValueError("Symbols must be text")
        parts.append(cell)
    return _parse_symbols(" ".join(parts))


def _worksheet_symbol(values):
    symbols = _worksheet_symbols(values)
    if len(symbols) != 1:
        raise ValueError("Supply one symbol")
    return symbols[0]


def _worksheet_date(value):
    if not isinstance(value, Real) or isinstance(value, bool):
        return value
    if not isfinite(value) or not 1 <= value < 2958466 or int(value) == 60:
        raise ValueError("Supply a valid Excel date or ISO date text (YYYY-MM-DD)")
    # Excel's default date system counts a fictitious February 29, 1900.
    origin = date(1899, 12, 31) if value < 60 else date(1899, 12, 30)
    return origin + timedelta(days=int(value))


def _dropdowns(function):
    """Let xlwings Studio handle platform support unless dropdowns are disabled."""
    enabled = getenv("FD_ENABLE_DROPDOWNS", "true").strip().casefold() in {"true", "1", "yes", "on"}
    if not enabled:
        for name, annotation in function.__annotations__.items():
            if get_origin(annotation) is Annotated:
                annotation = get_args(annotation)[0]
            if get_origin(annotation) is Literal:
                function.__annotations__[name] = str
    return function


@func(namespace="fd", name="PRICE")
@arg("provider", doc="Choose alpaca, alpha_vantage, or yahoo. Leave blank for Alpaca with credentials or Yahoo without.")
@arg("symbols", ndim=2, doc="One symbol, a comma-separated list, or a range of symbols.")
@_dropdowns
@worksheet_errors
async def price(symbols, provider: Literal["alpaca", "alpha_vantage", "yahoo"] = _OMITTED_PROVIDER):
    """Fetch market prices and spill Symbol, Time, and Price."""
    client = _market_client(provider)
    name, source = client._resolve_provider("price")
    rows = [["Symbol", "Time", "Price"]]
    for symbol in _worksheet_symbols(symbols):
        quote, stamp = await client._price(source, name, symbol, with_time=True)
        rows.append([symbol, _utc_time(stamp), quote])
    return rows


@func(namespace="fd", name="SNAPSHOT")
@arg("provider", doc="Choose alpaca, alpha_vantage, or yahoo. Leave blank for Alpaca with credentials or Yahoo without.")
@arg("symbols", ndim=2, doc="One symbol, a comma-separated list, or a range of symbols.")
@_dropdowns
@worksheet_errors
async def snapshot(symbols, provider: Literal["alpaca", "alpha_vantage", "yahoo"] = _OMITTED_PROVIDER):
    """Spill a market watchlist. Format Daily Change as a percentage in Excel."""
    data = await _market_client(provider).snapshot(_worksheet_symbols(symbols))
    values = data.astype(object).where(data.notna(), None)
    values["Status"] = values["Status"].map(snapshot_status)
    return [data.columns.tolist(), *map(list, values.itertuples(index=False, name=None))]


@func(namespace="fd", name="INFO")
@arg("provider", doc="Choose alpaca, alpha_vantage, edgar, or yahoo. Leave blank for Alpaca with credentials or Yahoo without.")
@arg("symbol", ndim=2, doc="One market symbol or an SEC CIK for SEC EDGAR.")
@_dropdowns
@worksheet_errors
async def info(symbol, provider: Literal["alpaca", "alpha_vantage", "edgar", "yahoo"] = _OMITTED_PROVIDER):
    """Fetch asset or quote information and spill Field and Value."""
    provider = _option(_provider_or_default(provider))
    client = _sec_client() if provider == "edgar" else _market_client(provider)
    fields = await client.fields(_worksheet_symbol(symbol))
    if provider in (None, "alpaca") and "Time" in fields:
        fields["Time"] = _utc_time(fields["Time"])
    return _info_rows(fields)


@func(namespace="fd", name="HISTORY")
@arg("provider", doc="Choose alpaca, alpha_vantage, or yahoo. Leave blank for Alpaca with credentials or Yahoo without.")
@arg("frequency", doc="d = Daily (default), w = Weekly, m = Monthly.")
@arg("symbols", ndim=2, doc="One symbol, a comma-separated list, or a range of symbols.")
@_dropdowns
@worksheet_errors
async def history(symbols, start, end, frequency: HistoryFrequency = "d",
                  provider: Literal["alpaca", "alpha_vantage", "yahoo"] = _OMITTED_PROVIDER):
    """Fetch price history with an exclusive end date."""
    client = _market_client(provider)
    requested = _worksheet_symbols(symbols)
    data = await client.history(
        requested, start=_worksheet_date(start), end=_worksheet_date(end), frequency=frequency,
    )
    return _history_rows(data, requested[0])


async def _event_table(method, symbols, start, end):
    data = await method(_worksheet_symbols(symbols), _worksheet_date(start), _worksheet_date(end))
    values = data.astype(object).where(data.notna(), None)
    return [data.columns.tolist(), *map(list, values.itertuples(index=False, name=None))]


@func(namespace="fd", name="DIVIDENDS")
@arg("symbols", ndim=2, doc="One ticker, a comma-separated list, or a range of tickers.")
@worksheet_errors
async def dividends(symbols, start, end):
    """List Alpaca cash and stock dividends by ex-date. End is exclusive."""
    return await _event_table(AsyncClient().dividends, symbols, start, end)


@func(namespace="fd", name="ACTIONS")
@arg("symbols", ndim=2, doc="One ticker, a comma-separated list, or a range of tickers.")
@worksheet_errors
async def actions(symbols, start, end):
    """List all Alpaca corporate actions by event date. End is exclusive."""
    return await _event_table(AsyncClient().actions, symbols, start, end)


@func(namespace="fd", name="SPLITS")
@arg("symbols", ndim=2, doc="One ticker, a comma-separated list, or a range of tickers.")
@worksheet_errors
async def splits(symbols, start, end):
    """List Alpaca forward and reverse splits by ex-date. End is exclusive."""
    return await _event_table(AsyncClient().splits, symbols, start, end)


@func(namespace="fd", name="SHARES")
@arg("symbols", ndim=2, doc="One ticker, a comma-separated list, or a range of tickers.")
@worksheet_errors
async def shares(symbols, start, end):
    """List SEC EDGAR shares outstanding by measurement date. End is exclusive."""
    return await _event_table(AsyncClient().shares, symbols, start, end)


@func(namespace="fd", name="MARKETCAP")
@arg("symbols", ndim=2, doc="One ticker, a comma-separated list, or a range of tickers.")
@worksheet_errors
async def marketcap(symbols, start, end):
    """Estimate daily market cap from Alpaca closes, splits and prior EDGAR filings. End is exclusive."""
    return await _event_table(AsyncClient().marketcap, symbols, start, end)


@func(namespace="fd", name="FRED")
@arg("series_ids", ndim=2, doc="One FRED series ID, comma-separated IDs, or a range of IDs.")
@arg("frequency", doc=(
    "native (default), d daily, w weekly (Fri), bw biweekly (Wed), m monthly, q quarterly, "
    "sa semiannual, a annual. Weekly Mon-Sun: wem, wetu, wew, weth, wef, wesa, wesu. "
    "Biweekly: bwem Mon, bwew Wed."
))
@_dropdowns
@worksheet_errors
async def fred(series_ids, start=None, end=None,
               frequency: FredFrequency = "native"):
    """Download FRED observations without an API key."""
    result = await AsyncClient(provider="fred").fred(
        _worksheet_symbols(series_ids), _worksheet_date(start) if start else None,
        _worksheet_date(end) if end else None, frequency,
    )
    return [["Date", *result.columns], *(
        [day.to_pydatetime(), *(float(value) if pd.notna(value) else "" for value in values)]
        for day, *values in result.itertuples(name=None)
    )]


@func(namespace="fd", name="FRED_INFO")
@arg("series_id", doc="One FRED series ID, such as DGS10.")
@worksheet_errors
async def fredinfo(series_id: str):
    """Return keyless FRED metadata as Field and Value rows."""
    result = await AsyncClient(provider="fred").fred_info(series_id)
    return [list(result.columns), *result.values.tolist()]


@func(namespace="fd", name="FRED_SEARCH")
@arg("hyperlink", doc="Add a clickable link beside the URL. Defaults to TRUE.")
@worksheet_errors
async def fredsearch(hyperlink: bool = True, caller: Caller = _OMITTED_CALLER):
    """Return the FRED website URL."""
    result = [["URL"], [_FRED_URL]]
    if hyperlink and caller is not None:
        return xw.WithScript(result, "write_fred_search_link",
                             args=[caller.sheet_name, caller.address])
    return result


@script
async def write_fred_search_link(book: xw.BookAsync, sheet_name: str, address: str):
    anchor = book.sheets[sheet_name][address]
    url_cell = anchor.offset(1, 0)
    if await url_cell.get_value() != _FRED_URL:
        return
    url_address = url_cell.get_address(False, False)
    links = anchor.offset(0, 1).resize(2, 1).options(ndim=2)
    formulas = [[_LINK_HEADER], [f'=HYPERLINK({url_address},"FRED SEARCH")']]
    await _write_links(book, links, formulas, "Leave the column next to the FRED URL empty for the link")
    await _format_links(book, links.offset(1, 0).resize(1, 1))


async def _write_fred_search_links(book: xw.BookAsync, event: xw.Event):
    if not event.address or not event.sheet:
        return
    sheet = book.sheets[event.sheet]
    for address in event.address.split(","):
        anchor = sheet[address]
        if anchor.shape != (1, 1):
            continue
        source = await anchor.get_formula()
        if not isinstance(source, str) or not source.strip().upper().endswith("FD.FRED_SEARCH()"):
            continue
        link = anchor.offset(0, 1).options(ndim=2)
        url_cell = anchor.get_address(False, False)
        formula = f'=HYPERLINK({url_cell},"FRED SEARCH")'
        await _write_links(book, link, [[formula]],
                           "Leave the cell to the right of FD.FRED_SEARCH empty for the link")
        await _format_links(book, link)


@func(namespace="fd", name="FINANCIALS")
@arg("provider", doc="Choose edgar, alpha_vantage, or yahoo. Leave blank for EDGAR.")
@arg("fields", doc="Choose default or all (EDGAR only).")
@arg("statement", doc="Choose income (default), balance_sheet, or cash_flow.")
@arg("frequency", doc="a = Annual (default), q = Quarterly, ttm = Trailing twelve months (Yahoo income and cash flow only).")
@arg("symbol", ndim=2, doc="One equity symbol.")
@_dropdowns
@worksheet_errors
async def financials(symbol, statement: FinancialStatement = "income",
                     frequency: FinancialFrequency = "a", start=None, end=None,
                     provider: Literal["edgar", "alpha_vantage", "yahoo"] = DEFAULT_FINANCIALS_PROVIDER,
                     fields: Literal["default", "all"] = "default"):
    """Fetch financial statements with measures as rows."""
    provider = _option(_provider_or_default(provider, DEFAULT_FINANCIALS_PROVIDER))
    fields = _option(fields)
    if provider == "edgar":
        client = _sec_client()
    elif provider in ("alpha_vantage", "yahoo"):
        client = _market_client(provider)
    else:
        raise ValueError('Choose provider="edgar", "alpha_vantage", or "yahoo"')
    if fields == "all" and provider != "edgar":
        raise ValueError('fields="all" is only available with SEC EDGAR')
    if fields not in ("default", "all"):
        raise ValueError('Choose fields="default" or "all"')
    data = await client.financials(
        _worksheet_symbol(symbol), statement=statement, frequency=frequency,
        start=_worksheet_date(start) if start else None,
        end=_worksheet_date(end) if end else None,
        fields="all" if fields == "all" else None,
    )
    values = data.T.astype(object)
    values = values.where(values.notna(), None)
    rows = [["Measure", *values.columns]]
    units = data.attrs.get("sec_edgar_display_units")
    if units:
        rows.append(["Reported units and period", *(units[day] for day in values.columns)])
    rows.extend(map(list, values.itertuples(name=None)))
    return rows


def _filing_link_formulas(anchor, count):
    formulas = [[_LINK_HEADER]]
    for i in range(1, count + 1):
        url_cell = anchor.offset(i, len(FILING_COLUMNS) - 1).get_address(False, False)
        formulas.append([f'=HYPERLINK({url_cell},"View Filing")'])
    return formulas


async def _write_links(book, links, formulas, occupied_message):
    existing = await links.get_formula()
    if any(current[0] not in (None, "", expected[0])
           for current, expected in zip(existing, formulas)):
        raise ValueError(occupied_message)
    links.formula = formulas
    await book.flush()


async def _format_links(book, links):
    async with book.officejs():
        font = links.api.format.font
        font.color = "#0563C1"
        font.underline = "Single"


@script
async def write_filing_links(book: xw.BookAsync, sheet_name: str, address: str, count: int):
    anchor = book.sheets[sheet_name][address]
    if await anchor.get_value() != FILING_COLUMNS[0]:
        return
    links = anchor.offset(0, len(FILING_COLUMNS)).resize(count + 1, 1).options(ndim=2)
    await _write_links(book, links, _filing_link_formulas(anchor, count),
                       "Leave the column next to Filing URL empty for the filing links")
    if count:
        await _format_links(book, links.offset(1, 0).resize(count, 1))


async def clear_removed_filing_links(book: xw.BookAsync, event: xw.Event):
    """Handle workbook link events registered by the workbook itself."""
    if not event.address or not event.sheet:
        return
    tracked = [(key, count) for key, count in _filing_link_ranges.items()
               if key[:2] == (book.name, event.sheet)]
    if not tracked:
        return
    sheet = book.sheets[event.sheet]
    edited = [sheet[address] for address in event.address.split(",")]
    for key, count in tracked:
        anchor = sheet[key[2]]
        if not any(region.row <= anchor.row < region.row + region.shape[0]
                   and region.column <= anchor.column < region.column + region.shape[1]
                   for region in edited):
            continue
        formula = await anchor.get_formula()
        if isinstance(formula, str) and "FD.FILINGS(" in formula.upper():
            continue
        first_link = anchor.offset(0, len(FILING_COLUMNS))
        links = first_link.resize(count + 1, 1).options(ndim=2)
        existing = await links.get_formula()
        for i, (current, expected) in enumerate(zip(existing, _filing_link_formulas(anchor, count))):
            if current == expected:
                first_link.offset(i, 0).resize(1, 1).clear_contents()
        await book.flush()
        _filing_link_ranges.pop(key, None)


@func(namespace="fd", name="FILINGS")
@arg("symbol", ndim=2, doc="One SEC ticker or CIK.")
@arg("form", doc="Choose all, 8-k, 10-k, 10-q, proxy, or ownership.")
@arg("hyperlink", doc="Add clickable filing links beside the URLs. Defaults to TRUE.")
@_dropdowns
@worksheet_errors
async def filings(symbol, form: FilingType = "all", start=None, end=None,
                  hyperlink: bool = True, caller: Caller = _OMITTED_CALLER):
    """List SEC filings and official document URLs, newest first."""
    cik = symbol
    if (isinstance(symbol, (list, tuple)) and len(symbol) == 1
            and isinstance(symbol[0], (list, tuple)) and len(symbol[0]) == 1):
        cik = symbol[0][0]
    if (isinstance(cik, Real) and not isinstance(cik, bool) and
            1 <= cik <= 9_999_999_999 and cik == int(cik)):
        ticker = str(int(cik))
    else:
        ticker = _worksheet_symbol(symbol)
    rows = await SecEdgarProvider(use_proxy=True).filings(
        ticker, start=_worksheet_date(start) if start else None,
        end=_worksheet_date(end) if end else None, forms=form,
    )
    result = [list(FILING_COLUMNS), *rows]
    if hyperlink and caller is not None:
        return xw.WithScript(result, "write_filing_links",
                             args=[caller.sheet_name, caller.address, len(rows)])
    return result


@func(namespace="fd", name="RETURN")
@arg("fd", ndim=2, err_to_str=True, doc="The FD.HISTORY spill, such as A1#.")
@arg("column", doc='Choose "Close" or "AdjClose" from the history spill.')
@arg("display_name", doc="Header for the output column, such as Return close.")
@arg("type", doc='Choose "arith" (arithmetic, default) or "log" (logarithmic).')
@_dropdowns
@worksheet_errors
async def returns(
    fd,
    column: Annotated[Literal["Close", "AdjClose"], {"tooltips": {
        "Close": "Use the closing price.",
        "AdjClose": "Use the adjusted closing price.",
    }}],
    display_name: str,
    type: Annotated[
        Literal["arith", "log"],
        {"tooltips": {
            "arith": "Arithmetic return (current / previous - 1).",
            "log": "Logarithmic return (LN(current / previous)).",
        }},
    ] = "arith",
):
    """Calculate returns from a history spill, restarting at each symbol."""
    column, type = _validate_returns(column, display_name, type)
    if not fd or not {"Symbol", column}.issubset(fd[0]):
        raise ValueError("Pass the FD.HISTORY spill, such as A1#, with its header row")
    header, *rows = fd
    if any(len(row) != len(header) for row in rows):
        raise ValueError("FD.RETURN expects a rectangular history spill")
    symbol_index = header.index("Symbol")
    price_index = header.index(column)

    history = pd.DataFrame(
        ((row[symbol_index], row[price_index]) for row in rows),
        columns=["Symbol", column], dtype=object,
    )
    result = await AsyncClient.returns(history, column, display_name, type, _excel_output=True)
    return [list(result.columns), *result.values.tolist()]


@func(namespace="fd", name="PLOT")
@arg("fd", ndim=2, err_to_str=True, doc="The full spill, such as A1#, including its header row.")
@arg("column", doc="Optional header. Defaults to all FRED series or the column after Date.")
@worksheet_errors
async def plot(fd, column=None, caller: Caller = _OMITTED_CALLER):
    """Insert or refresh a large picture anchored at the formula cell."""
    data = _plot_data(fd)
    selected = AsyncClient._plot_columns(data, column)
    column = selected[0] if len(selected) == 1 else None
    figure = await AsyncClient.plot(data, column)
    if caller is None:
        return figure
    columns = list(dict.fromkeys([*(name for name in ("Symbol", "Date") if name in data), *selected]))
    payload = data[columns].to_json(orient="split", date_format="iso", double_precision=15, index=False)
    revision = sha256(f"{column}\0{payload}".encode()).hexdigest()
    key = _plot_key(caller.book_name, caller.sheet_name, caller.address)
    _latest_plot_updates[key] = revision
    return xw.WithScript(figure, "update_plot_picture",
                         args=[caller.sheet_name, caller.address, revision, payload, column or ""])


def _plot_data(fd):
    if not fd or not all(isinstance(header, str) and header.strip() for header in fd[0]):
        raise ValueError("Pass the full Findatrix spill, such as A1#, with its header row")
    header, *rows = fd
    if any(len(row) != len(header) for row in rows):
        raise ValueError("FD.PLOT expects a rectangular spill")
    data = pd.DataFrame(rows, columns=header)
    if "Date" in data:
        if pd.api.types.is_numeric_dtype(data["Date"]):
            data["Date"] = data["Date"].map(lambda value: _worksheet_date(value) if pd.notna(value) else pd.NaT)
        else:
            dates = pd.to_datetime(data["Date"], format="ISO8601", errors="coerce")
            if dates.notna().any():
                data["Date"] = dates
    return data


def _place_plot(sheet, anchor, figure, name):
    width, height = 360, 202.5
    picture = sheet.pictures.add(
        figure, name=name, update=True, anchor=sheet[anchor],
        width=width, height=height, export_options={"dpi": 160},
    )
    # Updating a named picture can preserve its previous size.
    picture.width = width
    picture.height = height


def _plot_key(book_name, sheet_name, address):
    return book_name, sheet_name, address.replace("$", "").upper()


@script
def update_plot_picture(book: xw.Book, sheet_name: str, address: str,
                        revision: str, payload: str, column: str):
    """Refresh only the chart belonging to the formula that scheduled this run."""
    key = _plot_key(book.name, sheet_name, address)
    if _latest_plot_updates.get(key, revision) != revision:
        return
    sheet = book.sheets[sheet_name]
    encoded = json.loads(payload)
    figure = AsyncClient._plot_figure(_plot_data([encoded["columns"], *encoded["data"]]), column or None)
    _place_plot(sheet, address, figure, f"Findatrix Plot {key[2]}")


async def _read_plot_range(book, sheet, address):
    address = address.strip()
    if address.endswith("#"):
        async with book.officejs() as ctx:
            source = ctx.workbook.worksheets.getItem(sheet.name).getRange(address[:-1])
            spill = source.getSpillingToRange()
            spill.load("values")
            await ctx.sync()
            return spill.values
    return await sheet[address].options(ndim=2, err_to_str=True).get_value()


@script
async def insert_plot(book: xw.BookAsync, data_range: str = "A1#", column: str = "Close",
                      anchor: str = "L2", extra_range: str = ""):
    """Insert a large Findatrix chart on the active sheet. Rerun to refresh it."""
    sheet = book.sheets.active
    data = await _read_plot_range(book, sheet, data_range)
    if extra_range.strip():
        extra = await _read_plot_range(book, sheet, extra_range)
        if len(extra) != len(data):
            raise ValueError("The data and extra ranges must have the same number of rows")
        data = [list(left) + list(right) for left, right in zip(data, extra)]
    figure = await AsyncClient.plot(_plot_data(data), column)
    _place_plot(sheet, anchor, figure, "Findatrix Plot")
    await book.flush()
