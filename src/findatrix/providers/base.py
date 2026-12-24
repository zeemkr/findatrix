"""The provider contract and common result schema."""
from datetime import date
from typing import Protocol

import pandas as pd

FIELDS = ("Open", "High", "Low", "Close", "Adj Close", "Volume")


class DataError(RuntimeError):
    """The source or Excel could not return a usable result."""


def check_history_start(provider, symbol, end, earliest, *, hint=""):
    """Compare the exclusive request end with a known provider coverage limit."""
    if end <= earliest:
        raise DataError(
            f"{provider} history for {symbol} starts on {earliest}. "
            "The requested dates all precede the available history (end is exclusive). "
            "Choose a date range that includes available observations." + hint
        )


class Provider(Protocol):
    async def price(self, symbol: str) -> float:
        """Return the source's latest available price in instrument currency."""
        ...

    async def history(self, symbol: str, start: date, end: date) -> pd.DataFrame:
        """Return daily rows with a naive exchange-date index for [start, end)."""
        ...


def empty_prices():
    return pd.DataFrame(columns=FIELDS, index=pd.DatetimeIndex([], name="Date"),
                        dtype=float)
