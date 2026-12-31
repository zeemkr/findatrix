# API and provider guide

Use `Client()` for synchronous calls in desktop scripts and compatible Pyodide sessions. Use `AsyncClient()` with `await` in async code. With no provider specified, market methods use Alpaca with a configured key and secret, or Yahoo Finance otherwise. Financials and filings use SEC EDGAR, and FRED methods use FRED. Set `provider` in the constructor or assign `client.provider` before a request. For linked Stocks data, use either client and assign the workbook to `client.providers["excel"].book`.

In regular desktop Python, create `Client()` or `Client(provider="...")` and call its methods directly. With `AsyncClient`, await the same retrieval methods. The available methods
depend on the provider. The synchronous client uses the same credentials,
paid settings, and return formats as the async client. In desktop Python
with an active event loop, use the async `AsyncClient`. In desktop scripts,
`Client(provider="yahoo")` and `AsyncClient(provider="yahoo")`
connect directly over HTTPS without an API key.

### Worksheet errors

By default, `FD_ERROR_MODE=message` shows validation and data errors in the cell. Credential and proxy errors can return a two-column guide. Set `FD_ERROR_MODE=excel` for native Excel errors and `IFERROR()` support. In both modes, `FD.SNAPSHOT` retains per-symbol errors in Status. Unexpected exceptions still propagate. Python clients retain their usual exceptions and `history(on_error="collect")` behavior. See [Excel error messages](environment-variables.md#excel-error-messages).

### Dividends, corporate actions, outstanding shares and daily market capitalization

Alpaca Basic supports both dividend and corporate action queries. Dividends use the ex-date. Cash dividends report the per-share amount in `Amount`. Stock dividends report additional shares per share in `StockRate`. Missing fields are blank.

`actions` includes all action types returned by Alpaca. It uses the ex-date, then the effective date, then the processing date when earlier choices are unavailable. Each matching requested ticker gets a row. `Details` contains the original record as JSON. Alpaca filters by processing date, so Findatrix requests seven extra days on each side before filtering locally. Events processed outside that buffer may be missed.

Use the default client to access these methods. Both Python clients return the same long-form tables as Excel, grouped by ticker in input order, then by date. The start date is inclusive and the end date is exclusive. Use ISO dates or Python dates. Excel also accepts date cells. Multiple tickers can be comma-separated, supplied as a Python list or entered in an Excel range read column by column.

```excel
=FD.DIVIDENDS("AAPL,NVDA,GE",DATE(2020,1,1),DATE(2025,1,1))
=FD.ACTIONS("AAPL,NVDA,GE",DATE(2020,1,1),DATE(2025,1,1))
=FD.SPLITS("AAPL,NVDA,GE",DATE(2020,1,1),DATE(2025,1,1))
=FD.SHARES(A2:A5,DATE(2023,1,1),DATE(2025,1,1))
=FD.MARKETCAP(A2:A5,DATE(2024,1,1),DATE(2025,1,1))
```

```python
from findatrix import Client

client = Client()
args = (["AAPL", "NVDA"], "2024-01-01", "2025-01-01")
dividends = client.dividends(*args)
actions = client.actions(*args)
splits = client.splits(*args)
shares = client.shares(*args)
caps = client.marketcap(*args)
```

In an async function, use `client = AsyncClient()` and await each call, for example `caps = await client.marketcap(*args)`. For a market cap table starting in D2, use `=FD.PLOT(D2#)`.

- **Splits** uses [Alpaca corporate actions](https://docs.alpaca.markets/us/reference/corporateactions-1). Date is the ex-date. Factor equals new shares divided by old shares. A 1-for-10 reverse split has factor 0.1. The request includes seven days on either side to account for differences between processing dates and ex-dates.
- **Shares** uses cached SEC Company Facts. Date is the measurement date, which may precede FilingDate. For each filing, Findatrix prefers the cover-page count (`dei:EntityCommonStockSharesOutstanding`) and otherwise takes the latest balance-sheet count (`us-gaap:CommonStockSharesOutstanding`). See the [SEC guidance on these tags](https://www.sec.gov/newsroom/whats-new/osd-announcement-2210-dqreminder-entitycommonstocksharesoutstanding). A later filing may report a measurement inside the requested range.
- **MarketCap** is an estimate in USD for ordinary US shares. It multiplies the raw daily close by the most recent eligible share count, adjusted for splits after its measurement date through the trading day. Reports become eligible the day after filing to avoid using after-hours disclosures at that day's close. The calculation looks back before the requested range and leaves Shares and MarketCap blank before the first eligible count. It uses trading days with Alpaca bars and waits until 4 p.m. New York time plus the applicable SIP delay, even on early-close days.

Alpaca credentials are required for dividends, actions, splits and market cap. There is no Yahoo fallback for these methods. Shares and market cap also require `FD_EDGAR_USER_AGENT` in desktop Python. Studio uses the configured EDGAR proxy. If explicitly selecting a provider, use `alpaca` for dividends, actions, splits and market cap and `edgar` for shares. Market cap always needs both sources.

These estimates cannot capture unreported issuance or buybacks. Late or missing events, stale filings, and changes of ticker can distort results. Use single-class common stocks. Company-wide share counts can be unsuitable for multiple share classes, ADRs and funds.

### Text options

Text options in Excel, `Client`, and `AsyncClient` ignore capitalization and leading or trailing spaces. For example, `=FD.PRICE(A2," YaHoO ")` and `Client(provider=" YaHoO ").price("AAPL")` both select Yahoo Finance.

This applies to providers, frequencies, statements, EDGAR field modes, filing types, return types, return and plot column selectors, and `on_error`. For example, `" adjclose "` selects `AdjClose`. Internal spaces still matter. Use exact names for raw provider fields. Display names and output headers keep their original spelling.

### Selecting a provider

Both `Client` and `AsyncClient` treat empty and whitespace-only provider names as `None`. For example, `Client(provider="")` starts with method-specific defaults, and `client.provider = " "` restores them after an explicit selection.

With `client.provider = None`, both clients check Alpaca credentials at call time for `price()`, `snapshot()`, `history()`, `fields()`, and `field_names()`. Constructor arguments take precedence over environment variables for each credential. If either the key or secret is missing or blank, the call uses Yahoo Finance. This leaves `client.provider` and `DEFAULT_PROVIDERS` unchanged.

Explicitly naming a provider disables fallback. Missing credentials then raise `DataError` in Python. Excel shows setup guidance in message mode. Rejected credentials, rate limits and request errors never trigger a provider switch.

The market defaults are defined in `findatrix.core` as `DEFAULT_MARKET_PROVIDER = "alpaca"` and `FALLBACK_MARKET_PROVIDER = "yahoo"`. If a market method defaults to Alpha Vantage, the same check uses its API key. Yahoo requires no key. Financial statements, filings and FRED do not use this fallback.

Custom market providers can implement a synchronous `has_credentials()` returning a boolean. Findatrix checks it before requesting data. A provider without this method handles its own authentication.

Both clients validate names against their registered providers, including custom providers. An unknown name raises `ValueError` and leaves the selection unchanged. Selecting a provider applies to all retrieval methods, including `fred()` and `fred_info()`. Unsupported methods raise `DataError`. Plotting and returns use local data.

Set `client.provider = None` to select the provider for each method from `findatrix.DEFAULT_PROVIDERS`. This is the initial setting for both clients. For concurrent requests to different providers, use separate clients. Excel formulas select providers independently.

```python
from findatrix import Client

client = Client(provider="yahoo")
prices = client.price("AAPL")
client.provider = "edgar"
income = client.financials("AAPL")
client.provider = None
rates = client.fred("DGS10")
```

### xlwings Studio workbook scripts

Add a script to xlwings Studio, paste the example, and run its decorated
function on a blank worksheet. Use `Client` with `xw.Book` to write DataFrames
directly. The [market data example](../examples/market_data.py) uses the default
provider for each request.

```python
import xlwings as xw
from findatrix import Client
from xlwings import script


@script
def load_market_data(book: xw.Book):
    client = Client()
    sheet = book.sheets.active

    prices = client.price(["AAPL", "MSFT"])
    yields = client.fred("DGS10", start="2025-01-01", end="2025-02-01")

    sheet["A1"].value = prices
    sheet["D1"].value = yields
```

Other synchronous examples include [market snapshots](../examples/market_snapshot.py),
[FRED observations](../examples/fred_observations.py), [financial statements](../examples/financial_statements.py)
and a [custom provider with sample data](../examples/custom_provider.py).

#### Advanced workbook scripts

Use [the async version](../examples/market_data_async.py) when the host cannot
run synchronous Pyodide calls. Both clients support linked Excel Stocks
and workbook export helpers. With `AsyncClient` and `xw.BookAsync`, await
each data request and workbook helper.

```python
import xlwings as xw
from findatrix import AsyncClient
from xlwings import script


@script
async def load_market_data_async(book: xw.BookAsync):
    client = AsyncClient()
    sheet = book.sheets.active

    prices = await client.price(["AAPL", "MSFT"])
    yields = await client.fred("DGS10", start="2025-01-01", end="2025-02-01")

    sheet["A1"].value = prices
    sheet["D1"].value = yields
```

See [Paid plans and API key setup](paid-provider-setup.md) for enrollment, credentials, and CORS.dev Connections.

### Credentials and Pyodide

In a compatible Pyodide notebook or script, including xlwings Studio, use
`Client` without `await`. This example uses Alpaca credentials from the environment.

```python
from findatrix import Client

client = Client(provider="alpaca")
prices = client.price("AAPL")
history = client.history("AAPL", start="2025-01-01", end="2025-02-01")
```

The host must support JavaScript Promise Integration (JSPI) and invoke Python
in a context where [Pyodide run_sync](https://pyodide.org/en/stable/usage/api/python-api/ffi.html#pyodide.ffi.run_sync)
can suspend execution. Support can vary by browser and how a cell or script
is launched. If the bridge is unavailable, use the async API instead.

```python
from findatrix import AsyncClient

prices = await AsyncClient(provider="alpaca").price("AAPL")
```

Both clients use the same browser networking and proxy settings. No extra
`requests` installation is needed. Excel worksheet functions still use `AsyncClient`.

Findatrix uses the same `AsyncClient()` in Python, Pyodide and xlwings Studio.
Configure `book`, `stock_cells` and `price_field` on the Excel provider.
Findatrix selects the Yahoo connection automatically.
Both `Client` and `AsyncClient` resolve each credential independently. An explicit value
takes precedence over the environment. Omit it or pass `None` to use the environment,
then the provider default if one exists.

| Constructor option | Environment variable | If missing |
| --- | --- | --- |
| `alpaca_api_key` | `FD_ALPACA_API_KEY` | Required for Alpaca |
| `alpaca_api_secret` | `FD_ALPACA_API_SECRET` | Required for Alpaca |
| `alpha_vantage_api_key` | `FD_ALPHA_VANTAGE_API_KEY` | Required for Alpha Vantage |
| `edgar_user_agent` | `FD_EDGAR_USER_AGENT` | Required for direct SEC requests |
| `cors_dev_key` | `FD_CORS_DEV_KEY` | Free proxy route |

```python
from findatrix import AsyncClient

# Supply values from your application's private settings.
client = AsyncClient(alpaca_api_key=key, alpaca_api_secret=secret)
prices = await client.price("AAPL")
```

Keep secrets out of shared notebooks, browser bundles and workbook source.
Findatrix detects Pyodide using `sys.platform == "emscripten"`. In Pyodide,
including xlwings Studio, Yahoo, SEC EDGAR and FRED use a CORS proxy.
In desktop Python they use direct HTTPS. Only `proxy.cors.dev` receives the CORS.dev key.
Alpaca and Alpha Vantage use direct HTTPS in both environments.

### Python retrieval methods

Use the same `frequency` codes in Excel, `Client` and `AsyncClient`.

| Function | Default | Supported frequencies |
| --- | --- | --- |
| `history` | `d` | `d` daily, `w` weekly, `m` monthly |
| `fred` | `native` | Native series frequency, `d`, `w`, `bw` biweekly, `m`, `q` quarterly, `sa` semiannual, `a` annual and [weekday-specific codes](#fdfred) |
| `financials` | `a` | `a` annual, `q` quarterly, `ttm` trailing twelve months (Yahoo income and cash flow only) |

The methods below are available on both clients. See the [provider compatibility table](provider-compatibility.md). Both clients also support local return calculations with `returns()`.

| Method | Arguments | Result |
| --- | --- | --- |
| `fields(symbol, names=None)` | One symbol and an optional field name or iterable of field names. | Dictionary of all or selected fields. |
| `field_names(symbol)` | One symbol. | List of available field names. |
| `price(symbol)` | One symbol, an iterable of symbols, or a comma- or whitespace-delimited string | DataFrame indexed by `Symbol` with one `Price` column, including for a single symbol. |
| `dividends(symbols, start, end)` | Alpaca cash and stock dividends | One row per dividend |
| `actions(symbols, start, end)` | All Alpaca corporate actions | One row per matching ticker and action |
| `splits(symbols, start, end)` | Alpaca forward and reverse splits | One row per ticker and ex-date |
| `shares(symbols, start, end)` | SEC EDGAR Company Facts | Reported shares by measurement date and filing date |
| `marketcap(symbols, start, end)` | Alpaca and SEC EDGAR | Estimated market cap per ticker and trading day |
| `snapshot(symbols)` | Same symbol formats as `price()`. Uses Alpaca, Alpha Vantage, or Yahoo. | DataFrame with Symbol, Price, Time, Previous Close, Daily Change, and a per-symbol Status. |
| `history(symbol, *, start, end, frequency="d", on_error="raise")` | Same symbol formats as `price()`. Dates can be ISO strings or Python dates. | DataFrame indexed by `Date`, or a `(DataFrame, errors)` pair in collect mode. With Excel, `AdjClose` contains only missing values. |
| `financials(symbol, *, statement="income", frequency="a", start=None, end=None, fields=None)` | One symbol. Alpha Vantage, SEC EDGAR, or Yahoo. Supports `income`, `balance_sheet`, and `cash_flow`. | DataFrame indexed by `Date` with measures as columns |
| `filings(symbol, forms="all", start=None, end=None)` | EDGAR ticker or CIK. Accepts one category or an iterable of categories. | DataFrame of filing records, newest first. |
| `fred(series_ids, start=None, end=None, frequency="native")` | One or more FRED series IDs and optional date bounds and frequency. | DataFrame aligned on the union of observation dates, with one column per series ID. |
| `fred_info(series_id)` | One FRED series ID. | Field / Value DataFrame from the public Table Data page. |

### Calculate returns from history

Pass a `history()` DataFrame to `returns(fd, column, display_name, type="arith")`. Choose `"Close"` or `"AdjClose"`. Use `"log"` for logarithmic returns. The result keeps the input index, and the first return for each symbol is missing. For multi-symbol history, the result keeps the `(Field, Symbol)` column layout with your display name as the field. For long-form data with a `Symbol` column, the single output column resets when the symbol changes. Missing or invalid comparisons are represented by `NaN`.

```python
result = await client.returns(history, "Close", "Return close")
result = sync_client.returns(history, "AdjClose", "Return adjusted close", "log")
```

This calculation makes no provider requests.

### Plot history or returns

Findatrix installs Matplotlib as a dependency for `plot(fd, column=None)`. Pass a history, FRED, or return DataFrame. With no column specified, Findatrix plots all FRED series. For price history, it selects the column immediately after Date, or the first field when Date is the index. Both select `Close` for Findatrix history. Multi-symbol data gets one series per symbol. Both clients return a Matplotlib figure and make no provider requests.

```python
figure = await client.plot(history, "Close")
figure = sync_client.plot(returns, "Return close")
```

### Workbook helpers

Pass a range from the current xlwings Studio workbook as `target`. In a
synchronous script use `Client` with `xw.Book`. In an async script use
`AsyncClient` with `xw.BookAsync` and await each helper. Writing data from
other providers requires only the target range. For Excel data, set the
workbook on the Excel provider as shown below.

```python
import xlwings as xw
from xlwings import script
from findatrix import Client


@script
def excel_prices(book: xw.Book):
    client = Client(provider="excel")
    client.providers["excel"].book = book
    sheet = book.sheets.active
    client.write_price(client.price(["AAPL", "MSFT"]), target=sheet["A1"])
    history = client.history("AAPL", start="2025-01-01", end="2025-02-01")
    client.write_history(history, target=sheet["E1"], symbol="AAPL")
```

The [Excel workbook example](../examples/excel_workbook.py) exercises all four
helpers with a linked Stocks cell and sample financial data.

| Method | What it does |
| --- | --- |
| `write_info(data, *, target)` | Writes a `fields()` dictionary as Field and Value rows. |
| `write_price(data, *, target, retrieved_on=None)` | Writes the output of `price()` starting at `target`. Pass a date or ISO string for an optional Date column. |
| `write_history(data, *, target, symbol=None)` | Writes one row per symbol and date. Supply `symbol` for single-symbol history. |
| `write_financials(data, *, target, transpose=True)` | Writes a financials DataFrame with measures down the rows by default. Use `transpose=False` to keep the original orientation. |

Both clients expose `yahoo_proxy` and `reset_yahoo_proxy()` for the [Yahoo workbook proxy](#request-sizes-and-errors).

### Excel worksheet functions

`FD.INFO`, `FD.PRICE`, `FD.SNAPSHOT`, and `FD.HISTORY` use Alpaca when both `FD_ALPACA_API_KEY` and `FD_ALPACA_API_SECRET` are set. If either credential is missing, an omitted or blank provider selects Yahoo Finance. In `=FD.PRICE(A2,B2)`, a blank B2, a formula returning `""`, and whitespace-only text all work like `=FD.PRICE(A2)`. You can also specify `"alpaca"`, `"alpha_vantage"`, or `"yahoo"`. `FD.INFO` additionally accepts `"edgar"`. `FD.FINANCIALS` defaults to `"edgar"` and also accepts `"alpha_vantage"` or `"yahoo"`. Set up Alpaca credentials before using its formulas. EDGAR requires no API key.

Yahoo Finance formulas always use a third-party CORS proxy, including on Windows. **Your queries and the returned data are visible to the proxy server.** The default proxy is `https://proxy.cors.dev/`. Set `FD_CORS_PROXY` as a **Local** environment variable in xlwings Studio to share a proxy across Yahoo, EDGAR and FRED. `FD_YAHOO_PROXY`, `FD_EDGAR_PROXY` and `FD_FRED_PROXY` override it for their respective providers. Missing or blank values fall through to the next setting and then to the built-in default. Restart the add-in after changing variables. Use an HTTPS URL prefix that accepts the Yahoo request URL appended to it. Alpaca and Alpha Vantage connect directly.

| Formula | Spill columns |
| --- | --- |
| `FD.INFO(symbol, [provider])` | `Field`, `Value` |
| `FD.PRICE(symbols, [provider])` | `Symbol`, `Time`, `Price` |
| `FD.SNAPSHOT(symbols, [provider])` | `Symbol`, `Price`, `Time`, `Previous Close`, `Daily Change`, `Status` |
| `FD.HISTORY(symbols, start, end, [frequency], [provider])` | `Symbol`, `Date`, `Close`, `AdjClose`, `Open`, `High`, `Low`, `Volume` |
| `FD.DIVIDENDS(symbols, start, end)` | `Symbol`, `ExDate`, `Amount`, `DeclarationDate`, `RecordDate`, `PaymentDate`, `Type`, `Currency`, `StockRate`, `Special` |
| `FD.ACTIONS(symbols, start, end)` | `Symbol`, `Date`, `Action`, `Rate`, `OldRate`, `NewRate`, `ProcessDate`, `Details` |
| `FD.SPLITS(symbols, start, end)` | `Symbol`, `Date`, `SplitFrom`, `SplitTo`, `Factor` |
| `FD.SHARES(symbols, start, end)` | `Symbol`, `Date`, `Shares`, `FilingDate` |
| `FD.MARKETCAP(symbols, start, end)` | `Symbol`, `Date`, `MarketCap`, `Close`, `Shares` |
| `FD.FINANCIALS(symbol, [statement], [frequency], [start], [end], [provider], [fields])` | `Measure`, then one column per reporting date |
| `FD.FILINGS(symbol, [form], [start], [end], [hyperlink])` | `Form type`, `Form description`, `Filing date`, `Reporting date`, `Filing URL` |

Each formula spills a header row. `FD.PRICE`, `FD.SNAPSHOT`, and `FD.HISTORY` accept a symbol, a delimited string, or a range read top to bottom, one column at a time, starting on the left. Blank cells are skipped and duplicate symbols are removed in first-seen order. `FD.INFO` and `FD.FINANCIALS` take one symbol and accept a reference to a cell containing it.

**Mac workaround:** After saving `requirements.txt`, click **Update all** in xlwings Studio. If **Restart** or **Update xlwings** reports an error, try **Update all** before disabling dropdowns. Type `=FD.HISTORY(` in a blank cell to check registration.

Enter supported choices as quoted text. Argument descriptions list the choices. Findatrix enables dropdowns by default where supported. macOS does not display per-option tooltips. To disable dropdowns, set [`FD_ENABLE_DROPDOWNS=false`](environment-variables.md#optional-excel-dropdowns) in xlwings Studio and restart Studio.

```excel
=FD.INFO(A1)
=FD.PRICE("AAPL")
=FD.PRICE("AAPL, MSFT")
=FD.PRICE(A1:A10, "yahoo")
=FD.SNAPSHOT(A1:A10)
=FD.HISTORY("AAPL, MSFT", "2024-01-01", "2024-02-01")
=FD.FINANCIALS("AAPL", "balance_sheet", "q")
```

`FD.PRICE` reports the source timestamp as UTC text to the second. For Alpaca, it shows the IEX trade time or the start time of the delayed SIP minute bar used as a fallback. If the source omits the timestamp, the Time cell is blank. The `provider` argument description lists the supported providers. `FD.INFO` writes nested metadata as JSON. Date arguments accept ISO date text (`YYYY-MM-DD`), `DATE(...)`, or date cells in workbooks using the default Excel 1900 date system. For a workbook using the 1904 date system, pass ISO date text. `FD.HISTORY` uses `"d"` (daily, default), `"w"` (weekly), or `"m"` (monthly), with an inclusive start and exclusive end. `FD.FINANCIALS` defaults to annual income statements and uses the same date and frequency rules as [AsyncClient.financials()](financials.md). Missing numeric values appear blank.

`=FD.SNAPSHOT(A2:A10)` returns one row per ticker using the same market provider selection as `FD.PRICE`. Format **Daily Change** as Percentage in Excel. Its value is `Price / Previous Close - 1`. **Time** shows UTC for timestamped quotes and the trading date for Alpha Vantage. Alpaca looks up the daily close before the quote's trading date. A missing value or quote error appears in **Status** for that ticker, so other rows can still return data. Alpha Vantage starts snapshot requests at least 1.1 seconds apart and honors slower configured limits.

The workbook script calls `Client.snapshot()` and writes its DataFrame directly. [Snapshot workbook script](../examples/market_snapshot.py)

#### Avoid unnecessary API requests when Excel recalculates

Excel reevaluates volatile functions such as `TODAY()` and `NOW()` and the formulas that depend on them whenever it recalculates. With automatic calculation enabled, editing an unrelated cell can run an `FD.*` formula again even if the date stays the same. Repeated requests can slow down the workbook and use up your API quota.

For November 2026, use fixed dates. `FD.HISTORY` includes the start date and excludes the end date.

```excel
=FD.HISTORY("AAPL", DATE(2026,11,1), DATE(2026,12,1))
```

To change the dates without editing the formula, enter November 1, 2026 in `B2` and December 1, 2026 in `C2` as date values. Referencing a cell that contains `=TODAY()` still creates a volatile dependency.

```excel
=FD.HISTORY("AAPL", B2, C2)
```

[Microsoft explains how Excel recalculates volatile functions](https://learn.microsoft.com/en-us/office/client-developer/excel/excel-recalculation#volatile-and-non-volatile-functions).

#### FD.RETURN

Use `FD.RETURN(fd, column, display_name, [type])` with the full `FD.HISTORY` spill. If the history formula is in A1, pass `A1#` to include the header and every data row. Choose `"Close"` or `"AdjClose"` for the column and supply the return column header.

```excel
=FD.RETURN(A1#, "Close", "Return close")
=FD.RETURN(A1#, "AdjClose", "Return adjusted close", "log")
```

The result spills one column aligned with the history rows. The first row of each symbol has a blank return. Format the result as Percentage in Excel. Use `"arith"` (default) for current price divided by previous price minus one, or `"log"` for the natural logarithm of that ratio. A zero previous value returns `#DIV/0!`. Log returns require a positive ratio. An empty string in the input leaves the adjacent returns blank.

#### FD.PLOT

`FD.PLOT(fd, [column])` places a 360 × 202.5 point chart picture over the formula cell, with one series per symbol. Excel recalculates the formula when the supplied data changes, and Findatrix updates that cell's existing picture by name. The cell also contains an in-cell chart as a fallback. No manual script run is needed. Pass the full spill, including its header row. If you omit `column`, the plot uses the column immediately to the right of Date. That is Close for history. For FRED, it plots all series on separate lines. Supply a header to override that choice. To plot a separately spilled return column by symbol, pass the history and return spills together with `HSTACK`.

```excel
=FD.PLOT(A1#)
=FD.PLOT(A1#,"AdjClose")
=FD.PLOT(HSTACK(A1#,J1#),"Return close")
```

For a manually refreshed chart, run **insert_plot** from the xlwings Studio script menu. It defaults to the `Close` column of `A1#` and places the chart at `L2`. To plot a return spill, set `data_range` to `A1#`, `extra_range` to `J1#`, and `column` to your return header, such as `Return close`. [xlwings Studio script plots](https://studio.xlwings.org/plotting#scripts)
In this example, history begins at A1 and `FD.RETURN` begins at J1. Place the chart formula outside those spills, with room for the picture to cover the cells below and to its right. [xlwings Studio scripts triggered by formulas](https://studio.xlwings.org/custom-functions#running-a-script-after-a-custom-function)


#### CORS.dev Connection setup

Yahoo, SEC EDGAR, and FRED use the free CORS.dev route by default when routed through `https://proxy.cors.dev/`. To use a managed Connection, open **Environment Variables** in xlwings Studio, set `FD_CORS_DEV_KEY` with **Local** scope, and restart the add-in. Findatrix sends this value as `X-Cors-Key` only to `https://proxy.cors.dev` on the standard HTTPS port.

In the CORS.dev dashboard, allow the exact origin of your xlwings Studio add-in and the upstream hosts you use. Yahoo uses `query1.finance.yahoo.com` and `query2.finance.yahoo.com`, SEC EDGAR uses `www.sec.gov` and `data.sec.gov`, and FRED uses `fred.stlouisfed.org`. Leave the key blank for free access. [CORS.dev Connection documentation](https://cors.dev/docs)

#### FD.FRED

Use `FD.FRED(series_ids, [start], [end], [frequency])` to download observations from FRED's public graph CSV without an API key. Supply one ID, comma-separated IDs, or a range read top to bottom, one column at a time, starting on the left of IDs. The result has one Date column and one value column per series, aligned by date. The start date is inclusive and the end date is exclusive. Missing observations appear blank.

[FRED observations workbook script](../examples/fred_observations.py)

```excel
=FD.FRED("DGS10")
=FD.FRED("DGS2,DGS10",DATE(2025,1,1),DATE(2025,4,1))
=FD.FRED("DGS10",DATE(2025,1,1),DATE(2025,4,1),"m")
```

When a series returns no rows and you specify an end date, Findatrix checks the series' **Date Range** on FRED's public metadata page. If the exclusive end date is on or before the first observation date, Findatrix raises a `DataError` naming the series and its start date. For example, DGS10 starts on January 2, 1962, so use an end date of January 3 or later to include that observation. In a multi-series request, a confirmed out-of-range series raises the error for the whole request.

An empty weekend, holiday or gap within the series stays empty. If FRED returns HTTP 404 for a date-limited CSV request, Findatrix retries once without date limits and filters the response locally. A failed retry still raises an error. If metadata is unavailable or the start date cannot be verified, Findatrix preserves the empty result. Rows with missing values still count as observations and appear with blank values in Excel.

If the multi-series FRED formula starts in A1, use `=FD.PLOT(A1#)` to plot both series or `=FD.PLOT(A1#,"DGS10")` to select one.

The default is `native`. The dropdown inserts the short code. On Windows, the tooltip shows the full name. Weekly periods end on Friday by default (`w`). For Monday through Sunday, use `wem`, `wetu`, `wew`, `weth`, `wef`, `wesa` or `wesu`, respectively. Biweekly periods end on Wednesday (`bw` or `bwew`) or Monday (`bwem`). Use `"a"` for annual observations. FRED applies average aggregation when reducing frequency. Use a frequency at or below the series' native frequency.

Desktop Python connects directly. In xlwings Studio, set `FD_FRED_PROXY` to override the shared `FD_CORS_PROXY`. If both are blank, Findatrix uses the built-in CORS proxy.

```python
data = await AsyncClient(provider="fred").fred("DGS10")
data = Client(provider="fred").fred("DGS10", "2025-01-01", "2025-04-01", "m")
```

#### FD.FRED_SEARCH

Use `=FD.FRED_SEARCH()` to return the FRED website URL below a **URL** header and a clickable link in the adjacent **Link (delete manually)** column. Use `=FD.FRED_SEARCH(FALSE)` to return the same two-row URL column without adding a link.

[FRED search workbook script](../examples/fred_search_example.py)

#### FD.FRED_INFO

Use `=FD.FRED_INFO("DGS10")` for a Field / Value table with the title, source, frequency, units, date range, and other series metadata. Both Python clients expose `fred_info(series_id)`.

[FRED metadata workbook script](../examples/fred_series_info.py)

The public [FRED Table Data page](https://fred.stlouisfed.org/data/DGS10) requires no API key. Desktop Python connects directly. xlwings Studio uses `FD_FRED_PROXY`, then `FD_CORS_PROXY`, then the built-in CORS proxy.

#### Alpaca Basic setup

Create a free Alpaca paper account and generate its API key and secret. In xlwings Studio, open **Environment Variables**, set `FD_ALPACA_API_KEY` and `FD_ALPACA_API_SECRET` with **Local** scope, then restart the add-in. Keep the credentials out of cells and workbook source. Local variables are accessible to other xlwings Studio workbooks, so use them with trusted workbooks. [xlwings Studio environment variables](https://studio.xlwings.org/environment-variables)

```excel
=FD.PRICE("AAPL", "alpaca")
=FD.INFO("AAPL", "alpaca")
=FD.HISTORY("AAPL", DATE(2026, 1, 2), DATE(2026, 2, 1), "d", "alpaca")
```

Alpaca connects directly. The Basic plan covers US stocks and ETFs. Price uses the latest eligible IEX trade. If IEX has no trade for the symbol, it uses the close of the most recent delayed one-minute SIP bar in the last seven days. History uses consolidated SIP daily bars, with the latest 16 minutes excluded to stay within Basic's 15-minute delay. Daily history starts in 2016. The raw bars supply OHLC and volume, and split- and dividend-adjusted bars supply `AdjClose`. [Alpaca market data plans](https://docs.alpaca.markets/us/docs/about-market-data-api) · [Historical bars](https://docs.alpaca.markets/us/reference/stockbars)

`FD.INFO` adds the price and UTC timestamp from `FD.PRICE` to Alpaca's asset fields, including name, exchange, status, and tradability. [Alpaca asset API](https://docs.alpaca.markets/us/reference/get-v2-assets-symbol_or_asset_id)

From Python, use `AsyncClient(provider="alpaca")` with the same environment variables. To select Alpaca on an existing client, set `client.provider = "alpaca"`.

#### Alpaca paid settings

Use credentials with real-time SIP entitlement. In xlwings Studio, set either of these optional **Local** environment variables, then restart the add-in. The formulas use the same arguments.

| Variable | Value |
|---|---|
| `FD_ALPACA_REQUESTS_PER_MINUTE` | A positive integer for your request budget. Findatrix spaces configured Alpaca requests across the Python session. Leave it unset to use Alpaca's server limits without added pacing. |
| `FD_ALPACA_REALTIME_SIP` | Set to `true` to use real-time SIP for `FD.PRICE` and the price in `FD.INFO`, and remove the 16-minute history cutoff. Leave it unset or set it to `false` for Basic feed behavior. |

These settings are independent. A current-day historical bar can still change until the session ends. [Alpaca market data plans](https://docs.alpaca.markets/us/docs/about-market-data-api) · [Latest trades](https://docs.alpaca.markets/us/reference/stocklatesttrades-1)

In Python, constructor options override the environment for that client:

```python
client = AsyncClient(
    provider="alpaca",
    alpaca_requests_per_minute=10_000,
    alpaca_realtime_sip=True,
)
prices = await client.price("AAPL")
```

Use your plan's request limit or a lower budget in place of `10_000`.

#### Alpha Vantage setup

Get a [free API key](https://www.alphavantage.co/support/api-key/), set `FD_ALPHA_VANTAGE_API_KEY` as a **Local** environment variable in xlwings Studio, and restart the add-in. Keep the key out of cells and workbook source. The formula connects directly to Alpha Vantage.

```excel
=FD.PRICE("IBM", "alpha_vantage")
=FD.INFO("IBM", "alpha_vantage")
=FD.HISTORY("IBM", DATE(2026,11,1), DATE(2026,12,1), "d", "alpha_vantage")
=FD.FINANCIALS("IBM", "income", "a", , , "alpha_vantage")
=FD.FINANCIALS("IBM", "cash_flow", "q", DATE(2024,1,1), DATE(2025,1,1), "alpha_vantage")
```

Alpha Vantage supports annual and quarterly statements. The first column contains Alpha Vantage's own measure names, such as `totalRevenue`. Reporting dates appear across the top, and missing values appear blank. Each formula evaluation makes one request against the free limit of 25 requests per day. [Alpha Vantage API documentation](https://www.alphavantage.co/documentation/#fundamentals)

Findatrix spaces Alpha Vantage requests at least 1.1 seconds apart in each Python session. Formulas in the same session may wait their turn during recalculation.

#### Alpha Vantage paid settings

Use your paid key in `FD_ALPHA_VANTAGE_API_KEY`. In xlwings Studio, add either of these optional **Local** environment variables and restart the add-in. The formulas use the same arguments.

| Variable | Value |
|---|---|
| `FD_ALPHA_VANTAGE_REQUESTS_PER_MINUTE` | The positive integer request limit for your plan. Findatrix spaces requests evenly at that rate. |
| `FD_ALPHA_VANTAGE_PREMIUM_DATA` | Set to `true` to use full daily history with `AdjClose` and Company Overview fields in `FD.INFO`. |

Alpha Vantage compact history covers up to the [latest 100 trading days](https://www.alphavantage.co/documentation/#daily). If the exclusive end date is on or before the earliest trading date returned for the symbol, Findatrix raises a `DataError` with that earliest date. A partially overlapping range returns the available rows. For example, if history starts on January 2, use an end date of January 3 or later to include January 2. The same date check applies to full adjusted history.

The settings are independent. An unset request limit uses the 1.1-second default. An unset premium-data setting uses compact daily history and quote fields. `FD.PRICE` remains end-of-day. Alpha Vantage controls the key's endpoint entitlements and quotas. [Alpha Vantage premium plans](https://www.alphavantage.co/premium/)

In Python, the equivalent constructor options override the environment for that client:

```python
client = AsyncClient(
    provider="alpha_vantage",
    alpha_vantage_requests_per_minute=75,
    alpha_vantage_premium_data=True,
)
history = await client.history("IBM", start="2020-01-01", end="2021-01-01")
overview = await client.fields("IBM")
```

Use your actual plan limit in place of `75`. With premium data enabled, `fields()` uses Alpha Vantage's company overview field names, such as `Name` and `MarketCapitalization`, and returns their reported values.

`FD.PRICE` uses the end-of-day quote and shows the trading date in `Time`. `FD.INFO` shows the free quote fields, such as open, high, low, volume, and previous close. `FD.HISTORY` uses the latest 100 daily bars available and leaves `AdjClose` blank. Weekly and monthly bars are aggregated from those daily bars. Price and history make one request per symbol. These same capabilities are available from `AsyncClient(provider="alpha_vantage")`. [Alpha Vantage price and history documentation](https://www.alphavantage.co/documentation/#daily)

#### SEC EDGAR setup

`FD.FILINGS` checks the ticker or CIK against SEC EDGAR and lists matching
filings newest first. It uses the same proxy and Submissions cache as EDGAR
`FD.INFO`. Date filters apply to the filing date, with an inclusive start and
exclusive end. The default end is tomorrow in UTC. The default start is 365 days before the selected end.

```excel
=FD.FILINGS("AAPL", "10-k", DATE(2025,1,1), DATE(2026,1,1))
=FD.FILINGS(320193)
=FD.FILINGS("320193", "ownership")
```

Excel accepts CIKs as whole numbers or text. Leading zeros are optional.

Case-insensitive filters are `"8-k"`, `"10-k"`, `"10-q"`, `"proxy"` (Schedule
14A proxy and 14C information statements), and `"ownership"` (Forms 3, 4, and 5
and Schedules 13D and 13G). Matching amendments are included. Choose one
category for `form` or use the default, `"all"`, to include
every listed category. The last column contains
the official primary document URL or the SEC filing index if no primary
document is listed. The optional `hyperlink` argument defaults to `TRUE` and adds a **Link (delete manually)** column beside the spill. Set it to `FALSE` to return URLs only. Leave the adjacent cells empty for the links and clear them manually after removing the formula.

Both Python clients expose
`filings(symbol, forms="all", start=None, end=None)`. Pass
one filter string or an iterable of filter strings. The `forms`, `start`,
and `end` keyword arguments also work. Dates can be ISO text or
Python dates. The result is a DataFrame with the same five columns as the
Excel spill. Desktop Python uses direct HTTPS with `FD_EDGAR_USER_AGENT`.
In xlwings Studio, the async client uses the EDGAR proxy settings below.

```python
from findatrix import AsyncClient, Client

annual = Client(provider="edgar").filings("AAPL", forms="10-k")
selected = await AsyncClient(provider="edgar").filings(
    320193, forms=["10-k", "proxy"], start="2025-01-01", end="2026-01-01",
)
```

SEC EDGAR requires no API key. It supplies common USD measures from standard US-GAAP facts in 10-K and 10-Q filings. Pass a ticker or a CIK as text. The formula uses the most recently filed qualifying value for each reporting date. Annual statements and reported standalone quarterly facts are available. Cash flow facts reported only on a year-to-date basis are omitted from quarterly output, so some quarters or measures may be blank. Capital expenditures, dividends paid, and stock repurchases retain their reported signs. [SEC Company Facts API](https://www.sec.gov/search-filings/edgar-application-programming-interfaces)

```excel
=FD.INFO("AAPL", "edgar")
=FD.FINANCIALS("AAPL", "income", "a", , , "edgar")
=FD.FINANCIALS("CIK0000320193", "balance_sheet", "q", , , "edgar")
```

`FD.INFO` returns the legal name, CIK, tickers, exchanges, SIC code and description, filer category, fiscal year-end, state of incorporation, website where reported, and the latest filing reference. It shares the SEC Submissions cache with `FD.FINANCIALS` in all-fields mode. Desktop Python exposes the same information through `AsyncClient.fields()`, `Client.fields()`, and `field_names()`.

The default CORS proxy is `https://proxy.cors.dev/`. To choose a compatible HTTPS URL prefix, set `FD_EDGAR_PROXY` for EDGAR or `FD_CORS_PROXY` for both EDGAR and Yahoo as a **Local** environment variable in xlwings Studio and restart the add-in. The proxy must accept the SEC URL appended to the prefix and support SEC fair-access requirements and Company Facts response sizes. It can see the public filing requests and responses. [SEC fair-access guidance](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data)

Findatrix shares a Company Facts download across statements for the same CIK and proxy within a Python session and caches it for up to 15 minutes. A new session starts with an empty cache.

For **as-filed numeric line items**, pass `"all"` as the final worksheet argument. The default mode continues to use the curated Company Facts measures.

```excel
=FD.FINANCIALS("AAPL", "income", "a", "2025-01-01", "2026-01-01", "edgar", "all")
```

All mode reads the current-period column of the requested primary statement rendered by EDGAR for each original 10-K (annual) or 10-Q (quarterly) in the date window. It includes company-specific lines where displayed and preserves the labels, values, and scale as shown. The Excel result adds a **Reported units and period** row. Quarterly cash flows can be year-to-date, and unreported values stay blank. Start with a short date range since each filing requires its own report downloads.

In desktop Python, set `FD_EDGAR_USER_AGENT` to your name or organization and contact email (for example, `Example Research analyst@example.com`). Both clients send it to the SEC as the `User-Agent` header and connect directly over HTTPS. When `AsyncClient` runs in xlwings Studio it uses the proxy described above.

```python
from findatrix import AsyncClient, Client

income = Client(provider="edgar").financials("AAPL")
balance = await AsyncClient(provider="edgar").financials("AAPL", statement="balance_sheet")
as_filed = Client(provider="edgar").financials(
    "AAPL", start="2025-01-01", end="2026-01-01", fields="all",
)
```

In Python, read the as-displayed units and reporting durations from
`as_filed.attrs["sec_edgar_display_units"]`, keyed by reporting date.

#### Test worksheet functions from source

In a blank workbook on Windows desktop Excel, open xlwings Studio.

1. Go to **Files → Local Folders** and mount the project's `src` folder at `/findatrix_src`. Reuse that mount if you already set it up for the local examples.
2. In the workbook's `requirements.txt`, add `pandas` and `tzdata` on separate lines. Leave out the Findatrix wheel for this workbook so xlwings Studio loads the project source.
3. In the editor, create a file named `source_udfs.py` and paste in [the source UDF loader](../examples/source_udfs.py). Once the editor saves it, enter `=FD.PRICE("AAPL")` in a blank cell. Use the formulas above to test the other functions.

Restart xlwings Studio after changing files in the mounted source folder so Python reloads them.

### Latest prices

Excel resolves each symbol and creates a temporary linked Stocks cell to read its quote. Yahoo quotes use chart metadata.

```python
from findatrix import Client

client = Client(provider="excel")
client.providers["excel"].book = book

apple_price = client.price("AAPL")
apple_value = apple_price.at["AAPL", "Price"]
watchlist = client.price(["AAPL", "MSFT"])
client.provider = "yahoo"
yahoo_watchlist = client.price("AAPL, MSFT")
client.provider = "excel"
```

If you already have linked cells, you can supply them through `stock_cells`. For example, if `Quotes!A1` and `Quotes!A2` already contain linked Stocks cells for AAPL and MSFT, pass their locations through `stock_cells`:

```python
from findatrix import ExcelProvider

excel = ExcelProvider(
    book,
    stock_cells={"AAPL": ("Quotes", "A1"), "MSFT": ("Quotes", "A2")},
)

mapped_client = Client(provider="excel", providers={"excel": excel})
apple_price = mapped_client.price("AAPL")
watchlist = mapped_client.price("AAPL, MSFT")
```

Prices are in each instrument's currency, and source update times may differ. The table has one row per unique symbol in first-seen order. The first failure raises. Findatrix leaves the mapped cells intact. Set `excel.price_field` to the localized price field shown by Excel when needed.

[Latest prices script](../examples/latest_prices.py) · [Linked-cell prices script](../examples/linked_prices.py)

### Historical prices

Use each provider's symbol syntax, such as `XNAS:MSFT` for Excel. The same client can fetch history using symbols directly.

```python
dates = {"start": "2024-01-01", "end": "2024-02-01"}

apple_history = client.history("AAPL", **dates)
apple_close = apple_history["Close"]

history = client.history("AAPL, MSFT", **dates)
closing_prices = history["Close"]
```

The daily `Date` index represents exchange-local trading dates without a time zone. The start date is inclusive and the end date is exclusive. The fields are Close, AdjClose, Open, High, Low, and Volume. Missing adjusted prices stay missing. Volume uses the provider's units. One unique symbol returns flat columns. Multiple unique symbols return `(Field, Symbol)` columns aligned on the union of dates, with symbols in first-seen order.

If the entire request precedes a known history start date, Findatrix raises a `DataError` naming the symbol and earliest date. Alpha Vantage supplies a daily series with a known window. Yahoo Finance can supply a first-trade date, which Findatrix reads in the exchange time zone. A range that overlaps available history returns the matching rows.

Alpaca bars and Excel STOCKHISTORY cover only the requested range. Findatrix cannot infer the start of a symbol's history from those rows or from an empty response. An empty result for a weekend or holiday stays empty. Explicit provider errors, including Excel formula errors, still propagate.

By default, the first failure raises. With `on_error="collect"`, `history()` continues after a symbol raises `DataError` and returns the data alongside a dictionary of exceptions keyed by failed symbol. Invalid arguments still raise. If every symbol fails, the DataFrame has an empty `Date` index. A single-symbol request keeps its flat field columns, and a multi-symbol request has empty `(Field, Symbol)` columns.

```python
history, errors = client.history("AAPL, MSFT", **dates, on_error="collect")
```

Findatrix builds weekly (`w`) and monthly (`m`) bars from daily data. Each bar uses the first row's open, maximum high, minimum low, final row's close and adjusted close, and sum of reported volume. Bars are labeled with their calendar Monday or first day of the month, which can precede the requested start. Boundary bars include only requested dates. Holidays and missing sessions remain unfilled.

[Historical prices script](../examples/historical_prices.py) · [Partial history results script](../examples/history_collect_errors.py)

### Write prices to Excel

`write_price()` exports the result of `price()` as a `Symbol | Price` table for any number of symbols. `write_history()` writes one row per symbol and date, with columns `Symbol`, `Date`, `Close`, `AdjClose`, `Open`, `High`, `Low`, and `Volume`. Missing values are blank. For a single-symbol history, pass `symbol="AAPL"` to label the rows.

```python
sheet = book.sheets.active
quote = client.price("AAPL")
client.write_price(quote, target=sheet["A1"])

history = client.history("AAPL, MSFT", **dates)
client.write_history(history, target=sheet["A4"])
```

[Latest quote export script](../examples/write_price.py) · [History export script](../examples/write_history.py)

Pass `retrieved_on` as a Python date or ISO date string to export quotes as `Symbol | Date | Price`. The date records when your script retrieved the quotes.

### Financial statements

`financials()` accepts one symbol per call. Alpha Vantage, SEC EDGAR, and Yahoo Finance support financials in workbook clients and desktop Python. Use separate calls to retrieve statements for several symbols.

```python
from findatrix import Client

client = Client(provider="yahoo")
income = client.financials("AAPL")
balance_sheet = client.financials(
    "AAPL", statement="balance_sheet", frequency="q"
)
cash_flows = {
    symbol: client.financials(symbol, statement="cash_flow")
    for symbol in ("AAPL", "MSFT")
}
```

In a synchronous workbook script, write the transposed DataFrame to display
measures down the rows and dates across the columns.

```python
sheet = book.sheets.active
client.write_financials(income, target=sheet["A1"])
```

In an advanced async workbook script, use `AsyncClient.write_financials()`.
Pass `transpose=False` to keep dates down the rows.

```python
from findatrix import AsyncClient

client = AsyncClient(provider="yahoo")
income = await client.financials("AAPL")
await client.write_financials(income, target=book.sheets.active["A1"])
```

See the [financial statements guide](financials.md) for supported frequencies, date ranges, and field selection, or run the [financial statements script](../examples/financial_statements.py).

### Request sizes and errors

For the built-in Yahoo provider, both `Client` and `AsyncClient` support the same proxy settings without `await`. An explicit constructor value overrides the environment. Changes affect only that client instance. Replace the example URL with a trusted HTTPS proxy.

```python
from findatrix import Client

client = Client(provider="yahoo")
client.yahoo_proxy = "https://proxy.example.com/"
print(client.yahoo_proxy)
client.reset_yahoo_proxy()
```

Reset reads `FD_YAHOO_PROXY`, then `FD_CORS_PROXY`, then the built-in default. Invalid URLs raise `ValueError` on assignment. Setting `client.yahoo_proxy = None` disables the proxy, so Yahoo requests in Pyodide raise `DataError` until a proxy is restored. Desktop Python uses direct HTTPS.

Yahoo divides the range into 60-calendar-day windows by default. Set `chunk_days` from 1 through 180 to change that size. Each request includes a one-day UTC margin on both ends and filters back to the requested local trading dates. External calls are sequential. Only the Excel provider needs automatic calculation and permission to add and delete temporary worksheets. Each Excel historical request or quote owns a unique scratch worksheet, removed when the operation exits normally or raises a Python exception.

Set `timeout=60` to allow up to 60 seconds of polling per formula. A stalled Excel host call can outlast the polling timeout. Excel can report `#VALUE!` for a large payload, blocked request or unsupported function. Try a single ticker with a short date range to distinguish these. Yahoo's endpoint is unofficial and can change or throttle requests. Excel may report a formula error for an empty or unsupported history. An empty Yahoo result with no timestamps yields an empty history if the source returned a valid result object.

### Add a provider

Inject an instance through `providers`. It can hold its own credentials, connection settings or cache. The provider contract in `findatrix.Provider` expects two async methods. Here is a minimal provider for local classroom data:

```python
from findatrix import Client

class TableProvider:
    def __init__(self, tables):
        self.tables = tables

    async def history(self, symbol, start, end):
        table = self.tables[symbol]
        return table[(table.index.date >= start) & (table.index.date < end)]

    async def price(self, symbol):
        return self.tables[symbol].sort_index()["Close"].dropna().iloc[-1]

# aapl_daily has the six documented columns and a naive DatetimeIndex
client = Client(provider="table", providers={"table": TableProvider({"AAPL": aapl_daily})})
history = client.history("AAPL", start="2024-01-01", end="2024-02-01")
```

Return one row per exchange-local date with the six numeric fields, using missing values for unavailable data. The client handles field order, alignment and weekly/monthly aggregation. A custom mapping entry with an existing name replaces that provider for the client.

[Custom provider script with sample data](../examples/custom_provider.py)

### Linked Stocks fields

To read fields from an existing Stocks cell, enter AAPL in **Quotes!A1**,
select the cell, choose **Stocks** on the **Data** tab, and confirm the match.
Map the linked cell when creating the client. These reads leave it intact.

```python
client = Client(provider="excel")
client.providers["excel"].book = book
client.providers["excel"].stock_cells = {"AAPL": ("Quotes", "A1")}
names = client.field_names("AAPL")                       # list[str]
all_values = client.fields("AAPL")                       # dict
selected = client.fields("AAPL", ["Change", "Market cap", "P/E"])
change = (client.fields("AAPL", "Change"))["Change"]      # A1.Change
```

Discovery reads the linked cell's actual property names through the xlwings Studio
Office.js bridge, using local-language names. If linked metadata is unavailable,
Findatrix tries Excel's GetFieldNames() spill. Hosts without either discovery
mechanism can still read explicitly named fields with FIELDVALUE. Use labels
from the stock's card without surrounding square brackets. The available fields
vary by instrument, host, language, and data source.

Values come from Excel. For example, Change (%) is returned as the underlying
number, without Excel's percentage display format. A missing or unsupported
field retains its Excel error string, such as #FIELD!, alongside successful
values. Named reads preserve request order; repeated names appear once.
These methods are optional provider capabilities. With Yahoo they read chart metadata.

[Excel linked entity properties](https://learn.microsoft.com/en-us/javascript/api/excel/excel.linkedentitycellvalue) · [Excel GetFieldNames](https://support.microsoft.com/en-us/excel/functions/getfieldnames-function) · [Excel FIELDVALUE](https://support.microsoft.com/en-us/excel/functions/fieldvalue-function)

[Linked Stocks fields script](../examples/linked_stock_fields.py)

### Get instrument information

Use `Symbol` inside a synchronous Studio script with `book: xw.Book`.

```python
from findatrix import Client, Symbol

excel_symbol = Symbol("AAPL", book=book)
excel_info = excel_symbol.info
fresh_excel_info = excel_symbol.get_info()
Client().write_info(fresh_excel_info, target=book.sheets.active["A1"])

yahoo_symbol = Symbol("AAPL", provider="yahoo")
yahoo_info = yahoo_symbol.info
history = yahoo_symbol.history(start="2025-01-01", end="2025-02-01")
```

Use `AsyncSymbol` in async scripts with `book: xw.BookAsync`, in a desktop
event loop or when the Pyodide host cannot run synchronous calls.

```python
from findatrix import AsyncSymbol

apple = AsyncSymbol("AAPL", book=book)
snapshot = await apple.info
fresh = await apple.get_info()
history = await apple.history(start="2025-01-01", end="2025-02-01")
```

Both classes cache the first snapshot per instance. Reading `info` returns a
shallow copy. Calling `get_info()` refreshes the cache. Use `history()` and
`financials()` with the corresponding client options, omitting the bound ticker.

The default Excel provider uses the active Studio workbook if you omit `book`.
It resolves the instrument on a temporary sheet. Ambiguous or unresolved
symbols raise an error. Field-level Excel errors remain in the snapshot.
Yahoo Finance returns chart metadata and works without a workbook.
Provider support varies by method. Excel Stocks does not supply financial statements.

Excel ticker information resolves bare symbols using STOCKHISTORY in a temporary
cell. It reads the default listing identifier when Excel returns a qualified
header. Otherwise it checks recent closes for XNYS, XNAS, XASE, ARCX and BATS.
Multiple matches require a qualified symbol. With no match it tries Excel's
native Stocks conversion with the original symbol. Explicit MIC:symbol inputs
skip the history lookup. All data requests on this path use Excel services.

After setting `client.provider = "yahoo"`, `client.field_names("MSFT")` lists the chart
metadata keys. `client.fields("MSFT", ["symbol", "regularMarketPrice"])` reads selected keys from one snapshot. Omit the names for
all keys. Names are case-sensitive. Missing requested keys return None.

Use `write_info()` to save an instrument snapshot as a `Field | Value` table starting at an Excel cell. Nested dictionaries and lists are written as JSON.

```python
client = Client()
sheet = book.sheets.active
client.write_info(excel_info, target=sheet["A1"])
client.write_info(yahoo_info, target=sheet["D1"])
```

[Synchronous script](../examples/instrument_info.py) and [async script](../examples/instrument_info_async.py) · [Selected fields script](../examples/instrument_fields.py) · [Available field names script](../examples/instrument_field_names.py) · [Yahoo fields export script](../examples/export_yahoo_fields.py)
