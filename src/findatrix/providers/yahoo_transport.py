"""Yahoo HTTP transport for desktop Python and xlwings Lite."""
import asyncio
from contextlib import asynccontextmanager
import sys
from urllib.parse import urlsplit

from ..workbook import evaluate, scratch
from .base import DataError
from .cors_proxy import DEFAULT_CORS_PROXY, configured_proxy, cors_dev_headers
from .direct_http import get_text

DEFAULT_YAHOO_PROXY = DEFAULT_CORS_PROXY
CONFIGURED_YAHOO_PROXY = object()


def default_yahoo_proxy():
    return configured_proxy("FD_YAHOO_PROXY")


def office_platform():
    try:
        import js
    except ImportError:
        # Preserve the existing workbook transport outside Pyodide.
        return None
    try:
        platform = str(js.Office.context.platform)
    except (AttributeError, TypeError) as exc:
        raise DataError("Unable to determine the Excel platform") from exc
    if not platform or platform.lower() in ("undefined", "null", "none"):
        raise DataError("Unable to determine the Excel platform")
    return platform


def uses_webservice(book, enabled):
    if book is None or not enabled:
        return False
    platform = office_platform()
    return (sys.platform == "win32" if platform is None else platform.casefold() == "pc")


@asynccontextmanager
async def webservice_transport(book, timeout):
    async with scratch(book) as sheet:
        async def fetch(url):
            if len(url) > 2048:
                raise DataError("Excel WEBSERVICE URL exceeds 2048 characters; call use_webservice(False) on the Yahoo provider")
            try:
                raw = await evaluate(book, sheet["A1"], f'=WEBSERVICE("{url}")', timeout)
            except DataError as exc:
                raise DataError(
                    f"WEBSERVICE failed ({exc}). Call use_webservice(False) on the Yahoo provider."
                ) from exc
            if not isinstance(raw, str) or len(raw) >= 32767:
                raise DataError("Invalid or oversized Excel WEBSERVICE response; call use_webservice(False) on the Yahoo provider")
            return raw
        yield fetch


def _proxy_prefix(proxy):
    if proxy is None:
        raise DataError("Yahoo proxy is disabled; non-PC Excel requires a proxy")
    if not isinstance(proxy, str):
        raise ValueError("yahoo_proxy must be an HTTPS URL or None")
    message = "yahoo_proxy, FD_YAHOO_PROXY or FD_CORS_PROXY must be an HTTPS URL prefix without credentials, query or fragment"
    try:
        parsed = urlsplit(proxy)
        port = parsed.port
    except ValueError as exc:
        raise ValueError(message) from exc
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
            or "?" in proxy or "#" in proxy or "\\" in proxy or port == 0
            or any(character.isspace() or ord(character) < 32 for character in proxy)):
        raise ValueError(message)
    return proxy.rstrip("/") + "/"


async def _proxy_fetch(url, timeout):
    target = urlsplit(url)
    try:
        from pyodide.http import pyfetch
    except ImportError:
        path = target.path + ("?" + target.query if target.query else "")
        return await get_text(target.netloc, path, timeout, provider="Yahoo proxy")

    async def read():
        headers = cors_dev_headers(target.netloc) if target.scheme == "https" else {}
        response = await pyfetch(url, method="GET", headers=headers, credentials="omit", redirect="error")
        if not response.ok:
            if response.status == 429 and target.netloc.casefold() in ("proxy.cors.dev", "proxy.cors.dev:443"):
                headers = {name.lower(): value for name, value in response.headers.items()}
                source = headers.get("x-cors-source")
                if source == "upstream":
                    raise DataError("Yahoo Finance returned HTTP 429 via cors.dev")
                if source == "gateway":
                    raise DataError("cors.dev returned HTTP 429 for a Yahoo Finance request")
                raise DataError("Yahoo proxy returned HTTP 429 (source unknown)")
            raise DataError(f"Yahoo proxy returned HTTP {response.status}")
        return await response.string()

    try:
        return await asyncio.wait_for(read(), timeout=timeout)
    except DataError:
        raise
    except asyncio.TimeoutError as exc:
        raise DataError(f"Yahoo proxy request timed out after {timeout:g} seconds") from exc
    except Exception:
        raise DataError("Yahoo proxy request failed") from None


@asynccontextmanager
async def yahoo_transport(book, timeout, proxy=DEFAULT_YAHOO_PROXY, *, worksheet=False, use_webservice=False):
    if book is None and not worksheet and sys.platform != "emscripten":
        async def fetch(url):
            parsed = urlsplit(url)
            path = parsed.path + ("?" + parsed.query if parsed.query else "")
            return await get_text(parsed.netloc, path, timeout, provider="Yahoo Finance",
                                  headers={"User-Agent": "Mozilla/5.0"})

        yield fetch
        return

    if uses_webservice(book, use_webservice):
        async with webservice_transport(book, timeout) as fetch:
            yield fetch
        return

    prefix = _proxy_prefix(proxy)

    async def fetch(url):
        return await _proxy_fetch(prefix + url, timeout)

    yield fetch
