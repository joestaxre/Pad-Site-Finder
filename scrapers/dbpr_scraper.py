"""Scraper for Florida DBPR (Dept of Business & Professional Regulation) public CSV extracts.

The DBPR publishes weekly CSV extracts of all licensed real estate professionals.
We use the single-file broker extract (REALESTATE2501LICENSE_1.csv) which contains
all brokers and sales associates with occupation code 2501.

Single file columns (0-indexed, no header row, quote-comma delimited):
  0: occupation       "2501 Real Estate Broker or Sales"
  1: licensee_name    "LAST, FIRST MIDDLE"
  2: dba_name         (often blank)
  3: rank             "BK Broker" or "SL Sales Associate"
  4: address1
  5: address2
  6: address3
  7: city
  8: state
  9: zip_code
  10: county
  11: license_number   numeric (e.g. "468849")
  12: status           "Current" / "Invol Inactive"
  13: active_status    "Active" / "Inactive"
  14: orig_date        "09-NOV-99"
  15: status_date      "24-JAN-08"
  16: exp_date         "30-SEP-27"
  17: full_license_id  "BK468849"
  18: managing_broker
  19: employer_name
  20: employer_license
"""

from __future__ import annotations

import csv
import io
import logging

from scrapers.base_scraper import BaseScraper
import config

logger = logging.getLogger(__name__)

# Column indices for the single-file extract (REALESTATE2501LICENSE_1.csv)
COL_OCCUPATION = 0
COL_NAME = 1
COL_DBA = 2
COL_RANK = 3
COL_ADDRESS1 = 4
COL_ADDRESS2 = 5
COL_ADDRESS3 = 6
COL_CITY = 7
COL_STATE = 8
COL_ZIP = 9
COL_COUNTY = 10
COL_LICENSE_NUM = 11
COL_STATUS = 12
COL_ACTIVE_STATUS = 13
COL_ORIG_DATE = 14
COL_STATUS_DATE = 15
COL_EXP_DATE = 16
COL_FULL_LICENSE_ID = 17
COL_MANAGING_BROKER = 18
COL_EMPLOYER = 19
COL_EMPLOYER_LICENSE = 20

# Column indices for regional files (RE_rgn*.csv) which have board_code as first column
RGN_COL_RANK = 4
RGN_COL_NAME = 2
RGN_COL_CITY = 8
RGN_COL_STATE = 9
RGN_COL_STATUS = 14
RGN_COL_ACTIVE_STATUS = 15
RGN_COL_FULL_LICENSE_ID = 19
RGN_COL_EMPLOYER = 21


class DBPRScraper(BaseScraper):
    """Download and parse DBPR CSV extracts to get licensed FL brokers."""

    def __init__(self):
        super().__init__(name="dbpr", rate_limit=1.0)

    def _parse_name(self, raw_name: str) -> tuple:
        """Parse 'LAST, FIRST MIDDLE' into (first_name, last_name)."""
        raw_name = raw_name.strip()
        if "," in raw_name:
            parts = raw_name.split(",", 1)
            last_name = parts[0].strip().title()
            first_parts = parts[1].strip().split()
            first_name = first_parts[0].title() if first_parts else ""
        else:
            parts = raw_name.split()
            if len(parts) >= 2:
                first_name = parts[0].title()
                last_name = parts[-1].title()
            elif parts:
                first_name = parts[0].title()
                last_name = ""
            else:
                first_name = ""
                last_name = ""
        return first_name, last_name

    def _parse_csv_content(self, content: str, use_regional_layout: bool = False) -> list:
        """Parse CSV content and extract active broker records."""
        # Clean content
        content = content.replace("\x00", "")

        records = []
        reader = csv.reader(io.StringIO(content))

        if use_regional_layout:
            col_rank = RGN_COL_RANK
            col_name = RGN_COL_NAME
            col_city = RGN_COL_CITY
            col_state = RGN_COL_STATE
            col_status = RGN_COL_STATUS
            col_active = RGN_COL_ACTIVE_STATUS
            col_license = RGN_COL_FULL_LICENSE_ID
            col_employer = RGN_COL_EMPLOYER
            min_cols = 22
        else:
            col_rank = COL_RANK
            col_name = COL_NAME
            col_city = COL_CITY
            col_state = COL_STATE
            col_status = COL_STATUS
            col_active = COL_ACTIVE_STATUS
            col_license = COL_FULL_LICENSE_ID
            col_employer = COL_EMPLOYER
            min_cols = 19

        for row in reader:
            try:
                if len(row) < min_cols:
                    continue

                rank = row[col_rank].strip()
                if not rank.startswith("BK"):
                    continue

                status = row[col_status].strip()
                active = row[col_active].strip()
                if status != "Current" or active != "Active":
                    continue

                first_name, last_name = self._parse_name(row[col_name])
                employer = row[col_employer].strip() if len(row) > col_employer else ""

                record = {
                    "first_name": first_name,
                    "last_name": last_name,
                    "email": "",
                    "phone": "",
                    "office_phone": "",
                    "brokerage": employer.title() if employer else "",
                    "license_number": row[col_license].strip(),
                    "city": row[col_city].strip().title(),
                    "state": row[col_state].strip(),
                    "source": "dbpr",
                }
                records.append(record)
            except (IndexError, ValueError) as e:
                logger.debug(f"[dbpr] Skipping malformed row: {e}")
                continue

        return records

    def _download_single_file(self) -> list:
        """Download the single all-brokers file."""
        url = config.DBPR_BASE_URL + config.DBPR_SINGLE_FILE
        logger.info(f"[dbpr] Downloading single broker file: {config.DBPR_SINGLE_FILE}")
        response = self.fetch(url)
        if not response:
            return []

        content = response.content.decode("utf-8", errors="replace")

        # Verify it's actually CSV (not an HTML error page)
        if content.strip().startswith("<!DOCTYPE") or content.strip().startswith("<html"):
            logger.warning(f"[dbpr] Single file returned HTML instead of CSV, will try regional files")
            return []

        return self._parse_csv_content(content, use_regional_layout=False)

    def _download_regional_files(self) -> list:
        """Download all regional CSV files as fallback."""
        all_records = []

        for i, filename in enumerate(config.DBPR_REGION_FILES):
            logger.info(
                f"[dbpr] Downloading region {i + 1}/{len(config.DBPR_REGION_FILES)}: {filename}"
            )
            url = config.DBPR_BASE_URL + filename
            response = self.fetch(url)
            if not response:
                continue

            content = response.content.decode("utf-8", errors="replace")
            if content.strip().startswith("<!DOCTYPE") or content.strip().startswith("<html"):
                logger.warning(f"[dbpr] {filename}: got HTML instead of CSV, skipping")
                continue

            records = self._parse_csv_content(content, use_regional_layout=True)
            all_records.extend(records)
            logger.info(f"[dbpr] {filename}: {len(records)} active brokers found")

        return all_records

    def scrape(self) -> list:
        """Download DBPR data and collect active broker records.

        Tries single file first, falls back to regional files.
        """
        # Try the single-file download first (faster, cleaner)
        records = self._download_single_file()

        # Fallback to regional files if single file failed
        if not records:
            logger.info("[dbpr] Falling back to regional file downloads...")
            records = self._download_regional_files()

        # Deduplicate by license number
        seen_licenses = set()
        unique = []
        for r in records:
            lid = r["license_number"]
            if lid and lid not in seen_licenses:
                seen_licenses.add(lid)
                unique.append(r)

        self.results = unique
        return self.results
