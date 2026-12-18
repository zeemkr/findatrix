# Paid plans and API key setup

For Python and Pyodide, see [constructor credentials and environment variable priority](api.md#credentials-and-pyodide).

Findatrix supports Alpaca Algo Trader Plus, Alpha Vantage Premium, and managed CORS.dev Connections. Provider subscriptions control access to data and request allowances. CORS.dev is a separate service for forwarding requests from Excel.

## Where to put your keys

- **xlwings Studio.** Open **Environment Variables**, add each setting with **Local** scope, then restart the add-in. Keep API keys and secrets out of workbook cells and Python source. Use trusted workbooks because workbook code running in the same add-in can read Local variables. [xlwings Studio environment variables](https://studio.xlwings.org/environment-variables)
- **Desktop Python.** Set the variables in the environment that starts Python. In PyCharm, open **Run → Edit Configurations**, select the configuration that runs your script, and add them under **Environment variables**. Add the settings to the environment that starts your notebook kernel if you use a notebook.

## Alpaca Algo Trader Plus

1. Sign in to Alpaca. Open **Plans & Features** and choose **Upgrade to Algo Trader Plus** in the Market Data section. Confirm that the subscription is active. [Alpaca market data FAQ](https://docs.alpaca.markets/us/docs/market-data-faq)
2. Select the **Paper Trading** account in the Alpaca dashboard. Generate an API key pair from the **API Keys** panel and save the key ID and secret when shown. Findatrix uses the paper account credentials for the asset metadata in Info. [Alpaca dashboard](https://app.alpaca.markets/)
3. Put the key ID in `FD_ALPACA_API_KEY` and the secret in `FD_ALPACA_API_SECRET`. Set `FD_ALPACA_REALTIME_SIP=true` to enable real-time consolidated SIP for Price, Snapshot, and the quote in Info, and to remove Findatrix's delayed history cutoff. Optionally set `FD_ALPACA_REQUESTS_PER_MINUTE` to the request budget you want Findatrix to observe. Choose a positive integer within your account allowance. [Alpaca market data plans](https://docs.alpaca.markets/us/v1.1/docs/about-market-data-api)

Try `=FD.PRICE("AAPL","alpaca")`. In Python you can override the session settings per client with `alpaca_realtime_sip=True` and `alpaca_requests_per_minute=...` on either `Client` or `SyncClient`. To use Alpaca Basic, omit the SIP setting or set it to `false`.

## Alpha Vantage Premium

1. Open the Premium API Key page, choose a plan with the request rate you need, and complete checkout. Save the premium key from Alpha Vantage's confirmation. Use the provider's entitlement instructions for any endpoints that require additional data permissions. [Alpha Vantage Premium signup](https://www.alphavantage.co/premium/)
2. Set `FD_ALPHA_VANTAGE_API_KEY` to the premium key. Set `FD_ALPHA_VANTAGE_REQUESTS_PER_MINUTE` to your desired request budget at or below your plan allowance. If omitted, Findatrix spaces requests at least 1.1 seconds apart.
3. Set `FD_ALPHA_VANTAGE_PREMIUM_DATA=true` to use full daily history with adjusted close and Company Overview for Info. Findatrix still uses the standard end-of-day quote for Price and Snapshot. Snapshot always spaces Alpha Vantage requests at least 1.1 seconds apart.

Try `=FD.INFO("IBM","alpha_vantage")` with premium data enabled. In Python, both clients accept the constructor options `alpha_vantage_premium_data=True` and `alpha_vantage_requests_per_minute=...`.

## CORS.dev managed Connection

The default free route needs no key. A managed Connection is optional for Yahoo Finance, SEC EDGAR, and FRED requests that go through CORS.dev.

1. Sign in to CORS.dev and activate Pro or a trial if available in your account. Create a **Connection** in the dashboard. [CORS.dev plans](https://cors.dev/pricing/) · [CORS.dev dashboard and Connection instructions](https://cors.dev/docs/)
2. Allow the exact origin of your xlwings Studio add-in, including the scheme and any port. The hosted add-in uses the origin listed in the xlwings Studio web request guide. Also allow the exact upstream hosts for the providers you use. Yahoo Finance uses `query1.finance.yahoo.com` and `query2.finance.yahoo.com`. SEC EDGAR uses `www.sec.gov` and `data.sec.gov`. FRED uses `fred.stlouisfed.org`. [xlwings Studio browser origins](https://studio.xlwings.org/web-requests) · [CORS.dev origin and host requirements](https://cors.dev/docs/)
3. Copy the Connection key into the Local setting `FD_CORS_DEV_KEY` and restart xlwings Studio. Keep the default proxy or set `FD_CORS_PROXY=https://proxy.cors.dev/`. If you use the provider-specific settings `FD_YAHOO_PROXY`, `FD_EDGAR_PROXY`, or `FD_FRED_PROXY`, they take precedence over the shared proxy. Findatrix attaches the key as `X-Cors-Key` only to HTTPS requests to `proxy.cors.dev` on the standard HTTPS port. [CORS.dev Connection documentation](https://cors.dev/docs/)
4. Run one formula, such as `=FD.FRED("UNRATE")`, and check the Connection activity in the CORS.dev dashboard. If the request is rejected, check the Connection key, exact browser origin, and upstream hostname. Leave `FD_CORS_DEV_KEY` blank to go back to the free route. [CORS.dev error reference](https://cors.dev/docs/)

## Yahoo Finance

Findatrix uses public Yahoo Finance endpoints. Its Yahoo integration has no API key or account sign-in setting. Yahoo Finance website subscriptions do not change the endpoints or permissions used by Findatrix. In xlwings Studio, the optional CORS.dev Connection controls the proxy route only. [Yahoo Finance subscriptions](https://help.yahoo.com/kb/SLN36623.html)

## SEC EDGAR

Public EDGAR reads use no API key. In desktop Python, set `FD_EDGAR_USER_AGENT` to your name or organization and a contact email, for example `Example Research analyst@example.com`. In xlwings Studio, Findatrix uses the configured proxy. A CORS.dev subscription does not change SEC fair-access limits. [SEC EDGAR access and fair-access guidance](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data)

## FRED

Findatrix downloads public graph CSV data using a known series ID such as `UNRATE`. This route needs no FRED API key. Desktop Python connects directly. In xlwings Studio, the configured proxy can use the free or managed CORS.dev route. [FRED graph downloads](https://fred.stlouisfed.org/help/data/downloading/using-the-download-data-link/)

## Microsoft Excel

The Microsoft Excel workbook provider uses Excel's Stocks data type and `STOCKHISTORY`. Sign in with the Microsoft account that has access to the Excel feature you need. For history, verify that your Microsoft 365 subscription supports `STOCKHISTORY`. Findatrix uses the workbook's access, so there is no API key to set. [Stocks data types](https://support.microsoft.com/en-us/excel/what-linked-data-types-are-available-in-excel) · [STOCKHISTORY subscription requirements](https://support.microsoft.com/en-us/excel/functions/stockhistory-function)
