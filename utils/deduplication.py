"""Deduplicate and merge broker records from multiple sources.

Uses fuzzy name matching to identify the same person across sources,
then merges their records to create the most complete contact profile.
"""

from __future__ import annotations

import logging
from collections import defaultdict

from rapidfuzz import fuzz

from utils.normalizer import normalize_record

logger = logging.getLogger(__name__)

# Minimum fuzzy match score to consider two names as the same person
NAME_MATCH_THRESHOLD = 88


def _name_key(record: dict) -> str:
    """Create a normalized name key for grouping."""
    first = record.get("first_name", "").strip().lower()
    last = record.get("last_name", "").strip().lower()
    return f"{first} {last}"


def _records_match(a: dict, b: dict) -> bool:
    """Check if two records likely refer to the same person."""
    name_a = _name_key(a)
    name_b = _name_key(b)
    source_a = a.get("source", "")
    source_b = b.get("source", "")
    same_source = source_a == source_b

    # Same license number = definitely same person
    lic_a = a.get("license_number", "").strip()
    lic_b = b.get("license_number", "").strip()
    if lic_a and lic_b:
        if lic_a == lic_b:
            return True
        # Different license numbers = different people, even with same name
        return False

    # Exact full name match (first + last)
    if name_a == name_b and name_a and len(name_a) > 3:
        # For same source, require exact match only (no fuzzy)
        return True

    # Fuzzy name match - only across different sources
    if not same_source:
        score = fuzz.ratio(name_a, name_b)
        if score >= NAME_MATCH_THRESHOLD:
            return True

    return False


def _merge_records(records: list[dict]) -> dict:
    """Merge multiple records for the same person into one, preferring non-empty values."""
    if len(records) == 1:
        return records[0]

    merged = {}
    # Priority order for source data: brokerage websites > thebrokerlist > dbpr
    source_priority = {"dbpr": 0, "thebrokerlist": 1}  # anything else (brokerage) = 2

    # Sort by source priority (highest priority last so it overwrites)
    records_sorted = sorted(
        records,
        key=lambda r: source_priority.get(r.get("source", ""), 2),
    )

    # Merge fields - prefer non-empty values from higher-priority sources
    fields = [
        "first_name", "last_name", "email", "phone", "office_phone",
        "brokerage", "license_number", "city", "state",
    ]
    for field in fields:
        for r in reversed(records_sorted):
            val = r.get(field, "").strip()
            if val:
                merged[field] = val
                break
        if field not in merged:
            merged[field] = ""

    # Combine sources
    sources = sorted(set(r.get("source", "") for r in records if r.get("source")))
    merged["source"] = ", ".join(sources)

    return merged


def deduplicate_and_merge(all_records: list[dict]) -> list[dict]:
    """Deduplicate records across all sources and merge contact info.

    Algorithm:
    1. Normalize all records
    2. Group by exact last name (fast pre-filter)
    3. Within each last-name group, fuzzy match to find duplicates
    4. Merge matched records
    """
    logger.info(f"Deduplicating {len(all_records)} total records...")

    # Normalize all records first
    all_records = [normalize_record(r) for r in all_records]

    # Group by last name for efficient matching
    by_last = defaultdict(list)
    for r in all_records:
        last = r.get("last_name", "").strip().lower()
        if last:
            by_last[last].append(r)
        else:
            by_last["__no_last__"].append(r)

    merged_results = []

    for last_name, group in by_last.items():
        if len(group) == 1:
            merged_results.append(group[0])
            continue

        # Find clusters of matching records within this last-name group
        clusters: list[list[dict]] = []
        used = [False] * len(group)

        for i in range(len(group)):
            if used[i]:
                continue
            cluster = [group[i]]
            used[i] = True

            for j in range(i + 1, len(group)):
                if used[j]:
                    continue
                if _records_match(group[i], group[j]):
                    cluster.append(group[j])
                    used[j] = True

            clusters.append(cluster)

        for cluster in clusters:
            merged_results.append(_merge_records(cluster))

    logger.info(
        f"Deduplication complete: {len(all_records)} -> {len(merged_results)} unique brokers"
    )
    return merged_results
