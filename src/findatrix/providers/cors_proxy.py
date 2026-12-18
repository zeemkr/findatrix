"""Shared configuration for Findatrix CORS transports."""

from os import getenv


DEFAULT_CORS_PROXY = "https://proxy.cors.dev/"


def configured_proxy(provider_variable):
    return (getenv(provider_variable, "").strip()
            or getenv("FD_CORS_PROXY", "").strip()
            or DEFAULT_CORS_PROXY)


def cors_dev_headers(authority):
    if authority.casefold() not in ("proxy.cors.dev", "proxy.cors.dev:443"):
        return {}
    key = getenv("FD_CORS_DEV_KEY", "").strip()
    return {"X-Cors-Key": key} if key else {}
