"""CSV output writer for broker records."""

from __future__ import annotations

import csv
import logging
import os

import config

logger = logging.getLogger(__name__)


def write_csv(records: list[dict], output_path: str | None = None) -> str:
    """Write broker records to a CSV file.

    Args:
        records: List of broker record dicts.
        output_path: Output file path. Defaults to config.DEFAULT_OUTPUT_FILE.

    Returns:
        Path to the written CSV file.
    """
    if output_path is None:
        output_path = config.DEFAULT_OUTPUT_FILE

    os.makedirs(os.path.dirname(output_path), exist_ok=True)

    # Sort by last name, then first name
    records_sorted = sorted(
        records,
        key=lambda r: (r.get("last_name", "").lower(), r.get("first_name", "").lower()),
    )

    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=config.OUTPUT_COLUMNS,
            extrasaction="ignore",
        )
        writer.writeheader()
        writer.writerows(records_sorted)

    logger.info(f"Wrote {len(records_sorted)} records to {output_path}")
    return output_path


def write_partial(records: list[dict], output_path: str | None = None) -> str:
    """Write partial results (for incremental saving during long scrapes)."""
    if output_path is None:
        base, ext = os.path.splitext(config.DEFAULT_OUTPUT_FILE)
        output_path = f"{base}_partial{ext}"
    return write_csv(records, output_path)
