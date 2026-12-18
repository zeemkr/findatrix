"""Filter EDGAR Submissions records and construct official filing URLs."""

from datetime import date, datetime, timedelta, timezone
import re
from urllib.parse import quote

from .base import DataError
from .sec_statements import ARCHIVES, SUBMISSIONS, read_submissions


DESCRIPTIONS = {
    "8-K": "Current report",
    "10-K": "Annual report",
    "10-Q": "Quarterly report",
    "3": "Initial statement of beneficial ownership of securities",
    "4": "Statement of changes in beneficial ownership of securities",
    "5": "Annual statement of beneficial ownership of securities",
}
TYPES = {"8-k", "10-k", "10-q", "proxy", "ownership"}
FILING_COLUMNS = ("Form type", "Form description", "Filing date", "Reporting date", "Filing URL")
_OWNERSHIP = re.compile(r"(?:(?:SC|SCHEDULE) ?13[DG]|[345])")
_PROXY = re.compile(r"(?:DEF(?:A|M|R|S)?|PRE(?:A|M|R|S)?|DEFC|PREC)\s*14[AC]")
_ACCESSION = re.compile(r"[0-9]{10}-[0-9]{2}-[0-9]{6}")


def filing_options(start, end, types):
    end = end if end is not None else datetime.now(timezone.utc).date() + timedelta(days=1)
    end = date.fromisoformat(end) if isinstance(end, str) else end
    start = date.fromisoformat(start) if isinstance(start, str) else start
    if type(end) is not date or (start is not None and type(start) is not date):
        raise ValueError("Use ISO dates or Excel dates for start and end")
    start = start if start is not None else end - timedelta(days=365)
    if start >= end:
        raise ValueError("start must precede end")
    if isinstance(types, str):
        types = (types,)
    filters = [value.strip().lower() if isinstance(value, str) else ""
               for value in types if value not in (None, "", 0)]
    if not filters or filters[0] == "all":
        return start, end, TYPES
    if any(value not in TYPES for value in filters):
        raise ValueError("Choose 8-k, 10-k, 10-q, proxy, ownership, or all as the first type")
    return start, end, set(filters)


def _category(form):
    if form in ("8-K", "10-K", "10-Q"):
        return form.lower()
    if _OWNERSHIP.fullmatch(form):
        return "ownership"
    if _PROXY.fullmatch(form):
        return "proxy"
    return None


def _description(form, category):
    if form in DESCRIPTIONS:
        return DESCRIPTIONS[form]
    if category == "ownership":
        return "Beneficial ownership report"
    return "Information statement" if form.endswith("14C") else "Proxy materials"


def _filing_url(cik, accession, document):
    root = f"{ARCHIVES}/{int(cik)}/{accession.replace('-', '')}"
    if isinstance(document, str) and re.fullmatch(r"(?:[\w.-]+/)*[\w.-]+", document):
        if all(part not in (".", "..") for part in document.split("/")):
            return f"{root}/{quote(document, safe='/')}"
    return f"{root}/{accession}-index.htm"


def _date(value):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def _rows(table, cik, start, end, filters):
    documents = table.get("primaryDocument", ())
    descriptions = table.get("primaryDocDescription", ())
    reporting_dates = table.get("reportDate", ())
    for i, (form, filed, accession) in enumerate(zip(
        table.get("form", ()), table.get("filingDate", ()), table.get("accessionNumber", ())
    )):
        base_form = form.removesuffix("/A")
        category = _category(base_form)
        filed = _date(filed)
        if category not in filters or filed is None or not start <= filed < end:
            continue
        if not _ACCESSION.fullmatch(accession):
            continue
        description = descriptions[i].strip() if i < len(descriptions) and descriptions[i] else ""
        if not description or description.upper() in (form, base_form, f"FORM {base_form}"):
            description = _description(base_form, category)
            if form != base_form:
                description += " (amendment)"
        reported = _date(reporting_dates[i]) if i < len(reporting_dates) else None
        document = documents[i] if i < len(documents) else ""
        yield accession, [form, description, filed, reported, _filing_url(cik, accession, document)]


async def read_filings(fetch, cik, start, end, filters):
    entity = await read_submissions(fetch, cik)
    if not entity.get("name") or "filings" not in entity:
        raise DataError(f"SEC EDGAR returned no verified company record for CIK {cik.zfill(10)}")
    filings = entity["filings"]
    results = dict(_rows(filings.get("recent", {}), cik, start, end, filters))
    for shard in filings.get("files", ()):
        name = shard.get("name", "")
        first, last = _date(shard.get("filingFrom")), _date(shard.get("filingTo"))
        if not re.fullmatch(rf"CIK{cik.zfill(10)}-submissions-[0-9]+\.json", name):
            continue
        if (last is not None and last < start) or (first is not None and first >= end):
            continue
        table = await fetch(f"{SUBMISSIONS}/{name}", 86400)
        for accession, row in _rows(table, cik, start, end, filters):
            results.setdefault(accession, row)
    return [row for _, row in sorted(
        results.items(), key=lambda item: (item[1][2], item[0]), reverse=True
    )]
