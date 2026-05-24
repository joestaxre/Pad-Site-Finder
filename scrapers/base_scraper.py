"""Base scraper class with rate limiting, retries, rotation, and logging."""

from __future__ import annotations

import logging
import random
import time
from abc import ABC, abstractmethod
from typing import Optional

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

import config


logger = logging.getLogger(__name__)


class BaseScraper(ABC):
    """Base class for all scrapers with built-in rate limiting, retries, and UA rotation."""

    def __init__(self, name: str, rate_limit: float = config.RATE_LIMIT_DEFAULT):
        self.name = name
        self.rate_limit = rate_limit
        self._last_request_time = 0.0
        self.session = self._build_session()
        self.results: list[dict] = []
        logger.info(f"[{self.name}] Scraper initialized (rate_limit={self.rate_limit}s)")

    def _build_session(self) -> requests.Session:
        session = requests.Session()
        retry_strategy = Retry(
            total=config.MAX_RETRIES,
            backoff_factor=config.RETRY_BACKOFF_FACTOR,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=["GET"],
        )
        adapter = HTTPAdapter(max_retries=retry_strategy)
        session.mount("https://", adapter)
        session.mount("http://", adapter)
        return session

    def _get_headers(self) -> dict:
        return {
            "User-Agent": random.choice(config.USER_AGENTS),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
            "Accept-Encoding": "gzip, deflate, br",
            "Connection": "keep-alive",
        }

    def _wait_rate_limit(self):
        elapsed = time.time() - self._last_request_time
        if elapsed < self.rate_limit:
            sleep_time = self.rate_limit - elapsed + random.uniform(0.1, 0.5)
            time.sleep(sleep_time)
        self._last_request_time = time.time()

    def fetch(self, url: str, **kwargs) -> requests.Response | None:
        """Fetch a URL with rate limiting, retries, and UA rotation."""
        self._wait_rate_limit()
        headers = self._get_headers()
        headers.update(kwargs.pop("headers", {}))
        try:
            logger.debug(f"[{self.name}] GET {url}")
            response = self.session.get(
                url,
                headers=headers,
                timeout=config.REQUEST_TIMEOUT,
                **kwargs,
            )
            response.raise_for_status()
            return response
        except requests.RequestException as e:
            logger.error(f"[{self.name}] Failed to fetch {url}: {e}")
            return None

    def add_result(self, record: dict):
        """Add a broker record to results, tagging the source."""
        record.setdefault("source", self.name)
        self.results.append(record)

    @abstractmethod
    def scrape(self) -> list[dict]:
        """Run the scraper and return a list of broker dicts."""
        ...

    def run(self) -> list[dict]:
        """Execute scrape with logging wrapper."""
        logger.info(f"[{self.name}] Starting scrape...")
        try:
            results = self.scrape()
            logger.info(f"[{self.name}] Completed. {len(results)} records collected.")
            return results
        except Exception as e:
            logger.error(f"[{self.name}] Scrape failed: {e}", exc_info=True)
            return self.results  # return partial results
