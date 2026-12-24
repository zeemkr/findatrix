"""Direct HTTPS requests from desktop Python and xlwings Studio."""

import asyncio
from functools import cache
from http.client import HTTPSConnection
from importlib import metadata
import json
from pathlib import Path
import tomllib

from .base import DataError


@cache
def _user_agent():
    # An editable installation can retain metadata from an earlier release.
    src = Path(__file__).resolve().parents[2]
    manifest = src.parent / "pyproject.toml"
    if src.name == "src" and manifest.is_file():
        with manifest.open("rb") as stream:
            project = tomllib.load(stream).get("project", {})
        if project.get("name") == "findatrix" and project.get("version"):
            return f"Findatrix/{project['version']}"
    try:
        return f"Findatrix/{metadata.version('findatrix')}"
    except metadata.PackageNotFoundError:
        return "Findatrix/unknown"


def _native_get(host, path, headers, timeout):
    if not any(name.lower() == "user-agent" for name in headers):
        headers = {**headers, "User-Agent": _user_agent()}
    connection = HTTPSConnection(host, timeout=timeout)
    try:
        connection.request("GET", path, headers=headers)
        response = connection.getresponse()
        return response.status, response.read() if response.status == 200 else b""
    finally:
        connection.close()


async def get_text(host, path, timeout, *, provider, headers=None):
    headers = headers or {}
    try:
        try:
            from pyodide.http import pyfetch
        except ImportError:
            status, body = await asyncio.to_thread(_native_get, host, path, headers, timeout)
        else:
            async def fetch():
                response = await pyfetch(f"https://{host}{path}", headers=headers,
                                         credentials="omit", redirect="error")
                return response.status, await response.string() if response.ok else ""

            status, body = await asyncio.wait_for(fetch(), timeout=timeout)
    except Exception:
        # The underlying exception can contain request credentials.
        raise DataError(f"Unable to reach {provider} directly") from None
    if status != 200:
        raise DataError(f"{provider} returned HTTP {status}")
    return body.decode("utf-8-sig", errors="replace") if isinstance(body, bytes) else body


async def get_json(host, path, timeout, *, provider, headers=None):
    body = await get_text(host, path, timeout, provider=provider, headers=headers)
    try:
        data = json.loads(body)
    except (ValueError, TypeError):
        raise DataError(f"Invalid {provider} JSON response") from None
    if not isinstance(data, dict):
        raise DataError(f"Invalid {provider} response")
    return data
