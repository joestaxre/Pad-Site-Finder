"""Scraper for TheBrokerList.com Florida commercial real estate broker directory."""

from __future__ import annotations

import logging
import re

from bs4 import BeautifulSoup

from scrapers.base_scraper import BaseScraper
import config

logger = logging.getLogger(__name__)


class BrokerListScraper(BaseScraper):
    """Scrape broker profiles from TheBrokerList.com."""

    def __init__(self):
        super().__init__(name="thebrokerlist", rate_limit=config.RATE_LIMIT_BROKERLIST)

    def _get_profile_urls(self) -> list[str]:
        """Get all broker profile URLs from the Florida directory page."""
        response = self.fetch(config.BROKERLIST_FL_URL)
        if not response:
            return []

        soup = BeautifulSoup(response.text, "lxml")
        profile_urls = []

        # Broker names are in <h4><a href="/broker-name">Name</a></h4>
        for h4 in soup.find_all("h4"):
            link = h4.find("a", href=True)
            if link:
                href = link["href"]
                # Skip non-profile links (like category/city links)
                if href.startswith("/directory") or href.startswith("/business"):
                    continue
                if href.startswith("/"):
                    full_url = config.BROKERLIST_BASE_URL + href
                    profile_urls.append(full_url)

        logger.info(f"[thebrokerlist] Found {len(profile_urls)} broker profiles")
        return profile_urls

    def _scrape_profile(self, url: str) -> dict | None:
        """Scrape an individual broker profile page for contact info."""
        response = self.fetch(url)
        if not response:
            return None

        soup = BeautifulSoup(response.text, "lxml")
        text = soup.get_text(separator="\n")

        # Extract name from page title or first h1/h2
        name = ""
        title_tag = soup.find("h1") or soup.find("h2")
        if title_tag:
            name = title_tag.get_text(strip=True)

        first_name, last_name = "", ""
        if name:
            # Remove credentials like "MBA, CPME" etc
            name_clean = re.split(r",\s*[A-Z]{2,}", name)[0].strip()
            parts = name_clean.split()
            if len(parts) >= 2:
                first_name = parts[0].strip()
                last_name = parts[-1].strip()
            elif parts:
                first_name = parts[0].strip()

        # Extract email - look for email pattern in page text
        email = ""
        email_match = re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", text)
        if email_match:
            email = email_match.group(0).lower()

        # Extract phone - look for phone patterns
        phone = ""
        office_phone = ""
        phone_patterns = re.findall(
            r"(?:Office|Phone|Cell|Mobile|Direct)?[:\s]*\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}",
            text,
            re.IGNORECASE,
        )
        for p in phone_patterns:
            digits = re.sub(r"\D", "", p)
            if len(digits) == 10 or (len(digits) == 11 and digits.startswith("1")):
                formatted = f"({digits[-10:-7]}) {digits[-7:-4]}-{digits[-4:]}"
                if re.search(r"office", p, re.IGNORECASE):
                    if not office_phone:
                        office_phone = formatted
                else:
                    if not phone:
                        phone = formatted

        # If we only found one number and couldn't classify it, put it in phone
        if not phone and office_phone:
            phone = office_phone
            office_phone = ""

        # Extract company - look for business links or company mentions
        brokerage = ""
        biz_link = soup.find("a", href=re.compile(r"/business/"))
        if biz_link:
            brokerage = biz_link.get_text(strip=True)

        if not first_name and not last_name:
            return None

        return {
            "first_name": first_name,
            "last_name": last_name,
            "email": email,
            "phone": phone,
            "office_phone": office_phone,
            "brokerage": brokerage,
            "license_number": "",
            "city": "",
            "state": "FL",
            "source": "thebrokerlist",
        }

    def scrape(self) -> list[dict]:
        """Scrape all FL broker profiles from TheBrokerList."""
        profile_urls = self._get_profile_urls()
        if not profile_urls:
            logger.warning("[thebrokerlist] No profile URLs found")
            return []

        for i, url in enumerate(profile_urls):
            if (i + 1) % 25 == 0 or i == 0:
                logger.info(
                    f"[thebrokerlist] Scraping profile {i + 1}/{len(profile_urls)}"
                )
            record = self._scrape_profile(url)
            if record:
                self.add_result(record)

        return self.results
