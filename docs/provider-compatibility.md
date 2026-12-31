# Provider compatibility

✓ means Findatrix supports the combination. A dash means that provider is
unavailable through that interface. The Python columns list data retrieval methods.

| Provider | API credentials required | Excel worksheet formulas | `AsyncClient` methods | `Client` methods |
| --- | --- | --- | --- | --- |
| Alpaca (`alpaca`) | Yes. `FD_ALPACA_API_KEY` and `FD_ALPACA_API_SECRET`. | ✓ `FD.INFO`, `FD.PRICE`, `FD.SNAPSHOT`, `FD.HISTORY`, `FD.DIVIDENDS`, `FD.ACTIONS`, `FD.SPLITS`, `FD.MARKETCAP` | ✓ `fields()`, `field_names()`, `price()`, `snapshot()`, `history()`, `dividends()`, `actions()`, `splits()`, `marketcap()` | ✓ Same as `AsyncClient` |
| Alpha Vantage (`alpha_vantage`) | Yes. `FD_ALPHA_VANTAGE_API_KEY`. | ✓ `FD.INFO`, `FD.PRICE`, `FD.SNAPSHOT`, `FD.HISTORY`, `FD.FINANCIALS` | ✓ `fields()`, `field_names()`, `price()`, `snapshot()`, `history()`, `financials()` | ✓ Same as `AsyncClient` |
| SEC EDGAR (`edgar`) | No API key. Desktop Python requires `edgar_user_agent` or `FD_EDGAR_USER_AGENT`. | ✓ `FD.INFO`, `FD.FINANCIALS`, `FD.FILINGS`, `FD.SHARES` | ✓ `fields()`, `field_names()`, `financials()`, `filings()`, `shares()` | ✓ Same as `AsyncClient` |
| FRED (`fred`) | No API key. xlwings Studio uses its configured CORS proxy. | ✓ `FD.FRED`, `FD.FRED_INFO`, `FD.FRED_SEARCH` | ✓ `fred()`, `fred_info()` | ✓ Same as `AsyncClient` |
| Microsoft Excel (`excel`) | No API key. A qualifying Microsoft 365 subscription and workbook are required. | — | ✓ `fields()`, `field_names()`, `price()`, `history()` with `AsyncClient(provider="excel")` and `client.providers["excel"].book = book` | ✓ Same methods with `Client(provider="excel")` and `client.providers["excel"].book = book` |
| Yahoo Finance (`yahoo`) | No API key. Worksheet formulas use a CORS proxy. | ✓ `FD.INFO`, `FD.PRICE`, `FD.SNAPSHOT`, `FD.HISTORY`, `FD.FINANCIALS` | ✓ `fields()`, `field_names()`, `price()`, `snapshot()`, `history()`, `financials()` | ✓ Same as `AsyncClient` |

`FD.MARKETCAP` and `marketcap()` require both Alpaca and SEC EDGAR. Neither market cap nor splits falls back to Yahoo Finance.

**Market defaults.** When the provider is omitted, empty or whitespace-only (including a blank Excel cell), `FD.INFO`, `FD.PRICE`, `FD.SNAPSHOT`, `FD.HISTORY` and their Python equivalents use Alpaca if both credentials are configured. Otherwise they use Yahoo Finance. Explicit provider selections never fall back. Authentication failures and rate limits do not switch providers. In xlwings Studio, Yahoo requests use a third-party proxy. SEC EDGAR is the default for `FD.FINANCIALS`.
`FD.FILINGS` uses SEC EDGAR. `FD.RETURN` calculates from an existing `FD.HISTORY` spill without another provider request.

`FD.PLOT` charts existing spill data. Both Python clients offer `returns()` and `plot()` for existing DataFrames. These operations make no provider requests. Plotting requires `matplotlib`.

**Connection setup.** In xlwings Studio, use **Local** environment variables.
Python clients accept [explicit credentials](api.md#credentials-and-pyodide)
that override environment variables. In Pyodide, including xlwings Studio,
Yahoo, EDGAR and FRED use the shared `FD_CORS_PROXY` unless overridden by
`FD_YAHOO_PROXY`, `FD_EDGAR_PROXY` or `FD_FRED_PROXY`. All three connect
directly over HTTPS in desktop Python.

See [Paid plans and API key setup](paid-provider-setup.md) for provider sign-up and connection instructions.
