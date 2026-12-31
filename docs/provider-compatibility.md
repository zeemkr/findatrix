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

## Provider selection

| Request | When the provider is omitted or blank |
| --- | --- |
| `FD.INFO`, `FD.PRICE`, `FD.SNAPSHOT`, `FD.HISTORY` and Python `fields()`, `field_names()`, `price()`, `snapshot()`, `history()` | Alpaca if both credentials are available at call time, otherwise Yahoo Finance |
| Dividends, actions and splits | Alpaca credentials required |
| Financials, filings and shares | SEC EDGAR |
| Market capitalization | Alpaca prices and splits plus EDGAR shares |
| FRED observations and metadata | FRED |

In Excel, omitting a provider, referencing a blank cell, or passing an empty
or whitespace-only string has the same effect. In Python, use `client.provider = None`
to restore the defaults. Explicit selections never fall back. A rejected key,
rate limit or failed request never changes the provider.

`FD.RETURN`, `FD.PLOT`, `returns()` and `plot()` use existing data without a
provider request. `FD.FRED_SEARCH` returns a website link.

See [Environment Variables](environment-variables.md) for credentials and proxy
settings, [paid plans](paid-provider-setup.md) for subscriptions, and the
[Python API](api.md#credentials-and-pyodide) for constructor options.
