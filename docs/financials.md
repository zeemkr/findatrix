# Financial statements

## SEC EDGAR

SEC EDGAR is the default for `FD.FINANCIALS`. Select income, balance sheet, or cash flow with `frequency="a"` (annual, default) or `frequency="q"` (quarterly). The standard fields are the default. Use `fields="all"` in Python or `"all"` as the last worksheet argument to retrieve the statement lines from the filing. The worksheet puts measures down the rows and periods across the columns. Python returns one row per period. See the [EDGAR setup and examples](api.md#sec-edgar-setup).

## Alpha Vantage

Use `Client(provider="alpha_vantage")` or set `client.provider = "alpha_vantage"`. Pass a free key as `alpha_vantage_api_key` to either client or set `FD_ALPHA_VANTAGE_API_KEY`. Income statements, balance sheets, and cash flow statements support `"a"` and `"q"`. The date window is inclusive at the start and exclusive at the end. Each call fetches one symbol and statement.

The result uses Alpha Vantage field names, such as `totalRevenue` and `netIncome`. Pass those names in `fields` to select columns. Values use the source's reported units. See the [Excel setup](api.md#alpha-vantage-setup) for worksheet formulas.

## Yahoo Finance (testing purpose)

With `Client`, set `client.provider = "yahoo"` and call `client.financials("AAPL", statement="balance_sheet")`.
With `AsyncClient`, await the same call. For a Yahoo-backed `Symbol`, call `symbol.financials(statement="cash_flow")`. With `AsyncSymbol`, await the same call.
`statement` defaults to `"income"`. All three statements support `"a"` (annual, default) and
`"q"` (quarterly). Income and cash flow also support `"ttm"` (trailing twelve months).
Optional `start` and `end`
are ISO dates (inclusive and exclusive respectively); the default window is
approximately six years. Yahoo may return fewer periods. Optional `fields`
selects unprefixed Yahoo identifiers. Results have chronological dates as rows
and measures as columns; missing values are not replaced by zero. Values are
in the original reported units. Each statement has its own default columns.
For example, balance sheets include `TotalAssets`, `StockholdersEquity`, and
`TotalDebt`. Cash flows include `OperatingCashFlow`, `CapitalExpenditure`, and
`FreeCashFlow`.

One field per request and bounded date windows limit Excel response sizes.
This may be slower than grouped requests. Yahoo's unofficial endpoint may change.
Reference for accounting measure selection: https://finance.yahoo.com/quote/AAPL/financials/.
The transport protocol was known from prior development; this is not a clean-room
implementation. Raw endpoint responses and live Excel behavior require verification.
