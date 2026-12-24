"""Official links shared by the TOP50 rows and price tab."""
from urllib.parse import urlsplit

from functools import lru_cache
from pathlib import Path
import csv


def _url(value):
    if isinstance(value, str):
        value = value.strip()
        try:
            parts = urlsplit(value)
            if parts.scheme in {"http", "https"} and parts.hostname:
                return value
        except ValueError:
            pass
    return ""


def price_documents(row):
    record=row["snapshot"]
    return record["prices"],record["resources"]


def audit_subject(row,prices):
    if len(prices)<2:
        return "가격표"
    url=_url(row.get("price_url"))
    return next((label for link,label in prices if link==url),"기본 문서")
