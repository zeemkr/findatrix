"""Render expected worksheet failures without changing the Python APIs."""
from functools import wraps
import os
import re

from .providers.alpaca import MISSING_CREDENTIALS
from .providers.alpha_vantage import AlphaVantageProvider
from .providers.base import DataError


_GUIDE = "https://investmentstech.com/findatrix/environment-variables.html"
_SETUP = "xlwings Studio > Environment Variables > Local. Save and restart Studio."
_KEYS = {
    "alpaca": (
        "Alpaca", MISSING_CREDENTIALS, "FD_ALPACA_API_KEY, FD_ALPACA_API_SECRET",
        "Open Paper Trading > API Keys and generate a key pair.", "https://app.alpaca.markets/",
    ),
    "alpha vantage": (
        "Alpha Vantage", AlphaVantageProvider.credential_error, "FD_ALPHA_VANTAGE_API_KEY",
        "Request a free API key.", "https://www.alphavantage.co/support/#api-key",
    ),
}


def _excel_mode():
    return os.getenv("FD_ERROR_MODE", "message").strip().casefold() == "excel"


def _safe_text(message):
    # Provider responses can echo request details. Never display request URLs.
    for name in ("FD_ALPACA_API_KEY", "FD_ALPACA_API_SECRET", "FD_ALPHA_VANTAGE_API_KEY",
                 "FD_CORS_DEV_KEY", "FD_EDGAR_USER_AGENT"):
        value = os.getenv(name, "").strip()
        if value:
            message = message.replace(value, "[redacted]")
    message = re.sub(r"https?://\S+", "[URL removed]", message, flags=re.I)
    return " ".join(message.split())[:1000]


def _setup(error, variables, action, url=None):
    rows = [["Error", error], ["Settings", variables], ["Action", action]]
    if url:
        rows.append(["Get key", url])
    return rows + [["Setup", _SETUP], ["Guide", _GUIDE]]


def _message(message):
    text = message.casefold()
    safe = _safe_text(message)
    limits = ("http 429", "rate limit", "quota", "requests per day", "requests per minute",
              "requests per second", "call frequency", "too many requests")
    if any(token in text for token in limits):
        return f"Error: {safe} Wait for the request limit to reset before retrying."

    denied = "http 401" in text or "http 403" in text
    for provider, (label, missing, names, action, url) in _KEYS.items():
        if missing in message:
            return _setup(f"Missing {label} credentials", names, action, url)
        if provider in text and (denied or "invalid api key" in text or "invalid apikey" in text
                                 or ("apikey" in text and "invalid" in text)):
            return _setup(f"{label} denied access", names,
                          "Check the key and plan permissions. " + action, url)

    if "fd_edgar_user_agent" in text:
        return _setup("EDGAR identification required", "FD_EDGAR_USER_AGENT",
                      "Enter your name or organization and contact email.")
    # "proxy" is also a valid SEC filing category.
    if any(token in text for token in ("_proxy", "yahoo proxy", "edgar proxy", "fred proxy",
                                       "cors.dev", "fd_cors_dev_key")) or (
        "fred" in text and (denied or "unable to reach" in text)
    ):
        override = next((f"FD_{name.upper()}_PROXY" for name in ("yahoo", "edgar", "fred")
                         if name in text), None)
        settings = f"{override} or FD_CORS_PROXY" if override else "FD_CORS_PROXY"
        if denied or "fd_cors_dev_key" in text:
            return _setup(safe, settings + " (optional key: FD_CORS_DEV_KEY)",
                          "Check proxy access. For paid cors.dev, create a Connection, "
                          "allow the provider domains and copy its key to FD_CORS_DEV_KEY.",
                          "https://cors.dev/docs/")
        return _setup(safe, settings,
                      "Check the HTTPS proxy or clear overrides to use the default. "
                      "For keyed cors.dev access, verify FD_CORS_DEV_KEY and allowed domains.")
    if "stock_cells" in text or "stockhistory" in text or "excel stocks" in text:
        return f"Error: {safe} Check Microsoft 365 access and the linked Stocks cell."
    if "fd_" in text:
        settings = re.findall(r"\bFD_[A-Z0-9_]+\b", message)
        if settings:
            return _setup(safe, ", ".join(settings), "Correct the setting or remove it to use the default.")
    if "invalid isoformat string" in text:
        return "Error: Supply an Excel date or ISO date text (YYYY-MM-DD)."
    if "timed out" in text or "unable to reach" in text:
        return f"Error: {safe} Check your connection and retry."
    return f"Error: {safe or 'No data returned.'}"


def snapshot_status(status):
    """Keep a single status cell even when a provider rejects one request."""
    if _excel_mode() or not isinstance(status, str) or not status.startswith("Error: "):
        return status
    result = _message(status.removeprefix("Error: "))
    if isinstance(result, str):
        return result
    return " | ".join(f"{label}: {value}" for label, value in result)


def worksheet_errors(function):
    @wraps(function)
    async def wrapped(*args, **kwargs):
        try:
            return await function(*args, **kwargs)
        except (DataError, ValueError) as exc:
            if _excel_mode():
                raise
            return _message(str(exc))

    return wrapped
