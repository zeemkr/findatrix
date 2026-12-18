# Provider compatibility

✓ means Findatrix supports the combination. A dash means that provider is
unavailable through that interface. The Python columns list data retrieval methods.

| Provider | API credentials required | Excel worksheet formulas | Async `Client` methods | Desktop `SyncClient` methods |
| --- | --- | --- | --- | --- |
| Alpaca (`alpaca`) | Yes. `FD_ALPACA_API_KEY` and `FD_ALPACA_API_SECRET`. | ✓ `FD.INFO`, `FD.PRICE`, `FD.SNAPSHOT`, `FD.HISTORY` | ✓ `fields()`, `field_names()`, `price()`, `history()` | ✓ Same as `Client` |
| Alpha Vantage (`alpha_vantage`) | Yes. `FD_ALPHA_VANTAGE_API_KEY`. | ✓ `FD.INFO`, `FD.PRICE`, `FD.SNAPSHOT`, `FD.HISTORY`, `FD.FINANCIALS` | ✓ `fields()`, `field_names()`, `price()`, `history()`, `financials()` | ✓ Same as `Client` |
| SEC EDGAR (`edgar`) | No API key. Desktop Python requires `FD_EDGAR_USER_AGENT`. | ✓ `FD.INFO`, `FD.FINANCIALS`, `FD.FILINGS` | ✓ `fields()`, `field_names()`, `financials()`, `filings()` | ✓ Same as `Client` |
| FRED (`fred`) | No API key. xlwings Lite uses its configured CORS proxy. | ✓ `FD.FRED` | ✓ `fred()` | ✓ Same as `Client` |
| Microsoft Excel (`excel`) | No API key. A qualifying Microsoft 365 subscription and workbook are required. | — | ✓ `fields()`, `field_names()`, `price()`, `history()` with `Client(book, provider="excel")` | — |
| Yahoo Finance (`yahoo`) | No API key. Worksheet formulas use a CORS proxy. | ✓ `FD.INFO`, `FD.PRICE`, `FD.SNAPSHOT`, `FD.HISTORY`, `FD.FINANCIALS` | ✓ `fields()`, `field_names()`, `price()`, `history()`, `financials()` | ✓ Same as `Client` |

**Worksheet defaults.** Alpaca is the default for `FD.INFO`, `FD.PRICE`, `FD.SNAPSHOT`, and `FD.HISTORY`. SEC EDGAR is the default for `FD.FINANCIALS`.
`FD.FILINGS` uses SEC EDGAR. `FD.RETURN` calculates from an existing `FD.HISTORY` spill without another provider request.

`FD.PLOT` charts existing spill data. Both Python clients offer `returns()` and `plot()` for existing DataFrames. These operations make no provider requests. Plotting requires `matplotlib`.

**Connection setup.** Set API credentials as **Local** environment variables
in xlwings Lite, or set them in the environment running desktop Python.
EDGAR uses its CORS proxy in xlwings Lite and connects directly in desktop
Python. Yahoo also connects directly in desktop Python. The built-in Yahoo
workbook client uses a proxy on non-Windows Excel hosts. In xlwings Lite, `FD_CORS_PROXY` sets a shared default for Yahoo and EDGAR. `FD_YAHOO_PROXY` and `FD_EDGAR_PROXY` take precedence for their respective providers. See the [API and provider guide](api.md) for setup, free-tier limits,
and provider-specific options.

See [Paid plans and API key setup](paid-provider-setup.md) for provider sign-up and connection instructions.
