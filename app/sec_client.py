"""Client for the SEC's public EDGAR JSON APIs."""
from __future__ import annotations

import os
import time
from functools import lru_cache
from typing import Any

import httpx
from dotenv import load_dotenv

load_dotenv()

SEC_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SEC_DATA_URL = "https://data.sec.gov"
_CACHE_TTL_SECONDS = 60 * 60


class SECDataError(Exception):
    """Raised when SEC data cannot be retrieved or interpreted."""


class SECClient:
    def __init__(self) -> None:
        user_agent = os.getenv("SEC_USER_AGENT", "").strip()
        if not user_agent or "your.email@" in user_agent.lower():
            raise SECDataError(
                "Set SEC_USER_AGENT in .env to an app name and your real contact email."
            )
        self.headers = {
            "User-Agent": user_agent,
            "Accept-Encoding": "gzip, deflate",
            "Host": "data.sec.gov",
        }
        self._ticker_map: dict[str, dict[str, Any]] | None = None
        self._ticker_map_loaded_at = 0.0
        self._facts_cache: dict[str, tuple[float, dict[str, Any]]] = {}
        self._submissions_cache: dict[str, tuple[float, dict[str, Any]]] = {}

    def _get_json(self, url: str, *, ticker_file: bool = False) -> dict[str, Any]:
        headers = dict(self.headers)
        if ticker_file:
            headers["Host"] = "www.sec.gov"
        try:
            response = httpx.get(url, headers=headers, timeout=30.0)
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as exc:
            raise SECDataError(
                f"SEC returned HTTP {exc.response.status_code} for the requested data."
            ) from exc
        except (httpx.RequestError, ValueError) as exc:
            raise SECDataError(f"Could not retrieve valid SEC JSON: {exc}") from exc

    def ticker_map(self) -> dict[str, dict[str, Any]]:
        now = time.monotonic()
        if self._ticker_map is None or now - self._ticker_map_loaded_at > _CACHE_TTL_SECONDS:
            raw = self._get_json(SEC_TICKERS_URL, ticker_file=True)
            self._ticker_map = {
                str(item["ticker"]).upper(): {
                    "cik": str(item["cik_str"]).zfill(10),
                    "name": item["title"],
                }
                for item in raw.values()
                if item.get("ticker") and item.get("cik_str") is not None
            }
            self._ticker_map_loaded_at = now
        return self._ticker_map

    def company(self, ticker: str) -> dict[str, Any]:
        normalized = ticker.strip().upper()
        company = self.ticker_map().get(normalized)
        if not company:
            raise KeyError(f"Ticker '{normalized}' was not found in the SEC ticker list.")
        return {"ticker": normalized, **company}

    def company_submissions(self, ticker: str) -> dict[str, Any]:
        company = self.company(ticker)
        cik = company["cik"]
        now = time.monotonic()
        cached = self._submissions_cache.get(cik)
        if cached and now - cached[0] < _CACHE_TTL_SECONDS:
            return cached[1]
        submissions = self._get_json(f"{SEC_DATA_URL}/submissions/CIK{cik}.json")
        self._submissions_cache[cik] = (now, submissions)
        return submissions

    def company_facts(self, ticker: str) -> dict[str, Any]:
        company = self.company(ticker)
        cik = company["cik"]
        now = time.monotonic()
        cached = self._facts_cache.get(cik)
        if cached and now - cached[0] < _CACHE_TTL_SECONDS:
            return cached[1]
        facts = self._get_json(f"{SEC_DATA_URL}/api/xbrl/companyfacts/CIK{cik}.json")
        self._facts_cache[cik] = (now, facts)
        return facts


@lru_cache(maxsize=1)
def get_sec_client() -> SECClient:
    return SECClient()
