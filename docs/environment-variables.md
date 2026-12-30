# Environment Variables

Findatrix reads settings whose names start with `FD_`. Set only what you need. For example, desktop Python needs `FD_EDGAR_USER_AGENT` for SEC filings. To try FRED with `=FD.FRED("DGS10")` in xlwings Studio, you can leave every variable unset.

Choose the instructions for the application that runs your code. Desktop Python inherits settings from the process that starts it. Excel users configure xlwings Studio separately.

## Windows

To make a setting available to new applications under your Windows account, use a user variable.

1. Press **Win + R**, enter `sysdm.cpl`, and press **Enter**.
2. Open **Advanced → Environment Variables**.
3. Under **User variables**, click **New** or select an existing variable and click **Edit**.
4. Enter `FD_EDGAR_USER_AGENT` as the name. For the value, enter your name or organization and contact email, such as `Example Research analyst@example.com`. Replace the example with your own details. Omit quotation marks.
5. Click **OK** to close the dialogs. Reopen your terminal or fully restart PyCharm before running Python.

## macOS

For the current Terminal session, replace the example identification below and run this command in zsh.

```bash
export FD_EDGAR_USER_AGENT="Example Research analyst@example.com"
```

Start Python from that terminal. To reuse the setting in future interactive zsh sessions, add the same line to `~/.zshrc` and open a new terminal. The file stores values in plain text. Keep private keys and secrets out of shared shell configuration files.

An application opened from Finder or the Dock may not inherit shell settings. For PyCharm, use the instructions below.

## PyCharm

If a variable works in a script but fails in the Python Console, check which configuration you edited. The two environments are separate.

- **Run or Debug** — Open **Run → Edit Configurations**, select the script or test configuration you use, and open **Environment variables**. If hidden, look under **Modify options**. Add the name and value, apply the change, and rerun that configuration.
- **Python Console** — Open **Settings** and search for **Python Console**. Select the console settings, edit **Environment variables**, and apply the change. Close the existing console and start a new one.

To share a setting between both, you can instead start PyCharm from an environment that already has the variable. Keep credentials out of shared run configurations. See [PyCharm console settings](https://www.jetbrains.com/help/pycharm/console-python-console.html).

## xlwings Studio

xlwings Studio runs in a browser environment and cannot read your desktop environment variables.

1. Open the xlwings Studio menu **☰ → Environment Variables**.
2. Select **Local** for credentials and click **+**.
3. Enter a name such as `FD_ALPACA_API_KEY` and its value, then click **Save**. Repeat for `FD_ALPACA_API_SECRET`.
4. Select **☰ → Restart** so the add-in loads the changes. Try `=FD.PRICE("AAPL")` with your Alpaca credentials.

**Local** values stay on the machine and take precedence over **Workbook** values with the same name. Workbook values travel with the file. Use Workbook only for settings you intend to share. Other trusted workbooks can read Local values, and clearing the Office cache can erase them. Keep a secure backup. See [xlwings Studio environment variables](https://studio.xlwings.org/environment-variables).

### Excel error messages

In xlwings Studio, open **Environment Variables**, select **Local**, add `FD_ERROR_MODE`, save and restart Studio. The setting applies to all Findatrix worksheet functions. It has no effect on `AsyncClient` or `Client`.

| Value | Result |
| --- | --- |
| `message` (default) | An expected error appears as text in the formula cell. Credential and configuration errors can spill a two-column setup guide. Leave space for up to six rows. |
| `excel` | Let Excel display native errors. Use this mode when formulas rely on `IFERROR()` or `ISERROR()`. |

Values ignore surrounding spaces and capitalization. Blank or unrecognized values use `message`. Excel treats messages as ordinary values, so `IFERROR()` will not intercept them.

For example, if `=FD.PRICE("AAPL","alpaca")` reports missing credentials, generate a key pair in [Alpaca Paper Trading](https://app.alpaca.markets/) under **API Keys**. Save the key ID as `FD_ALPACA_API_KEY` and the secret as `FD_ALPACA_API_SECRET` under **Local**. For Alpha Vantage, [request a key](https://www.alphavantage.co/support/#api-key) and save it as `FD_ALPHA_VANTAGE_API_KEY`. Restart Studio after saving. Keep secrets out of worksheet cells.

SEC EDGAR, FRED and Yahoo Finance need no provider key in Excel. For connection errors, check [proxy settings](#proxy-settings). In either mode, `FD.SNAPSHOT` keeps per-symbol failures in **Status**. Excel registration, blocked spills and separate picture or hyperlink scripts are outside the formula's error handler.

### Optional Excel dropdowns

Findatrix enables dropdowns by default wherever Excel supports them. To disable them, set `FD_ENABLE_DROPDOWNS` to `false` under **Local** in xlwings Studio and restart Studio. Remove the setting or use `true`, `1`, `yes` or `on` to enable dropdowns. Values ignore capitalization and surrounding spaces. Other explicit values disable dropdowns.

**Mac workaround:** After saving `requirements.txt`, click **Update all** in xlwings Studio. If **Restart** or **Update xlwings** reports an error, try **Update all** before disabling dropdowns. Type `=FD.HISTORY(` in a blank cell to check registration.

If Excel reports "Failed to register custom functions" with dropdowns enabled, set `FD_ENABLE_DROPDOWNS` to `false` under **Local** and restart Studio. This overrides any workbook setting. Try typing `=FD.HISTORY(` to check whether Excel recognizes the function.

You can always type choices as quoted text. Argument descriptions include supported choices. macOS does not display per-option tooltips.

## Verify a setting

Run this in the same Python process that runs Findatrix. Change the name to check a different variable. This prints only whether the value is present and nonblank.

```python
import os

name = "FD_EDGAR_USER_AGENT"
print(name, "set" if os.getenv(name, "").strip() else "missing")
```

If the result is `missing`, check the spelling and restart the affected session. A result of `set` confirms availability only. The provider still checks your credentials.

For a temporary setting, assign `os.environ["FD_EDGAR_USER_AGENT"] = "Example Research analyst@example.com"` before creating your client. Replace the example value first. This lasts for the current process and can be inherited by child processes.

## Credentials and identification

If neither the Excel formula nor the Python client selects a provider, prices, snapshots, history and instrument fields use Alpaca when both credentials are present. A missing or blank key or secret selects Yahoo Finance, which uses a CORS proxy in xlwings Studio. Explicit provider selections never fall back.

Where a matching option exists, `Client` and `AsyncClient` use an explicit constructor value first, then the environment variable, then the provider default. Keep secrets out of source control, shared notebooks, and worksheet cells.

| Variable | When to set it |
| --- | --- |
| `FD_ALPACA_API_KEY` | Alpaca paper account API key ID. Set both Alpaca credentials together. |
| `FD_ALPACA_API_SECRET` | Secret paired with the Alpaca key ID. |
| `FD_ALPHA_VANTAGE_API_KEY` | API key for Alpha Vantage requests. |
| `FD_EDGAR_USER_AGENT` | Name or organization and contact email for direct SEC EDGAR requests in desktop Python. |
| `FD_CORS_DEV_KEY` | Optional managed CORS.dev Connection key. Findatrix sends it only to `proxy.cors.dev`. Leave unset for the free route. |

## Request limits and subscription features

Use a positive integer for requests per minute and `true` or `false` for feature switches. Keep limits within your plan. Enabling a feature requires the corresponding provider entitlement.

| Variable | Effect |
| --- | --- |
| `FD_ALPACA_REQUESTS_PER_MINUTE` | Pace Alpaca calls. By default Findatrix imposes no additional Alpaca pacing. |
| `FD_ALPACA_REALTIME_SIP` | Enable real-time SIP data. Defaults to `false` for the Basic plan. |
| `FD_ALPHA_VANTAGE_REQUESTS_PER_MINUTE` | Pace Alpha Vantage calls. The default gap is 1.1 seconds. Snapshot always waits at least 1.1 seconds between requests. |
| `FD_ALPHA_VANTAGE_PREMIUM_DATA` | Enable full adjusted daily history and Company Overview. Defaults to `false`. |

## Proxy settings

In Pyodide, including xlwings Studio, Findatrix checks the provider-specific URL first, then the shared URL, then `https://proxy.cors.dev/`. Use an HTTPS URL prefix. The proxy can see requests and responses. Desktop Python connects directly to these providers.

| Variable | Applies to |
| --- | --- |
| `FD_CORS_PROXY` | Shared proxy for SEC EDGAR, FRED, and Yahoo Finance |
| `FD_EDGAR_PROXY` | SEC EDGAR only |
| `FD_FRED_PROXY` | FRED only |
| `FD_YAHOO_PROXY` | Yahoo Finance only |

See [Paid plans and API keys](paid-provider-setup.md) for provider signup instructions and [Python API](api.md#credentials-and-pyodide) for constructor options.
