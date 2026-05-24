"""Scrapers for individual CRE brokerage firm websites.

Most major brokerage sites (CBRE, JLL, Cushman, Marcus & Millichap, etc.) are
JavaScript-rendered SPAs. This module uses Selenium to scrape them.

Each brokerage gets its own scraper method since their page structures differ.
New brokerages can be added by implementing a new _scrape_<key>() method.
"""

from __future__ import annotations

import logging
import re
import time

from bs4 import BeautifulSoup
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, WebDriverException

import config

logger = logging.getLogger(__name__)

# Florida office locations / market names used by various brokerages
FL_MARKETS = [
    "Miami", "Fort Lauderdale", "West Palm Beach", "Boca Raton",
    "Orlando", "Tampa", "St. Petersburg", "Jacksonville",
    "Fort Myers", "Naples", "Sarasota", "Tallahassee",
]


def _init_driver() -> webdriver.Chrome:
    """Create a headless Chrome driver."""
    options = Options()
    options.add_argument("--headless=new")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--disable-gpu")
    options.add_argument("--window-size=1920,1080")
    options.add_argument(
        f"--user-agent={config.USER_AGENTS[0]}"
    )
    # Selenium 4.10+ auto-manages chromedriver
    driver = webdriver.Chrome(options=options)
    driver.set_page_load_timeout(60)
    return driver


def _extract_phones(text: str) -> tuple[str, str]:
    """Extract phone numbers from text. Returns (direct_phone, office_phone)."""
    phone = ""
    office_phone = ""
    patterns = re.findall(
        r"(?:Office|Phone|Cell|Mobile|Direct|Tel|Fax)?[:\s]*[\+]?1?[\s.-]?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}",
        text,
        re.IGNORECASE,
    )
    for p in patterns:
        if re.search(r"fax", p, re.IGNORECASE):
            continue
        digits = re.sub(r"\D", "", p)
        if len(digits) == 11 and digits.startswith("1"):
            digits = digits[1:]
        if len(digits) != 10:
            continue
        formatted = f"({digits[:3]}) {digits[3:6]}-{digits[6:]}"
        if re.search(r"office|tel", p, re.IGNORECASE):
            if not office_phone:
                office_phone = formatted
        elif re.search(r"direct|cell|mobile", p, re.IGNORECASE):
            if not phone:
                phone = formatted
        else:
            if not phone:
                phone = formatted
            elif not office_phone:
                office_phone = formatted
    return phone, office_phone


def _extract_email(text: str) -> str:
    """Extract first email from text."""
    match = re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", text)
    return match.group(0).lower() if match else ""


class BrokerageScraperManager:
    """Manages scraping across multiple brokerage websites."""

    def __init__(self):
        self.results: list[dict] = []
        self.driver = None

    def _get_driver(self) -> webdriver.Chrome:
        if self.driver is None:
            self.driver = _init_driver()
        return self.driver

    def _close_driver(self):
        if self.driver:
            try:
                self.driver.quit()
            except Exception:
                pass
            self.driver = None

    def run(self, scraper_keys: list[str] | None = None) -> list[dict]:
        """Run selected brokerage scrapers. If keys is None, run all."""
        available = {
            "marcus": ("Marcus & Millichap", self._scrape_marcus),
            "cbre": ("CBRE", self._scrape_cbre),
            "cushman": ("Cushman & Wakefield", self._scrape_cushman),
            "colliers": ("Colliers", self._scrape_colliers),
            "lee": ("Lee & Associates", self._scrape_lee),
            "svn": ("SVN", self._scrape_svn),
            "newmark": ("Newmark", self._scrape_newmark),
            "franklin": ("Franklin Street", self._scrape_franklin),
        }

        if scraper_keys is None:
            scraper_keys = list(available.keys())

        for key in scraper_keys:
            if key not in available:
                logger.warning(f"Unknown brokerage scraper key: {key}")
                continue
            name, method = available[key]
            logger.info(f"[brokerage] Starting scrape: {name}")
            try:
                records = method()
                self.results.extend(records)
                logger.info(f"[brokerage] {name}: {len(records)} records collected")
            except Exception as e:
                logger.error(f"[brokerage] {name} scrape failed: {e}", exc_info=True)

        self._close_driver()
        return self.results

    # ----------------------------------------------------------------
    # Marcus & Millichap
    # ----------------------------------------------------------------
    def _scrape_marcus(self) -> list[dict]:
        """Scrape Marcus & Millichap Florida advisors."""
        records = []
        driver = self._get_driver()

        try:
            driver.get("https://www.marcusmillichap.com/advisors")
            time.sleep(5)

            # Click the Office filter and select FL offices
            try:
                office_btn = WebDriverWait(driver, 10).until(
                    EC.element_to_be_clickable((By.XPATH, "//button[contains(text(), 'Office')]"))
                )
                office_btn.click()
                time.sleep(2)

                # Look for Florida offices and click them
                fl_offices = driver.find_elements(
                    By.XPATH,
                    "//label[contains(text(), 'Fort Lauderdale') or contains(text(), 'Miami') "
                    "or contains(text(), 'Orlando') or contains(text(), 'Tampa') "
                    "or contains(text(), 'Jacksonville') or contains(text(), 'Palm Beach')]"
                )
                for office in fl_offices:
                    try:
                        office.click()
                        time.sleep(0.5)
                    except Exception:
                        pass

                # Apply / close filter
                time.sleep(3)
            except TimeoutException:
                logger.warning("[marcus] Could not find office filter, trying direct URL")
                driver.get("https://www.marcusmillichap.com/advisors?type=agent&offices=Fort+Lauderdale,Miami,Orlando,Tampa,Jacksonville")
                time.sleep(5)

            # Scroll to load all results
            records = self._scroll_and_extract_cards(
                driver, brokerage="Marcus & Millichap", source="marcusmillichap.com"
            )
        except WebDriverException as e:
            logger.error(f"[marcus] WebDriver error: {e}")

        return records

    # ----------------------------------------------------------------
    # CBRE
    # ----------------------------------------------------------------
    def _scrape_cbre(self) -> list[dict]:
        """Scrape CBRE Florida people."""
        records = []
        driver = self._get_driver()

        for market in ["Miami", "Orlando", "Tampa", "Fort Lauderdale", "Jacksonville"]:
            try:
                url = f"https://www.cbre.com/people?q=&offices={market}-FL&roles=Broker"
                driver.get(url)
                time.sleep(5)

                page_records = self._scroll_and_extract_cards(
                    driver, brokerage="CBRE", source="cbre.com"
                )
                records.extend(page_records)
                logger.info(f"[cbre] {market}: {len(page_records)} records")
            except WebDriverException as e:
                logger.error(f"[cbre] {market} error: {e}")

        return records

    # ----------------------------------------------------------------
    # Cushman & Wakefield
    # ----------------------------------------------------------------
    def _scrape_cushman(self) -> list[dict]:
        """Scrape Cushman & Wakefield Florida people."""
        records = []
        driver = self._get_driver()

        for market in ["Miami", "Orlando", "Tampa", "Fort Lauderdale", "Jacksonville", "West Palm Beach"]:
            try:
                url = f"https://www.cushmanwakefield.com/en/united-states/people?q=&location={market},%20Florida"
                driver.get(url)
                time.sleep(5)

                page_records = self._scroll_and_extract_cards(
                    driver, brokerage="Cushman & Wakefield", source="cushmanwakefield.com"
                )
                records.extend(page_records)
                logger.info(f"[cushman] {market}: {len(page_records)} records")
            except WebDriverException as e:
                logger.error(f"[cushman] {market} error: {e}")

        return records

    # ----------------------------------------------------------------
    # Colliers
    # ----------------------------------------------------------------
    def _scrape_colliers(self) -> list[dict]:
        """Scrape Colliers Florida experts."""
        records = []
        driver = self._get_driver()

        try:
            driver.get("https://www.colliers.com/en-us/experts?query=&market=South%20Florida,Tampa%20Bay,Orlando,Jacksonville")
            time.sleep(5)
            records = self._scroll_and_extract_cards(
                driver, brokerage="Colliers", source="colliers.com"
            )
        except WebDriverException as e:
            logger.error(f"[colliers] error: {e}")

        return records

    # ----------------------------------------------------------------
    # Lee & Associates
    # ----------------------------------------------------------------
    def _scrape_lee(self) -> list[dict]:
        """Scrape Lee & Associates Florida brokers."""
        records = []
        driver = self._get_driver()

        for market in ["Central Florida", "South Florida"]:
            try:
                url = f"https://www.lee-associates.com/people/?keyword=&office={market.replace(' ', '+')}"
                driver.get(url)
                time.sleep(5)

                page_records = self._scroll_and_extract_cards(
                    driver, brokerage="Lee & Associates", source="lee-associates.com"
                )
                records.extend(page_records)
                logger.info(f"[lee] {market}: {len(page_records)} records")
            except WebDriverException as e:
                logger.error(f"[lee] {market} error: {e}")

        return records

    # ----------------------------------------------------------------
    # SVN
    # ----------------------------------------------------------------
    def _scrape_svn(self) -> list[dict]:
        """Scrape SVN Florida advisors."""
        records = []
        driver = self._get_driver()

        try:
            driver.get("https://svn.com/people/?state=FL")
            time.sleep(5)
            records = self._scroll_and_extract_cards(
                driver, brokerage="SVN", source="svn.com"
            )
        except WebDriverException as e:
            logger.error(f"[svn] error: {e}")

        return records

    # ----------------------------------------------------------------
    # Newmark
    # ----------------------------------------------------------------
    def _scrape_newmark(self) -> list[dict]:
        """Scrape Newmark Florida professionals."""
        records = []
        driver = self._get_driver()

        for market in ["Miami", "Orlando", "Tampa", "Fort Lauderdale", "Jacksonville"]:
            try:
                url = f"https://www.nmrk.com/professionals?location={market}"
                driver.get(url)
                time.sleep(5)

                page_records = self._scroll_and_extract_cards(
                    driver, brokerage="Newmark", source="nmrk.com"
                )
                records.extend(page_records)
                logger.info(f"[newmark] {market}: {len(page_records)} records")
            except WebDriverException as e:
                logger.error(f"[newmark] {market} error: {e}")

        return records

    # ----------------------------------------------------------------
    # Franklin Street
    # ----------------------------------------------------------------
    def _scrape_franklin(self) -> list[dict]:
        """Scrape Franklin Street team page (FL-based firm)."""
        records = []
        driver = self._get_driver()

        try:
            driver.get("https://franklinst.com/team/")
            time.sleep(5)
            records = self._scroll_and_extract_cards(
                driver, brokerage="Franklin Street", source="franklinst.com"
            )
        except WebDriverException as e:
            logger.error(f"[franklin] error: {e}")

        return records

    # ----------------------------------------------------------------
    # Generic card extraction (works across most brokerage sites)
    # ----------------------------------------------------------------
    def _scroll_and_extract_cards(
        self,
        driver: webdriver.Chrome,
        brokerage: str,
        source: str,
        max_scrolls: int = 30,
    ) -> list[dict]:
        """Scroll the page to load all results, then extract person cards.

        This is a generic extractor that looks for common patterns across
        brokerage websites: cards with person names, titles, phone/email.
        """
        # Scroll to load lazy-loaded content
        last_height = driver.execute_script("return document.body.scrollHeight")
        for _ in range(max_scrolls):
            driver.execute_script("window.scrollTo(0, document.body.scrollHeight)")
            time.sleep(2)
            new_height = driver.execute_script("return document.body.scrollHeight")
            if new_height == last_height:
                break
            last_height = new_height

        # Also try clicking "Load More" / "Show More" buttons
        for _ in range(20):
            try:
                load_more = driver.find_element(
                    By.XPATH,
                    "//button[contains(translate(text(), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), 'load more') "
                    "or contains(translate(text(), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), 'show more') "
                    "or contains(translate(text(), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), 'view more')]"
                )
                if load_more.is_displayed():
                    load_more.click()
                    time.sleep(3)
                else:
                    break
            except Exception:
                break

        soup = BeautifulSoup(driver.page_source, "lxml")
        records = []

        # Strategy: find links to individual profile pages that contain person names
        # Most brokerage sites use cards with <a> links containing the person's name
        profile_links = set()

        # Look for links that look like person profile pages
        for a in soup.find_all("a", href=True):
            href = a["href"]
            text = a.get_text(strip=True)

            # Skip empty, navigation, or non-person links
            if not text or len(text) > 60 or len(text) < 3:
                continue
            if any(skip in href.lower() for skip in [
                "linkedin", "twitter", "facebook", "instagram", "mailto:",
                "tel:", "javascript:", "#", "login", "contact-us", "about",
                "services", "properties", "news", "insights", "research",
            ]):
                continue

            # Check if the text looks like a person's name (2-4 words, capitalized)
            words = text.split()
            if 2 <= len(words) <= 5 and all(w[0].isupper() for w in words if w):
                profile_links.add((text, href))

        # Extract from cards directly on the page
        # Common card patterns: div/article with person info
        for name_text, href in profile_links:
            parts = name_text.split()
            first_name = parts[0] if parts else ""
            last_name = parts[-1] if len(parts) > 1 else ""

            # Try to find more info in the card surrounding this link
            card_text = ""
            link_el = soup.find("a", href=href, string=re.compile(re.escape(name_text[:10])))
            if link_el:
                parent = link_el.find_parent(["div", "article", "li", "section"])
                if parent:
                    card_text = parent.get_text(separator=" ", strip=True)

            email = _extract_email(card_text) if card_text else ""
            phone, office_phone = _extract_phones(card_text) if card_text else ("", "")

            # Try to extract city from card text
            city = ""
            for market in FL_MARKETS:
                if market.lower() in card_text.lower():
                    city = market
                    break

            records.append({
                "first_name": first_name,
                "last_name": last_name,
                "email": email,
                "phone": phone,
                "office_phone": office_phone,
                "brokerage": brokerage,
                "license_number": "",
                "city": city,
                "state": "FL",
                "source": source,
            })

        # If no profile links found, try to scrape individual profile pages
        if not records:
            records = self._try_profile_pages(driver, soup, brokerage, source)

        return records

    def _try_profile_pages(
        self,
        driver: webdriver.Chrome,
        soup: BeautifulSoup,
        brokerage: str,
        source: str,
        max_profiles: int = 200,
    ) -> list[dict]:
        """Fallback: visit individual profile pages to get contact details."""
        records = []

        # Collect profile-like links
        profile_urls = []
        base_url = driver.current_url.split("/")[0] + "//" + driver.current_url.split("/")[2]

        for a in soup.find_all("a", href=True):
            href = a["href"]
            text = a.get_text(strip=True)
            if not text or len(text) > 60 or len(text) < 3:
                continue

            # Profile URLs often contain /people/, /team/, /advisors/, /professionals/
            href_lower = href.lower()
            if any(seg in href_lower for seg in ["/people/", "/team/", "/advisors/", "/professionals/", "/agents/", "/experts/"]):
                words = text.split()
                if 2 <= len(words) <= 5:
                    full_url = href if href.startswith("http") else base_url + href
                    profile_urls.append((text, full_url))

        profile_urls = list(set(profile_urls))[:max_profiles]
        logger.info(f"[brokerage] Found {len(profile_urls)} profile URLs to visit")

        for i, (name_text, url) in enumerate(profile_urls):
            if (i + 1) % 20 == 0:
                logger.info(f"[brokerage] Scraping profile {i + 1}/{len(profile_urls)}")

            try:
                driver.get(url)
                time.sleep(config.RATE_LIMIT_BROKERAGE)

                page_text = driver.find_element(By.TAG_NAME, "body").text
                parts = name_text.split()
                first_name = parts[0] if parts else ""
                last_name = parts[-1] if len(parts) > 1 else ""

                email = _extract_email(page_text)
                phone, office_phone = _extract_phones(page_text)

                city = ""
                for market in FL_MARKETS:
                    if market.lower() in page_text.lower():
                        city = market
                        break

                if first_name and last_name:
                    records.append({
                        "first_name": first_name,
                        "last_name": last_name,
                        "email": email,
                        "phone": phone,
                        "office_phone": office_phone,
                        "brokerage": brokerage,
                        "license_number": "",
                        "city": city,
                        "state": "FL",
                        "source": source,
                    })
            except Exception as e:
                logger.debug(f"[brokerage] Profile scrape failed for {url}: {e}")

        return records
