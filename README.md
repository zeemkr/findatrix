# findatrix

**Findatrix** brings prices, market history, dividends, corporate actions, shares outstanding,
estimated market capitalization, financial statements, and economic data into Excel
through [xlwings Studio](https://studio.xlwings.org/). Worksheet formulas support
[Alpaca](https://alpaca.markets/), [Alpha Vantage](https://www.alphavantage.co/),
[SEC EDGAR](https://www.sec.gov/search-filings), [FRED](https://fred.stlouisfed.org/),
and [Yahoo Finance](https://finance.yahoo.com/) (testing purpose). The library also supports Microsoft
365's linked financial data through the Excel provider.

> **Development status**
> Findatrix is in early development. The public API may change between releases.

## Install

For desktop Python, install the latest available release from PyPI:

```powershell
python -m pip install --upgrade findatrix
```

In xlwings Studio, add this line to the workbook's `requirements.txt`:

```text
findatrix
```

Save the file. On Windows, restart xlwings Studio to register the `FD.*` worksheet functions. [Findatrix on PyPI](https://pypi.org/project/findatrix/)

**Mac workaround:** After saving `requirements.txt`, click **Update all** in xlwings Studio. If **Restart** or **Update xlwings** reports an error, try **Update all** before disabling dropdowns. Type `=FD.HISTORY(` in a blank cell to check registration.

## Python and xlwings Studio

Excel formulas, `Client`, and `AsyncClient` ignore capitalization and surrounding spaces in text options. For example, `" YaHoO "` selects Yahoo Finance and `" D "` selects daily history.

Use `Client` for synchronous calls in desktop scripts and compatible Pyodide
sessions. In a browser, this requires `pyodide.ffi.run_sync()` and JavaScript
Promise Integration (JSPI). In desktop scripts, Yahoo Finance connects directly
over HTTPS without an API key. Configure credentials for other providers as needed.

```python
from findatrix import Client

client = Client(provider="alpaca")
print(client.price("AAPL"))

client.provider = "alpha_vantage"
print(client.financials("IBM"))

client.provider = "yahoo"
print(client.price("AAPL"))

client.provider = None  # Restore method-specific defaults
```

Use `AsyncClient` with `await` in async applications, notebooks with a running
event loop, and Pyodide sessions without synchronous support. Excel worksheet
functions use `AsyncClient` internally.
For Excel data in a synchronous Studio script, create `client = Client(provider="excel")` and assign
`client.providers["excel"].book = book`. This requires a qualifying Microsoft 365
subscription with access to Excel's financial data features.

`Client` and `AsyncClient` use explicit credentials first, then environment
variables, then provider defaults where available. See the
[credential options and Pyodide setup](https://github.com/zeemkr/findatrix/blob/main/docs/api.md#credentials-and-pyodide).

### One instrument

Use `Symbol` for synchronous calls or `AsyncSymbol` with `await`. Both default
to Excel Stocks in xlwings Studio. This example uses Yahoo Finance.

```python
from findatrix import Symbol

apple = Symbol("AAPL", provider="yahoo")
print(apple.info.get("regularMarketPrice"))
history = apple.history(start="2025-01-01", end="2025-02-01")
```

The first `info` read caches the snapshot. Call `get_info()` to refresh it.
See the [synchronous](https://github.com/zeemkr/findatrix/blob/main/examples/instrument_info.py)
and [asynchronous](https://github.com/zeemkr/findatrix/blob/main/examples/instrument_info_async.py)
Studio examples.

### xlwings Studio workbook script

Run this script on a blank worksheet. It writes prices to A1 and the FRED
10-year Treasury yield series to D1. With no provider specified, market
prices use Alpaca when its credentials are configured and Yahoo Finance otherwise.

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

Both clients support linked Stocks data and the workbook helpers `write_price()`,
`write_history()`, `write_info()`, and `write_financials()`. See the
[Excel workbook example](https://github.com/zeemkr/findatrix/blob/main/examples/excel_workbook.py).
For hosts without synchronous Pyodide support, use `AsyncClient` with `xw.BookAsync` and `await`.
See the [advanced async workbook example](https://github.com/zeemkr/findatrix/blob/main/examples/market_data_async.py).

Both clients treat `provider=""` and whitespace-only names like `provider=None`.
Assigning any of these values restores the defaults. Market data and instrument fields use Alpaca when both its key and secret
are configured, otherwise Yahoo Finance. Financial statements and filings
use SEC EDGAR, and economic series use FRED. A selected provider applies to
all retrieval methods. Unsupported methods raise `DataError`.

### Excel worksheet functions (UDFs)

After installing Findatrix in xlwings Studio, enter these formulas directly in
Excel. Put each formula in a separate area so its results have room to spill.
The Yahoo Finance and FRED examples require no API key.

In `=FD.PRICE(A2,B2)`, leaving B2 blank or returning `""` or spaces from B2 has the same effect as omitting the provider. Market formulas use Alpaca when both credentials are configured and Yahoo Finance otherwise. A blank provider in `FD.FINANCIALS` selects SEC EDGAR.

By default, formulas show expected errors in the cell and can spill a two-column setup guide for missing credentials. If your workbook uses `IFERROR()`, set [`FD_ERROR_MODE`](https://github.com/zeemkr/findatrix/blob/main/docs/environment-variables.md#excel-error-messages) to `excel` in xlwings Studio under **Environment Variables &rarr; Local** and restart Studio.

Findatrix enables argument dropdowns by default on Windows and Mac where Excel supports them.
macOS does not display per-option tooltips. You can also type choices as quoted text.
To disable dropdowns, set [`FD_ENABLE_DROPDOWNS`](https://github.com/zeemkr/findatrix/blob/main/docs/environment-variables.md#optional-excel-dropdowns)
to `false` under **Environment Variables &rarr; Local** in xlwings Studio and restart Studio.

```excel
=FD.PRICE("AAPL","yahoo")
=FD.HISTORY("AAPL",DATE(2025,1,1),DATE(2025,2,1),"d","yahoo")
=FD.FRED("DGS10",DATE(2025,1,1),DATE(2025,2,1))
```

With tickers in A2:A5, these formulas return dividends, corporate actions, splits, reported share counts,
and estimated daily market capitalization for 2024. The end date is exclusive.

```excel
=FD.DIVIDENDS(A2:A5,DATE(2024,1,1),DATE(2025,1,1))
=FD.ACTIONS(A2:A5,DATE(2024,1,1),DATE(2025,1,1))
=FD.SPLITS(A2:A5,DATE(2024,1,1),DATE(2025,1,1))
=FD.SHARES(A2:A5,DATE(2024,1,1),DATE(2025,1,1))
=FD.MARKETCAP(A2:A5,DATE(2024,1,1),DATE(2025,1,1))
```

Dividends, actions, splits and market cap require Alpaca credentials. SEC EDGAR supplies share
counts without an API key. Market cap estimates use previously filed counts
and can miss buybacks or issuance between reports. See the
[Python examples and calculation limits](https://github.com/zeemkr/findatrix/blob/main/docs/api.md#dividends-corporate-actions-outstanding-shares-and-daily-market-capitalization).

> **findatrix** is an early-release package provided "as is,"
> without warranty of any kind. Its stability, accuracy, and
> reliability are not guaranteed, and it may contain bugs.
> Use it at your own risk.
>  
> **findatrix** has been tested mostly on Windows 11.
> It has been tested on Mac only minimally and compatibility has not been verified.


> [!IMPORTANT]
> **Legal Disclaimer**
>
> **findatrix** is intended for educational and research purposes only.
> It is an early-release package provided "as is," without
> warranty of any kind. Its stability, accuracy, and reliability
> are not guaranteed, and it may contain bugs. Use it at your own risk.
>
> **findatrix** is not a financial data provider. It retrieves data
> from [Alpaca](https://alpaca.markets/), [Alpha Vantage](https://www.alphavantage.co/),
> [SEC EDGAR](https://www.sec.gov/search-filings), [FRED](https://fred.stlouisfed.org/),
> [Microsoft 365 Excel](https://www.microsoft.com/en-us/microsoft-365/excel),
> and [Yahoo Finance](https://finance.yahoo.com/). All data remains
> subject to the respective providers' copyright, licensing,
> terms of use, and usage restrictions.
>
> Users are responsible for ensuring that their access, use,
> storage, and redistribution of data comply with the applicable
> terms and licensing requirements.
>
> Please refer to the following official resources:
>
> - **Alpaca**
>   - [Alpaca Terms and Conditions](https://files.alpaca.markets/disclosures/library/TermsAndConditions.pdf)
>
> - **Alpha Vantage**
>   - [Alpha Vantage Terms of Service](https://www.alphavantage.co/terms_of_service/)
>
> - **SEC EDGAR**
>   - [Accessing EDGAR Data and Fair Access Guidelines](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data#fair-access)
>
> - **FRED**
>   - [FRED Services Terms of Use](https://fred.stlouisfed.org/legal/terms/)
>
> - **Microsoft Excel**
>   - [Microsoft Services Agreement](https://www.microsoft.com/en-us/servicesagreement)
>   - [Financial Data Sources and Usage Restrictions](https://support.microsoft.com/en-us/excel/about-the-stocks-financial-data-sources)
>
> - **Yahoo Finance**
>   - [Yahoo Terms of Service](https://legal.yahoo.com/us/en/yahoo/terms/otos/index.html)
>   - [Yahoo API Terms of Use](https://policies.yahoo.com/us/en/yahoo/terms/product-atos/apiforydn/index.htm)
>   - [Yahoo Terms and Policies](https://policies.yahoo.com/us/en/yahoo/terms/index.htm)
>   - [Financial Data Providers and Usage Restrictions](https://help.yahoo.com/kb/finance/article-exchanges-data-delays-sln2310.html)
>
> All third-party product names, service names, logos, and trademarks are the
> property of their respective owners. They are used for identification purposes only.
>
> **Findatrix** is an independent project with no affiliation, endorsement,
> approval, or sponsorship from the providers mentioned here.
> Third-party data sources and endpoints may change or become
> unavailable without notice. Data is provided “as is,” with no guarantee of
> accuracy, completeness, or timeliness.


### Proxy Access in Excel

**Privacy and service availability warning:**
Findatrix uses a configurable third-party CORS proxy by default for requests to SEC EDGAR, FRED, and Yahoo Finance in xlwings Studio (both Python clients and Excel worksheet functions). The default proxy is `https://proxy.cors.dev/`. For any proxied provider, the proxy operator can see the queries and returned data. The proxy service is independently operated and may be interrupted, modified, or discontinued at any time without prior notice. Use the proxy at your own risk.

Set `FD_CORS_PROXY` as a Local environment variable in xlwings Studio to choose a shared proxy for SEC EDGAR, FRED, and Yahoo Finance. Set `FD_EDGAR_PROXY`, `FD_FRED_PROXY`, or `FD_YAHOO_PROXY` to override the shared URL for that provider. Workbook scripts use the configured proxy by default.

With either `Client` or `AsyncClient`, use `client.yahoo_proxy` to inspect or override
the Yahoo proxy for that instance. Call `client.reset_yahoo_proxy()` without
`await` to reload the configured default. Desktop Yahoo requests use direct HTTPS.

`FD.INFO`, `FD.PRICE`, `FD.SNAPSHOT`, and `FD.HISTORY` use [Alpaca Basic](https://github.com/zeemkr/findatrix/blob/main/docs/api.md#alpaca-basic-setup) when both Alpaca credentials are set. Otherwise, omitting the provider uses Yahoo Finance through the configured CORS proxy in xlwings Studio. Explicitly selecting `"alpaca"` requires both credentials. Findatrix never switches providers after a request fails.

`FD.FINANCIALS` defaults to [SEC EDGAR](https://github.com/zeemkr/findatrix/blob/main/docs/api.md#sec-edgar-setup), which requires no API key. [Alpha Vantage](https://github.com/zeemkr/findatrix/blob/main/docs/api.md#alpha-vantage-setup) is also available with a free API key.


`FD.FILINGS(symbol, [form], [start], [end], [hyperlink])` searches SEC filings by ticker or CIK. Choose one form in Excel, such as `=FD.FILINGS("AAPL","10-K")`. In Python, both clients accept one or more forms, such as `client.filings("AAPL", forms=["10-K", "10-Q"])`. `FD.RETURN` calculates arithmetic or logarithmic returns from the Close or AdjClose column of an `FD.HISTORY` spill. `FD.PLOT` charts a numeric spill column and refreshes a large picture anchored to its formula cell. See the [plotting setup and examples](https://github.com/zeemkr/findatrix/blob/main/docs/api.md#fdplot).

For an optional CORS.dev Connection, set `FD_CORS_DEV_KEY` locally in xlwings Studio. See [CORS.dev Connection setup](https://github.com/zeemkr/findatrix/blob/main/docs/api.md#corsdev-connection-setup).

### Documentation

[**Findatrix website**](https://investmentstech.com/findatrix/)

[API and provider guide](https://github.com/zeemkr/findatrix/blob/main/docs/api.md)

[Example scripts](https://github.com/zeemkr/findatrix/tree/main/examples)

[Environment Variables](https://github.com/zeemkr/findatrix/blob/main/docs/environment-variables.md)

[Provider compatibility table](https://github.com/zeemkr/findatrix/blob/main/docs/provider-compatibility.md)

[Paid plans and API key setup](https://github.com/zeemkr/findatrix/blob/main/docs/paid-provider-setup.md)

[xlwings Studio package installation](https://studio.xlwings.org/dependencies) · [xlwings Studio async API](https://studio.xlwings.org/async-api)

## Feedback and Support

Feedback, suggestions, and questions are welcome!

- Visit [Discussions](https://github.com/zeemkr/findatrix/discussions) for questions,
  feedback, and feature suggestions.
- Visit [Issues](https://github.com/zeemkr/findatrix/issues) to report bugs or
  technical problems.
- Contact [info@investmentstech.com](mailto:info@investmentstech.com).

## License

findatrix is released under the [MIT License](LICENSE).

### Acknowledgments
Codex and ChatGPT assisted with the project.
