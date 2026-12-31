# findatrix

**Findatrix** brings prices, market history, dividends, corporate actions, shares outstanding,
estimated market capitalization, financial statements, and economic data into Excel
through [xlwings Studio](https://studio.xlwings.org/). Worksheet formulas support
[Alpaca](https://alpaca.markets/), [Alpha Vantage](https://www.alphavantage.co/),
[SEC EDGAR](https://www.sec.gov/search-filings), [FRED](https://fred.stlouisfed.org/),
and [Yahoo Finance](https://finance.yahoo.com/) (experimental). The library also supports Microsoft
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

Save and restart xlwings Studio. On Mac, try **Update all** if registration fails.
See [Excel setup](https://investmentstech.com/findatrix/excel-setup.html) and [troubleshooting](https://investmentstech.com/findatrix/troubleshooting.html). [Findatrix on PyPI](https://pypi.org/project/findatrix/)

Findatrix has been tested primarily on Windows 11 and in selected macOS configurations.

## Python quick start

```python
from findatrix import Client

client = Client()
prices = client.price(["AAPL", "MSFT"])
history = client.history("AAPL", start="2025-01-01", end="2025-02-01")
print(prices)
print(history.head())
```

For one instrument, use `apple = Symbol("AAPL", provider="yahoo")` after importing
`Symbol` from `findatrix`. Read `apple.info` for a cached snapshot or call
`apple.get_info()` to refresh it.

Use `Client` and `Symbol` in desktop scripts and compatible Pyodide sessions.
For asynchronous code or hosts without synchronous Pyodide support, use
`AsyncClient` and `AsyncSymbol` with `await`. See the Studio examples for
[workbook scripts](https://github.com/zeemkr/findatrix/blob/main/examples/market_data.py),
[linked Stocks and exports](https://github.com/zeemkr/findatrix/blob/main/examples/excel_workbook.py), and
[async scripts](https://github.com/zeemkr/findatrix/blob/main/examples/market_data_async.py).

## Excel worksheet functions

Enter these formulas in separate blank areas. They work without provider keys.

```excel
=FD.PRICE("AAPL","yahoo")
=FD.HISTORY("AAPL",DATE(2025,1,1),DATE(2025,2,1),"d","yahoo")
=FD.FINANCIALS("AAPL")
=FD.FRED("DGS10",DATE(2025,1,1),DATE(2025,2,1))
```

With no explicit market provider, Findatrix uses Alpaca when both credentials
are set and Yahoo Finance otherwise. See the [Excel formula reference](https://investmentstech.com/findatrix/excel-formulas.html)
for date ranges, corporate actions, SEC filings, returns and charts.

**Proxy privacy.** In xlwings Studio, SEC EDGAR, FRED and Yahoo Finance requests
use a third-party proxy by default. Its operator can see queries and responses,
and the service may change or stop. Review the [proxy settings](https://github.com/zeemkr/findatrix/blob/main/docs/environment-variables.md#proxy-settings)
before sending data.

## Documentation

[**Findatrix website**](https://investmentstech.com/findatrix/)

[API and provider guide](https://github.com/zeemkr/findatrix/blob/main/docs/api.md)

[Example scripts](https://github.com/zeemkr/findatrix/tree/main/examples)

[Environment Variables](https://github.com/zeemkr/findatrix/blob/main/docs/environment-variables.md)

[Provider compatibility table](https://github.com/zeemkr/findatrix/blob/main/docs/provider-compatibility.md)

[Paid plans and API key setup](https://github.com/zeemkr/findatrix/blob/main/docs/paid-provider-setup.md)

[xlwings Studio package installation](https://studio.xlwings.org/dependencies) · [xlwings Studio async API](https://studio.xlwings.org/async-api)

## Feedback and Support

- Visit [Discussions](https://github.com/zeemkr/findatrix/discussions) for questions,
  feedback, and feature suggestions.
- Visit [Issues](https://github.com/zeemkr/findatrix/issues) to report bugs or
  technical problems.
- Contact [info@investmentstech.com](mailto:info@investmentstech.com).

## Legal disclaimer

> [!IMPORTANT]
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

## License

findatrix is released under the [MIT License](https://github.com/zeemkr/findatrix/blob/main/LICENSE).

### Acknowledgments
Codex and ChatGPT assisted with the project.
