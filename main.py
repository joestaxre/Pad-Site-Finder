#!/usr/bin/env python3
"""
FL CRE Broker Contact Scraper
==============================
Scrapes commercial real estate broker contact information from multiple sources
in Florida and outputs a consolidated, deduplicated CSV.

Sources:
  - Florida DBPR public license records (CSV extracts)
  - TheBrokerList.com directory
  - Individual brokerage firm websites (CBRE, Marcus & Millichap, etc.)

Usage:
  python main.py                          # Run all scrapers
  python main.py --sources dbpr           # Run only DBPR
  python main.py --sources dbpr brokerlist # Run DBPR + TheBrokerList
  python main.py --sources brokerages     # Run only brokerage websites
  python main.py --brokerages marcus cbre # Run specific brokerages
  python main.py --output my_output.csv   # Custom output file
  python main.py --no-dedup               # Skip deduplication
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import time

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config
from scrapers.dbpr_scraper import DBPRScraper
from scrapers.brokerlist_scraper import BrokerListScraper
from scrapers.brokerage_scrapers import BrokerageScraperManager
from utils.deduplication import deduplicate_and_merge
from utils.csv_writer import write_csv, write_partial


def setup_logging(verbose: bool = False):
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%H:%M:%S",
    )


def run_dbpr() -> list[dict]:
    """Run the DBPR scraper."""
    scraper = DBPRScraper()
    return scraper.run()


def run_brokerlist() -> list[dict]:
    """Run TheBrokerList scraper."""
    scraper = BrokerListScraper()
    return scraper.run()


def run_brokerages(keys: list[str] | None = None) -> list[dict]:
    """Run brokerage website scrapers."""
    manager = BrokerageScraperManager()
    return manager.run(scraper_keys=keys)


def main():
    parser = argparse.ArgumentParser(
        description="Scrape FL commercial real estate broker contacts",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--sources",
        nargs="+",
        choices=["dbpr", "brokerlist", "brokerages", "all"],
        default=["all"],
        help="Which sources to scrape (default: all)",
    )
    parser.add_argument(
        "--brokerages",
        nargs="+",
        choices=["marcus", "cbre", "cushman", "colliers", "lee", "svn", "newmark", "franklin"],
        default=None,
        help="Specific brokerage firms to scrape (default: all)",
    )
    parser.add_argument(
        "--output", "-o",
        default=None,
        help=f"Output CSV file path (default: {config.DEFAULT_OUTPUT_FILE})",
    )
    parser.add_argument(
        "--no-dedup",
        action="store_true",
        help="Skip deduplication (keep all records as-is)",
    )
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Enable debug logging",
    )

    args = parser.parse_args()
    setup_logging(args.verbose)

    logger = logging.getLogger(__name__)
    logger.info("=" * 60)
    logger.info("FL CRE Broker Contact Scraper")
    logger.info("=" * 60)

    sources = args.sources
    if "all" in sources:
        sources = ["dbpr", "brokerlist", "brokerages"]

    all_records: list[dict] = []
    start_time = time.time()

    # --- DBPR ---
    if "dbpr" in sources:
        logger.info("-" * 40)
        logger.info("Source 1: Florida DBPR Public Records")
        logger.info("-" * 40)
        records = run_dbpr()
        all_records.extend(records)
        logger.info(f"DBPR: {len(records)} active brokers")
        # Save partial results
        if records:
            write_partial(all_records)

    # --- TheBrokerList ---
    if "brokerlist" in sources:
        logger.info("-" * 40)
        logger.info("Source 2: TheBrokerList.com")
        logger.info("-" * 40)
        records = run_brokerlist()
        all_records.extend(records)
        logger.info(f"TheBrokerList: {len(records)} brokers")
        if records:
            write_partial(all_records)

    # --- Brokerage Websites ---
    if "brokerages" in sources:
        logger.info("-" * 40)
        logger.info("Source 3: Brokerage Websites")
        logger.info("-" * 40)
        records = run_brokerages(keys=args.brokerages)
        all_records.extend(records)
        logger.info(f"Brokerages: {len(records)} brokers")
        if records:
            write_partial(all_records)

    # --- Dedup & Merge ---
    if not args.no_dedup and len(all_records) > 0:
        logger.info("-" * 40)
        logger.info("Deduplicating and merging records...")
        logger.info("-" * 40)
        final_records = deduplicate_and_merge(all_records)
    else:
        final_records = all_records

    # --- Output ---
    if final_records:
        output_path = write_csv(final_records, args.output)
        elapsed = time.time() - start_time

        logger.info("=" * 60)
        logger.info("COMPLETE")
        logger.info(f"  Total records: {len(final_records)}")
        logger.info(f"  Output file:   {output_path}")
        logger.info(f"  Time elapsed:  {elapsed:.1f}s")
        logger.info("=" * 60)
    else:
        logger.warning("No records collected from any source.")

    return final_records


if __name__ == "__main__":
    main()
