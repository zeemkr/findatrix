"""Read standard US-GAAP statement facts from SEC EDGAR."""

import asyncio
from collections import OrderedDict
from datetime import date
from numbers import Integral
from os import getenv
import sys
from threading import Lock
from time import monotonic
from urllib.parse import urlsplit

import pandas as pd

from .base import DataError
from .cors_proxy import DEFAULT_CORS_PROXY as DEFAULT_PROXY, configured_proxy, cors_dev_headers
from .direct_http import get_json, get_text
from .financials import statement_dates
from .request_pacing import RequestPacer
from .sec_filings import filing_options, read_filings
from .sec_statements import read_statement_lines, read_submissions


TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK"
_CACHE_SIZE = 32
_cache = OrderedDict()
_cache_lock = Lock()
_pending = {}
_pacer = RequestPacer()
INFO_FIELDS = (
    "name", "cik", "tickers", "exchanges", "sic", "sicDescription", "entityType",
    "category", "fiscalYearEnd", "stateOfIncorporation", "website",
)

MEASURES = {
    "income": {
        "TotalRevenue": ("RevenueFromContractWithCustomerExcludingAssessedTax",
                         "Revenues", "SalesRevenueNet"),
        "CostOfRevenue": ("CostOfRevenue", "CostOfGoodsAndServicesSold"),
        "GrossProfit": ("GrossProfit",),
        "OperatingIncome": ("OperatingIncomeLoss",),
        "PretaxIncome": ("IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",),
        "TaxProvision": ("IncomeTaxExpenseBenefit",),
        "NetIncome": ("NetIncomeLoss", "ProfitLoss"),
        "BasicEPS": ("EarningsPerShareBasic",),
        "DilutedEPS": ("EarningsPerShareDiluted",),
    },
    "balance_sheet": {
        "TotalAssets": ("Assets",),
        "CurrentAssets": ("AssetsCurrent",),
        "CashAndCashEquivalents": ("CashAndCashEquivalentsAtCarryingValue",),
        "Inventory": ("InventoryNet",),
        "NetPPE": ("PropertyPlantAndEquipmentNet",),
        "TotalLiabilities": ("Liabilities",),
        "CurrentLiabilities": ("LiabilitiesCurrent",),
        "StockholdersEquity": ("StockholdersEquity",),
    },
    "cash_flow": {
        "OperatingCashFlow": ("NetCashProvidedByUsedInOperatingActivities",),
        "InvestingCashFlow": ("NetCashProvidedByUsedInInvestingActivities",),
        "FinancingCashFlow": ("NetCashProvidedByUsedInFinancingActivities",),
        "CapitalExpenditure": ("PaymentsToAcquirePropertyPlantAndEquipment",),
        "CashDividendsPaid": ("PaymentsOfDividends", "PaymentsOfDividendsCommonStock"),
        "RepurchaseOfCapitalStock": ("PaymentsForRepurchaseOfCommonStock",),
    },
}


def _proxy():
    value = configured_proxy("FD_EDGAR_PROXY")
    message = "FD_EDGAR_PROXY or FD_CORS_PROXY must be an HTTPS URL prefix without credentials, query, or fragment"
    try:
        url = urlsplit(value)
        port = url.port
    except ValueError:
        raise ValueError(message) from None
    if (url.scheme != "https" or not url.hostname or url.username is not None
            or port == 0 or any(char in "?#\\" or char.isspace() or ord(char) < 32 for char in value)):
        raise ValueError(message)
    return url.netloc, url.path.rstrip("/") + "/"


async def _download(key, timeout, ttl, user_agent, cors_dev_key=None):
    host, path, text = key
    fetch = get_text if text else get_json
    await _pacer.wait(0.2)
    if user_agent is None:
        headers = cors_dev_headers(host, cors_dev_key)
        options = {"headers": headers} if headers else {}
        payload = await fetch(host, path, timeout, provider="SEC EDGAR proxy", **options)
    else:
        payload = await fetch(host, path, timeout, provider="SEC EDGAR",
                              headers={"User-Agent": user_agent})
    with _cache_lock:
        _cache[key] = (monotonic() + ttl, payload)
        _cache.move_to_end(key)
        if len(_cache) > _CACHE_SIZE:
            _cache.popitem(last=False)
    return payload


async def _cached_json(key, timeout, ttl, user_agent, cors_dev_key=None):
    with _cache_lock:
        cached = _cache.get(key)
        if cached is not None and cached[0] > monotonic():
            _cache.move_to_end(key)
            return cached[1]
    pending_key = (asyncio.get_running_loop(), key)
    task = _pending.get(pending_key)
    if task is None:
        task = asyncio.create_task(_download(key, timeout, ttl, user_agent, cors_dev_key))
        _pending[pending_key] = task

        def finished(done):
            _pending.pop(pending_key, None)
            if not done.cancelled():
                done.exception()  # A worksheet may cancel all its waiting formulas.

        task.add_done_callback(finished)
    return await asyncio.shield(task)


def _period_values(facts, tags, unit, start, end, frequency, *, snapshot=False):
    values = {}
    annual = frequency == "a"
    for priority, tag in enumerate(tags):
        for fact in facts.get(tag, {}).get("units", {}).get(unit, ()):
            try:
                form = fact["form"].removesuffix("/A")
                day = date.fromisoformat(fact["end"])
                filed = fact["filed"]
                value = fact["val"]
                if form not in ("10-K", "10-Q") or (annual and form != "10-K"):
                    continue
                if not start <= day < end or type(value) not in (int, float):
                    continue
                if snapshot:
                    if "start" in fact:
                        continue
                else:
                    days = (day - date.fromisoformat(fact["start"])).days + 1
                    low, high = (335, 395) if annual else (61, 121)
                    if not low <= days <= high:
                        continue
            except (KeyError, TypeError, ValueError):
                continue
            rank = (filed, -priority)
            if day not in values or rank > values[day][0]:
                values[day] = (rank, value)
    return {day: value for day, (_, value) in values.items()}


class SecEdgarProvider:
    def __init__(self, timeout=30, *, use_proxy=None, user_agent=None, cors_dev_key=None):
        self.timeout = timeout
        self.user_agent = user_agent
        self.cors_dev_key = cors_dev_key
        self.use_proxy = (sys.platform == "emscripten") if use_proxy is None else use_proxy

    async def _fetch(self, url, ttl, *, text=False):
        if self.use_proxy:
            host, prefix = _proxy()
            return await _cached_json((host, prefix + url, text), self.timeout, ttl, None, self.cors_dev_key)
        user_agent = (getenv("FD_EDGAR_USER_AGENT", "") if self.user_agent is None else self.user_agent).strip()
        if not user_agent:
            raise DataError("Set FD_EDGAR_USER_AGENT to your name or organization and contact email")
        target = urlsplit(url)
        return await _cached_json((target.netloc, target.path, text), self.timeout, ttl, user_agent)

    async def _resolve_cik(self, symbol):
        symbol = symbol.strip().upper()
        if not symbol or len(symbol.split()) != 1 or "," in symbol:
            raise ValueError("Supply one ticker or SEC CIK")
        cik = symbol.removeprefix("CIK")
        if cik.isascii() and cik.isdecimal() and 1 <= len(cik) <= 10:
            return cik
        tickers = await self._fetch(TICKERS_URL, 86400)
        cik = next((str(row["cik_str"]) for row in tickers.values()
                    if row["ticker"].replace(".", "-") == symbol.replace(".", "-")), None)
        if cik is None:
            raise DataError(f"SEC EDGAR has no CIK for {symbol}")
        return cik

    async def shares(self, symbol):
        """Return (measurement date, shares, filing date) from cached Company Facts."""
        cik = await self._resolve_cik(symbol)
        payload = await self._fetch(f"{FACTS_URL}{cik.zfill(10)}.json", 900)
        facts = payload.get("facts", {})
        reports = {}
        for namespace, tag in (("dei", "EntityCommonStockSharesOutstanding"),
                               ("us-gaap", "CommonStockSharesOutstanding")):
            entries = facts.get(namespace, {}).get(tag, {}).get("units", {}).get("shares", [])
            for fact in entries:
                try:
                    day = date.fromisoformat(fact["end"])
                    filed = date.fromisoformat(fact["filed"])
                    count = int(fact["val"])
                    if day > filed or count <= 0 or count != fact["val"]:
                        continue
                except (ValueError, TypeError, KeyError, OverflowError):
                    continue
                # Ignore comparative periods repeated in later balance sheets.
                key = fact.get("accn") or filed
                rank = (namespace == "dei", day)
                if key not in reports or rank > reports[key][0]:
                    reports[key] = (rank, (day, count, filed))
        return sorted({row for _, row in reports.values()}, key=lambda row: (row[0], row[2]))

    async def field_names(self, symbol):
        return list(await self.fields(symbol))

    async def filings(self, symbol, *, start=None, end=None, forms=()):
        start, end, filters = filing_options(start, end, forms)
        if isinstance(symbol, Integral) and not isinstance(symbol, bool) and 1 <= symbol <= 9_999_999_999:
            symbol = str(symbol)
        if not isinstance(symbol, str):
            raise ValueError("Supply one ticker or SEC CIK")
        cik = await self._resolve_cik(symbol)
        return await read_filings(self._fetch, cik, start, end, filters)

    async def fields(self, symbol, names=None):
        if names is not None:
            names = [names] if isinstance(names, str) else list(names)
            if any(not isinstance(name, str) or not name.strip() for name in names):
                raise ValueError("Field names must be nonempty strings")
            if not names:
                return {}
        cik = await self._resolve_cik(symbol)
        data = await read_submissions(self._fetch, cik)
        if not data.get("name"):
            raise DataError("SEC EDGAR returned no company information")
        info = {name: data.get(name) for name in INFO_FIELDS}
        info["cik"] = cik.zfill(10)
        recent = data.get("filings", {}).get("recent", {})
        latest = {name: recent[name][0] for name in ("form", "filingDate", "reportDate", "accessionNumber")
                  if recent.get(name)}
        info["latestFiling"] = latest or None
        return info if names is None else {name: info.get(name) for name in names}

    async def financials(self, symbol, *, statement="income", frequency="a",
                         start=None, end=None, fields=None):
        if statement not in MEASURES:
            raise ValueError("statement must be income, balance_sheet or cash_flow")
        if frequency not in ("a", "q"):
            raise ValueError("SEC EDGAR frequency must be a or q")
        start, end = statement_dates(start, end)
        selected = MEASURES[statement]
        all_fields = isinstance(fields, str) and fields == "all"
        if not all_fields:
            names = [fields] if isinstance(fields, str) else list(fields) if fields is not None else list(selected)
            if not names or any(not isinstance(name, str) or name not in selected for name in names):
                raise ValueError('Supply supported SEC EDGAR measure names or fields="all"')

        cik = await self._resolve_cik(symbol)
        if all_fields:
            return await read_statement_lines(self._fetch, cik, statement, frequency, start, end)
        payload = await self._fetch(f"{FACTS_URL}{cik.zfill(10)}.json", 900)
        facts = payload.get("facts", {}).get("us-gaap")
        if not facts:
            raise DataError("SEC EDGAR returned no standard US-GAAP facts for this company")

        snapshot = statement == "balance_sheet"
        dates = None
        if snapshot:
            anchors = (*MEASURES["income"]["TotalRevenue"], *MEASURES["income"]["NetIncome"],
                       *MEASURES["cash_flow"]["OperatingCashFlow"])
            dates = set()
            for tag in anchors:
                dates.update(_period_values(facts, (tag,), "USD", start, end, "a"))
                if frequency == "q":
                    dates.update(_period_values(facts, (tag,), "USD", start, end, "q"))
        columns = {}
        for name in dict.fromkeys(names):
            unit = "USD/shares" if name in ("BasicEPS", "DilutedEPS") else "USD"
            observations = _period_values(facts, selected[name], unit, start, end,
                                          frequency, snapshot=snapshot)
            columns[name] = {day: value for day, value in observations.items()
                             if dates is None or day in dates}
        result = pd.DataFrame(columns).sort_index()
        result.index = pd.DatetimeIndex(result.index, name="Date")
        return result
