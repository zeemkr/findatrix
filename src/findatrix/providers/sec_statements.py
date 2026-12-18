"""Read numeric line items from EDGAR's rendered primary statements."""

import asyncio
from collections import Counter
from datetime import date
from html.parser import HTMLParser
import re
from xml.etree import ElementTree

import pandas as pd

from .base import DataError


ARCHIVES = "https://www.sec.gov/Archives/edgar/data"
SUBMISSIONS = "https://data.sec.gov/submissions"
REPORT_NAMES = {
    "income": re.compile(r"income statements?|statements? of (?:operations|income|earnings|profit (?:or|and) loss)"),
    "balance_sheet": re.compile(r"balance sheets?|statements? of financial (?:position|condition)"),
    "cash_flow": re.compile(r"cash flows?"),
}
_DISPLAY_DATE = re.compile(r"[A-Za-z]+\.?\s+\d{1,2},?\s+\d{4}")
_MONTHS = re.compile(r"(\d+)\s+months? ended", re.IGNORECASE)
_TAG = re.compile(r"'defref_([^']+)'")


class _ReportTable(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.depth = 0
        self.finished = False
        self.row = None
        self.cell = None
        self.in_footnote = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = (attrs.get("class") or "").split()
        if tag == "table" and (self.depth or ("report" in classes and not self.finished)):
            self.depth += 1
        if self.depth != 1:
            return
        if tag == "tr":
            self.row = []
        elif tag in ("td", "th") and self.row is not None:
            self.cell = {"classes": classes, "text": "", "tag": "",
                         "span": int(attrs.get("colspan") or "1")}
        elif self.cell is not None:
            if tag == "br":
                self.cell["text"] += "\n"
            elif tag == "sup":
                self.in_footnote = True
            elif tag == "a":
                match = _TAG.search(attrs.get("onclick") or "")
                if match:
                    self.cell["tag"] = match[1]

    def handle_endtag(self, tag):
        if tag == "sup":
            self.in_footnote = False
        elif tag == "table" and self.depth:
            self.depth -= 1
            self.finished = self.depth == 0
        elif self.depth == 1 and tag in ("td", "th") and self.cell is not None:
            self.row.append(self.cell)
            self.cell = None
            self.in_footnote = False
        elif self.depth == 1 and tag == "tr" and self.row is not None:
            self.rows.append(self.row)
            self.row = None

    def handle_data(self, data):
        if self.depth == 1 and self.cell is not None and not self.in_footnote:
            self.cell["text"] += data


def _report_filename(xml, statement):
    try:
        root = ElementTree.fromstring(xml)
    except ElementTree.ParseError:
        raise DataError("SEC EDGAR returned an invalid filing summary") from None
    for report in root.findall(".//MyReports/Report"):
        title = " ".join((report.findtext("ShortName") or "").lower().split())
        filename = report.findtext("HtmlFileName") or ""
        if (report.findtext("MenuCategory", "").lower() == "statements"
                and "parenthetical" not in title
                and REPORT_NAMES[statement].search(title)
                and re.fullmatch(r"R\d+\.html?", filename, re.IGNORECASE)):
            return filename
    raise DataError(f"SEC EDGAR has no rendered primary {statement} statement for this filing")


def _number(text):
    text = re.sub(r"[\s,$€£¥]", "", text).replace("−", "-")
    if text.startswith("(") and text.endswith(")"):
        text = "-" + text[1:-1]
    if not re.fullmatch(r"[+-]?\d+(?:\.\d+)?", text):
        return None
    return float(text) if "." in text else int(text)


def _statement_column(html, day, statement):
    parser = _ReportTable()
    parser.feed(html)
    parser.close()
    periods = []
    matches = []
    units = "As displayed"
    for row in parser.rows:
        for cell in row:
            if "tl" in cell["classes"]:
                title, *scale = cell["text"].strip().split("\n")
                currency = re.search(r" - ([A-Z]{3}(?: \([^)]*\))?)$", title)
                details = ([currency[1]] if currency else []) + [" ".join(s.split()) for s in scale if s.strip()]
                units = "; ".join(details) or units
        header = [" ".join(cell["text"].split()) for cell in row if "th" in cell["classes"]]
        if not header:
            continue
        durations = [_MONTHS.fullmatch(text) for text in header]
        if any(durations):
            spans = [cell["span"] for cell in row if "th" in cell["classes"]]
            periods = [int(match[1]) if match else None
                       for match, span in zip(durations, spans) for _ in range(span)]
        if any(_DISPLAY_DATE.fullmatch(text) for text in header):
            matches = [index for index, text in enumerate(header)
                       if _DISPLAY_DATE.fullmatch(text) and pd.Timestamp(text.replace(".", "")).date() == day]
            if matches:
                break
    if not matches:
        raise DataError(f"SEC EDGAR rendered statement has no column for {day}")

    column = matches[0]
    if len(matches) > 1 and all(i < len(periods) and periods[i] is not None for i in matches):
        prefer = max if statement == "cash_flow" else min
        column = prefer(matches, key=periods.__getitem__)
    if column < len(periods) and periods[column] is not None:
        units += f"; {periods[column]} months ended"

    values = {}
    occurrences = Counter()
    for row in parser.rows:
        if (not row or "pl" not in row[0]["classes"] or column + 1 >= len(row)):
            continue
        label = " ".join(row[0]["text"].split())
        key = (label, row[0]["tag"])
        occurrences[key] += 1
        cell = row[column + 1]
        if label and any(css in ("num", "nump") for css in cell["classes"]):
            value = _number(cell["text"])
            if value is not None:
                values[(*key, occurrences[key])] = value
    if not values:
        raise DataError(f"SEC EDGAR rendered statement has no numeric line items for {day}")
    return values, units


def _filings(table, form, start, end):
    for kind, report_date, accession in zip(
        table.get("form", ()), table.get("reportDate", ()), table.get("accessionNumber", ())
    ):
        if kind != form or not re.fullmatch(r"\d{10}-\d{2}-\d{6}", accession):
            continue
        try:
            day = date.fromisoformat(report_date)
        except (TypeError, ValueError):
            continue
        if start <= day < end:
            yield day, accession.replace("-", "")


async def read_submissions(fetch, cik):
    return await fetch(f"{SUBMISSIONS}/CIK{cik.zfill(10)}.json", 900)


async def read_statement_lines(fetch, cik, statement, frequency, start, end):
    """Fetch the current-period column from each original 10-K or 10-Q in range."""
    submissions = (await read_submissions(fetch, cik)).get("filings", {})
    form = "10-K" if frequency == "annual" else "10-Q"
    filings = {}
    for day, accession in _filings(submissions.get("recent", {}), form, start, end):
        filings.setdefault(day, accession)
    for shard in submissions.get("files", ()):
        name = shard.get("name", "")
        if (re.fullmatch(rf"CIK{cik.zfill(10)}-submissions-\d+\.json", name)
                and shard.get("filingTo", "") >= start.isoformat()):
            for day, accession in _filings(await fetch(f"{SUBMISSIONS}/{name}", 86400), form, start, end):
                filings.setdefault(day, accession)

    concurrent = asyncio.Semaphore(4)

    async def load(day, accession):
        root = f"{ARCHIVES}/{int(cik)}/{accession}"
        async with concurrent:
            summary = await fetch(f"{root}/FilingSummary.xml", 86400, text=True)
            filename = _report_filename(summary, statement)
            report = await fetch(f"{root}/{filename}", 86400, text=True)
        return _statement_column(report, day, statement)

    days = sorted(filings, reverse=True)
    results = await asyncio.gather(*(load(day, filings[day]) for day in days))
    keys = list(dict.fromkeys(key for values, _ in results for key in values))
    counts = Counter(label for label, _, _ in keys)
    labels = [label if counts[label] == 1 else f"{label} [{tag or 'line'} #{number}]"
              for label, tag, number in keys]
    frame = pd.DataFrame([[values.get(key) for key in keys] for values, _ in results],
                         index=pd.DatetimeIndex(days, name="Date"), columns=labels).sort_index()
    frame.attrs["sec_edgar_display_units"] = {pd.Timestamp(day): units
                                               for day, (_, units) in zip(days, results)}
    return frame
