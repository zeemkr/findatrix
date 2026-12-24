"""Download economic series from FRED's public graph CSV endpoint."""

from datetime import date, timedelta
from html.parser import HTMLParser
from io import StringIO
import re
import sys
from typing import Annotated, Literal
from urllib.parse import urlencode, urlsplit

import pandas as pd

from .base import DataError, check_history_start
from .cors_proxy import configured_proxy, cors_dev_headers
from .direct_http import get_text


HOST = "fred.stlouisfed.org"
FREQUENCIES = {
    "d": "Daily",
    "w": "Weekly, Ending Friday",
    "wem": "Weekly, Ending Monday",
    "wetu": "Weekly, Ending Tuesday",
    "wew": "Weekly, Ending Wednesday",
    "weth": "Weekly, Ending Thursday",
    "wef": "Weekly, Ending Friday",
    "wesa": "Weekly, Ending Saturday",
    "wesu": "Weekly, Ending Sunday",
    "bw": "Biweekly, Ending Wednesday",
    "bwem": "Biweekly, Ending Monday",
    "bwew": "Biweekly, Ending Wednesday",
    "m": "Monthly",
    "q": "Quarterly",
    "sa": "Semiannual",
    "a": "Annual",
}
_FREQUENCY_TOOLTIPS = {
    "native": "Native frequency (default)",
    **{code: label.replace(", Ending ", ", ") for code, label in FREQUENCIES.items()},
}
FredFrequency = Annotated[
    Literal["native", "d", "w", "wem", "wetu", "wew", "weth", "wef", "wesa", "wesu",
            "bw", "bwem", "bwew", "m", "q", "sa", "a"],
    {"tooltips": _FREQUENCY_TOOLTIPS},
]
_FREQUENCY_CODES = {f"{code} - {label}".casefold(): code
                    for code, label in _FREQUENCY_TOOLTIPS.items()}
_FREQUENCY_CODES["native - native frequency"] = "native"


def _proxy_target(path):
    proxy = configured_proxy("FD_FRED_PROXY")
    message = "FD_FRED_PROXY or FD_CORS_PROXY must be an HTTPS URL prefix without credentials, query, or fragment"
    try:
        parsed = urlsplit(proxy)
        port = parsed.port
    except ValueError:
        raise ValueError(message) from None
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
            or port == 0 or any(char in "?#\\" or char.isspace() or ord(char) < 32 for char in proxy)):
        raise ValueError(message)
    return parsed.netloc, f"{parsed.path.rstrip('/')}/https://{HOST}{path}"


def _series_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", value.strip()):
        raise ValueError("Supply one FRED series ID, such as DGS10")
    return value.strip().upper()


class _MetadataTable(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.in_table = False
        self.row = None
        self.cell = None

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.in_table = dict(attrs).get("aria-label", "").lower().startswith("metadata - ")
        if not self.in_table:
            return
        if tag == "tr":
            self.row = []
        elif tag in ("th", "td") and self.row is not None:
            self.cell = []
        elif tag in ("br", "p", "li") and self.cell is not None:
            self.cell.append(" ")

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if not self.in_table:
            return
        if tag in ("th", "td") and self.cell is not None:
            self.row.append(" ".join("".join(self.cell).split()))
            self.cell = None
        elif tag == "tr":
            if self.row is not None and len(self.row) == 2:
                self.rows.append(self.row)
            self.row = None
        elif tag == "table":
            self.in_table = False


class FredProvider:
    def __init__(self, timeout=30, *, cors_dev_key=None):
        self.timeout = timeout
        self.cors_dev_key = cors_dev_key

    async def _get(self, path, content_type):
        host = HOST
        headers = {"Accept": content_type}
        if sys.platform == "emscripten":
            host, path = _proxy_target(path)
            headers.update(cors_dev_headers(host, self.cors_dev_key))
        else:
            headers["Connection"] = "close"
        return await get_text(host, path, self.timeout, provider="FRED", headers=headers)

    async def info(self, series_id):
        series_id = _series_id(series_id)
        page = await self._get(f"/data/{series_id}", "text/html")
        table = _MetadataTable()
        table.feed(page)
        table.close()
        fields = dict(table.rows)
        if fields.get("Series ID") != series_id or not fields.get("Title"):
            raise DataError(f"No FRED metadata table for {series_id}")
        return pd.DataFrame(table.rows, columns=["Field", "Value"])

    async def _history_start(self, series_id):
        # A failed optional lookup cannot establish why the CSV was empty.
        try:
            info = await self.info(series_id)
            span = dict(info.itertuples(index=False, name=None)).get("Date Range", "")
            first, last = map(date.fromisoformat, span.split(" to "))
        except (DataError, ValueError):
            return None
        return first if first <= last else None

    async def observations(self, series_id, start, end, frequency):
        series_id = _series_id(series_id)
        if isinstance(frequency, str):
            frequency = frequency.strip().casefold()
            frequency = _FREQUENCY_CODES.get(frequency, frequency)
        if frequency not in ("native", *FREQUENCIES):
            raise ValueError("Choose native or a supported FRED frequency code")
        if end is not None and (end == date.min or (start is not None and start >= end)):
            raise ValueError("start must precede end")
        params = {"id": series_id}
        if start is not None:
            params["cosd"] = start.isoformat()
        if end is not None:
            params["coed"] = (end - timedelta(days=1)).isoformat()
        if frequency != "native":
            params.update(fq=FREQUENCIES[frequency], fam="avg")
        try:
            raw = await self._get(f"/graph/fredgraph.csv?{urlencode(params)}", "text/csv")
        except DataError as exc:
            # FRED can return 404 for a weekend-only range. Verify with the
            # unbounded series and apply the original date filters below.
            if str(exc) != "FRED returned HTTP 404" or (start is None and end is None):
                raise
            params.pop("cosd", None)
            params.pop("coed", None)
            raw = await self._get(f"/graph/fredgraph.csv?{urlencode(params)}", "text/csv")
        try:
            frame = pd.read_csv(StringIO(raw), dtype=str, na_values=["."])
            if (len(frame.columns) != 2 or frame.columns[0].lower() not in ("date", "observation_date")
                    or frame.columns[1].upper() != series_id):
                raise ValueError("unexpected CSV header")
            dates = pd.to_datetime(frame.iloc[:, 0], format="%Y-%m-%d")
            if dates.isna().any():
                raise ValueError("missing observation date")
            values = pd.to_numeric(frame.iloc[:, 1])
        except (ValueError, TypeError) as exc:
            raise DataError(f"Invalid FRED CSV for {series_id}") from exc
        result = pd.DataFrame({series_id: values.to_numpy(dtype=float)}, index=pd.DatetimeIndex(dates, name="Date"))
        if start is not None:
            result = result[result.index >= pd.Timestamp(start)]
        if end is not None:
            result = result[result.index < pd.Timestamp(end)]
            if result.empty:
                earliest = await self._history_start(series_id)
                if earliest is not None:
                    check_history_start("FRED", series_id, end, earliest)
        return result
