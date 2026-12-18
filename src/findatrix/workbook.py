"""Temporary, request-owned worksheet and live formula reads."""
import asyncio
from contextlib import asynccontextmanager
from time import monotonic
from uuid import uuid4

from .providers.base import DataError


@asynccontextmanager
async def scratch(book):
    active = book.sheets.active
    sheet = book.sheets.add(name="fx_" + uuid4().hex[:16])
    try:
        active.activate()
        await book.flush()
        yield sheet
    finally:
        sheet.delete()
        await book.flush()


async def evaluate(book, cell, formula, timeout):
    # Each call starts with an empty cell so a previous result cannot be reused.
    cell.clear_contents()
    await book.flush()
    cell.formula = formula
    await book.flush()
    deadline = monotonic() + timeout
    while True:
        value = await cell.options(err_to_str=True).get_value()
        if value is not None and value not in ("", "#BUSY!", "#GETTING_DATA"):
            if isinstance(value, str) and value.startswith("#"):
                raise DataError(f"Excel returned {value}")
            return value
        if monotonic() >= deadline:
            raise DataError(f"Excel formula timed out after {timeout:g} seconds")
        await asyncio.sleep(0.25)
