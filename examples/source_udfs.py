"""Register the Findatrix source UDFs in an xlwings Lite test workbook."""

import importlib
import sys
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Literal, cast, get_args, get_origin

import xlwings as xw
from xlwings import arg, func, script

if TYPE_CHECKING:
    from xlwings import Caller
else:
    Caller = getattr(xw, "Caller", object)

FilingType = Literal["all", "8-k", "10-k", "10-q", "proxy", "ownership"]
_OMITTED_CALLER = cast(Caller, None)


@lru_cache(maxsize=1)
def _load_udfs():
    source = "/findatrix_src"
    if not (Path(source) / "findatrix" / "udfs.py").is_file():
        raise FileNotFoundError(f"Mount the Findatrix src folder at {source}")
    if source in sys.path:
        sys.path.remove(source)
    sys.path.insert(0, source)

    # xlwings Lite can reuse a Python session that already imported the wheel.
    for name in list(sys.modules):
        if name == "findatrix" or name.startswith("findatrix."):
            del sys.modules[name]
    importlib.invalidate_caches()
    return importlib.import_module("findatrix.udfs")


def _desktop_text_options(function):
    """Register enum arguments as text in desktop Excel."""
    try:
        Office = importlib.import_module("js").Office
        use_text_options = str(Office.context.platform).casefold() in ("pc", "mac")
    except (ImportError, AttributeError):
        use_text_options = False

    if use_text_options:
        for name, annotation in function.__annotations__.items():
            if get_origin(annotation) is Annotated:
                annotation = get_args(annotation)[0]
            if get_origin(annotation) is Literal:
                function.__annotations__[name] = str
    return function


@func(namespace="fd", name="PRICE")
@arg("symbols", ndim=2, doc="One symbol, a comma-separated list, or a range of symbols.")
@_desktop_text_options
async def price(symbols, provider: Literal["alpaca", "alpha_vantage", "yahoo"] = "alpaca"):
    return await _load_udfs().price(symbols, provider)


@func(namespace="fd", name="SNAPSHOT")
@arg("symbols", ndim=2, doc="One symbol, a comma-separated list, or a range of symbols.")
@_desktop_text_options
async def snapshot(symbols, provider: Literal["alpaca", "alpha_vantage", "yahoo"] = "alpaca"):
    return await _load_udfs().snapshot(symbols, provider)


@func(namespace="fd", name="INFO")
@arg("symbol", ndim=2)
@_desktop_text_options
async def info(symbol, provider: Literal["alpaca", "alpha_vantage", "edgar", "yahoo"] = "alpaca"):
    return await _load_udfs().info(symbol, provider)


@func(namespace="fd", name="HISTORY")
@arg("symbols", ndim=2, doc="One symbol, a comma-separated list, or a range of symbols.")
@_desktop_text_options
async def history(
    symbols, start, end,
    interval: Annotated[
        Literal["d", "w", "m"],
        {"tooltips": {"d": "Daily", "w": "Weekly", "m": "Monthly"}},
    ] = "d",
    provider: Literal["alpaca", "alpha_vantage", "yahoo"] = "alpaca",
):
    return await _load_udfs().history(symbols, start, end, interval, provider)


@func(namespace="fd", name="FRED")
@arg("series_ids", ndim=2, doc="One FRED series ID, comma-separated IDs, or a range of IDs.")
@arg("frequency", doc="Native frequency or a FRED aggregation code.")
@_desktop_text_options
async def fred(
    series_ids, start=None, end=None,
    frequency: Annotated[
        Literal["native", "d", "w", "wem", "wetu", "wew", "weth", "wef", "wesa", "wesu",
                "bw", "bwem", "bwew", "m", "q", "sa", "a"],
        {"tooltips": {
            "native": "Native frequency (default)",
            "d": "Daily", "w": "Weekly, Friday", "wem": "Weekly, Monday",
            "wetu": "Weekly, Tuesday", "wew": "Weekly, Wednesday", "weth": "Weekly, Thursday",
            "wef": "Weekly, Friday", "wesa": "Weekly, Saturday", "wesu": "Weekly, Sunday",
            "bw": "Biweekly, Wednesday", "bwem": "Biweekly, Monday", "bwew": "Biweekly, Wednesday",
            "m": "Monthly", "q": "Quarterly", "sa": "Semiannual", "a": "Annual",
        }},
    ] = "native",
):
    return await _load_udfs().fred(series_ids, start, end, frequency)


@func(namespace="fd", name="FRED_INFO")
@arg("series_id", doc="One FRED series ID, such as UNRATE.")
async def fredinfo(series_id: str):
    return await _load_udfs().fredinfo(series_id)


@func(namespace="fd", name="FRED_SEARCH")
@arg("hyperlink", doc="Add a clickable link beside the URL. Defaults to TRUE.")
async def fredsearch(hyperlink: bool = True, caller: Caller = _OMITTED_CALLER):
    return await _load_udfs().fredsearch(hyperlink, caller=caller)


@script
async def write_fred_search_link(book: xw.BookAsync, sheet_name: str, address: str):
    await _load_udfs().write_fred_search_link(book, sheet_name, address)


@script
async def write_filing_links(book: xw.BookAsync, sheet_name: str, address: str, count: int):
    await _load_udfs().write_filing_links(book, sheet_name, address, count)


@func(namespace="fd", name="FINANCIALS")
@arg("symbol", ndim=2)
@_desktop_text_options
async def financials(
    symbol,
    statement: Annotated[
        Literal["income", "balance_sheet", "cash_flow"],
        {"tooltips": {
            "income": "Income statement (default).",
            "balance_sheet": "Balance sheet. Choose annual or quarterly frequency.",
            "cash_flow": "Cash flow statement.",
        }},
    ] = "income",
    frequency: Annotated[
        Literal["annual", "quarterly", "trailing"],
        {"tooltips": {
            "annual": "Annual reporting periods (default).",
            "quarterly": "Quarterly reporting periods.",
            "trailing": "Yahoo only. Trailing figures for income and cash flow statements.",
        }},
    ] = "annual",
    start=None, end=None,
    provider: Literal["edgar", "alpha_vantage", "yahoo"] = "edgar",
    fields: Literal["default", "all"] = "default",
):
    return await _load_udfs().financials(symbol, statement, frequency, start, end, provider, fields)


@func(namespace="fd", name="FILINGS")
@arg("symbol", ndim=2, doc="One SEC ticker or CIK.")
@arg("type", doc="Choose all, 8-k, 10-k, 10-q, proxy, or ownership.")
@arg("hyperlink", doc="Add clickable filing links beside the URLs. Defaults to TRUE.")
@_desktop_text_options
async def filings(symbol, type: FilingType = "all", start=None, end=None,
                  hyperlink: bool = True, caller: Caller = _OMITTED_CALLER):
    return await _load_udfs().filings(symbol, type, start, end, hyperlink, caller=caller)


@func(namespace="fd", name="RETURN")
@arg("fd", ndim=2, err_to_str=True, doc="The FD.HISTORY spill, such as A1#.")
@arg("column", doc='Choose "Close" or "Adj Close" from the history spill.')
@arg("display_name", doc="Header for the output column, such as Return close.")
@arg("type", doc='Choose "arith" (arithmetic, default) or "log" (logarithmic).')
@_desktop_text_options
async def returns(fd, column: Annotated[Literal["Close", "Adj Close"], {"tooltips": {
    "Close": "Use the closing price.",
    "Adj Close": "Use the adjusted closing price.",
}}], display_name: str,
            type: Annotated[Literal["arith", "log"], {"tooltips": {
    "arith": "Arithmetic return (current / previous - 1).",
    "log": "Logarithmic return (LN(current / previous)).",
}}] = "arith"):
    return await _load_udfs().returns(fd, column, display_name, type)


@func(namespace="fd", name="PLOT")
@arg("fd", ndim=2, err_to_str=True, doc="The full spill, such as A1#, including its header row.")
@arg("column", doc="Optional header. Defaults to all FRED series or the column after Date.")
async def plot(fd, column=None, caller: Caller = _OMITTED_CALLER):
    return await _load_udfs().plot(fd, column, caller=caller)


@script
def update_plot_picture(book: xw.Book, sheet_name: str, address: str,
                        revision: str, payload: str, column: str):
    _load_udfs().update_plot_picture(book, sheet_name, address, revision, payload, column)


@script
async def insert_plot(book: xw.BookAsync, data_range: str = "A1#", column: str = "Close",
                      anchor: str = "L2", extra_range: str = ""):
    """Insert or refresh a large chart on the active worksheet."""
    await _load_udfs().insert_plot(book, data_range, column, anchor, extra_range)
