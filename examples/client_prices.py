"""Compare synchronous and asynchronous prices with Alpaca Basic credentials.

In a Pyodide notebook, import these helpers and call prices() or await
prices_async(). In a desktop script, run this file to print the latest prices.
"""

from findatrix import AsyncClient, Client


def prices():
    return Client(provider="alpaca").price(["AAPL", "MSFT"])


async def prices_async():
    return await AsyncClient(provider="alpaca").price(["AAPL", "MSFT"])


if __name__ == "__main__":
    print(prices())
