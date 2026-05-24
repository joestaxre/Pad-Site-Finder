"""Main enrichment engine — reads contacts from DB, finds emails, updates DB.

Orchestrates domain mapping → email permutation → SMTP verification → DB update.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from datetime import datetime

import database
from enrichment.domain_mapper import get_domain_for_brokerage, KNOWN_DOMAINS
from enrichment.email_permutator import generate_top_patterns
from enrichment.email_verifier import (
    find_valid_email,
    has_valid_mx,
    get_mx_records,
    clear_caches,
    VerifyResult,
)

logger = logging.getLogger(__name__)


@dataclass
class EnrichmentStats:
    """Track enrichment progress and results."""
    total_to_process: int = 0
    processed: int = 0
    emails_found: int = 0
    catchall_found: int = 0
    domains_checked: int = 0
    domains_with_mx: int = 0
    domains_catchall: int = 0
    domains_no_mx: int = 0
    errors: int = 0
    skipped_no_domain: int = 0
    start_time: float = 0.0
    status: str = "idle"  # idle, running, paused, completed, error
    current_contact: str = ""
    current_domain: str = ""

    @property
    def elapsed_seconds(self) -> float:
        if self.start_time:
            return time.time() - self.start_time
        return 0

    @property
    def rate_per_minute(self) -> float:
        elapsed = self.elapsed_seconds
        if elapsed > 0 and self.processed > 0:
            return self.processed / elapsed * 60
        return 0

    @property
    def estimated_remaining_minutes(self) -> float:
        rate = self.rate_per_minute
        if rate > 0:
            remaining = self.total_to_process - self.processed
            return remaining / rate
        return 0

    def to_dict(self) -> dict:
        return {
            "total_to_process": self.total_to_process,
            "processed": self.processed,
            "emails_found": self.emails_found,
            "catchall_found": self.catchall_found,
            "domains_checked": self.domains_checked,
            "domains_with_mx": self.domains_with_mx,
            "domains_catchall": self.domains_catchall,
            "domains_no_mx": self.domains_no_mx,
            "errors": self.errors,
            "skipped_no_domain": self.skipped_no_domain,
            "elapsed_seconds": round(self.elapsed_seconds, 1),
            "rate_per_minute": round(self.rate_per_minute, 1),
            "estimated_remaining_minutes": round(self.estimated_remaining_minutes, 1),
            "status": self.status,
            "current_contact": self.current_contact,
            "current_domain": self.current_domain,
            "pct_complete": round(self.processed / self.total_to_process * 100, 1) if self.total_to_process else 0,
        }


def _guess_domain_from_name(brokerage_name: str) -> str | None:
    """Try to guess a domain from a brokerage name.

    e.g. 'Gn Enterprises Llc' → try gnenterprises.com
    """
    name = brokerage_name.lower().strip()
    # Remove common suffixes
    for suffix in [
        " llc", " inc", " corp", " co", " pllc", " lc", " l.l.c.",
        " of florida", " florida", " south", " north", " east", " west",
        ", llc", ", inc", ", corp", " realty", " real estate", " group",
        " commercial", " properties", " company", " services", " advisors",
        " partners", " associates",
    ]:
        if name.endswith(suffix):
            name = name[: -len(suffix)].strip()

    # Remove pipe-delimited location tags
    if " | " in name:
        name = name.split(" | ")[0].strip()

    # Remove special chars
    name = re.sub(r"[^a-z0-9\s]", "", name).strip()

    if not name or len(name) < 2:
        return None

    # Generate possible domains
    parts = name.split()
    candidates = []

    # company.com (all parts joined)
    joined = "".join(parts)
    if len(joined) >= 3:
        candidates.append(f"{joined}.com")

    # company-name.com (hyphenated)
    if len(parts) > 1:
        candidates.append(f"{'-'.join(parts)}.com")

    # Try each candidate - only return if it has MX records
    for domain in candidates:
        if has_valid_mx(domain):
            return domain

    return None


# Module-level stats for tracking from the UI
enrichment_stats = EnrichmentStats()
_stop_requested = False


def stop_enrichment():
    """Request the enrichment to stop."""
    global _stop_requested
    _stop_requested = True


def run_enrichment(
    batch_size: int = 0,
    brokerages_only: list[str] | None = None,
    skip_catchall: bool = False,
    guess_domains: bool = True,
) -> EnrichmentStats:
    """Run the enrichment process.

    Args:
        batch_size: Max number of contacts to process (0 = all).
        brokerages_only: Only process contacts from these brokerages.
        skip_catchall: If True, skip catch-all domains (less false positives).
        guess_domains: If True, try to guess domains for unknown brokerages.

    Returns:
        EnrichmentStats with results.
    """
    global enrichment_stats, _stop_requested
    _stop_requested = False

    stats = EnrichmentStats()
    enrichment_stats = stats
    stats.status = "running"
    stats.start_time = time.time()

    clear_caches()
    conn = database.get_db()

    try:
        # Get contacts that need email enrichment
        query = """
            SELECT id, first_name, last_name, brokerage, city
            FROM contacts
            WHERE (email = '' OR email IS NULL)
            AND brokerage != ''
            AND first_name != ''
            AND last_name != ''
        """
        params = []

        if brokerages_only:
            placeholders = ",".join(["?"] * len(brokerages_only))
            query += f" AND brokerage IN ({placeholders})"
            params.extend(brokerages_only)

        query += " ORDER BY brokerage, last_name"

        if batch_size > 0:
            query += f" LIMIT {batch_size}"

        rows = conn.execute(query, params).fetchall()
        stats.total_to_process = len(rows)

        logger.info(f"Enrichment: {stats.total_to_process} contacts to process")

        # Track domains we've already checked/resolved
        domain_cache: dict[str, str | None] = {}  # brokerage → domain or None

        for row in rows:
            if _stop_requested:
                stats.status = "paused"
                logger.info("Enrichment stopped by user")
                break

            contact_id = row["id"]
            first = row["first_name"]
            last = row["last_name"]
            brokerage = row["brokerage"]

            stats.current_contact = f"{first} {last}"

            # Get domain for this brokerage (cached)
            if brokerage not in domain_cache:
                domain = get_domain_for_brokerage(brokerage)

                if not domain and guess_domains:
                    domain = _guess_domain_from_name(brokerage)

                domain_cache[brokerage] = domain
                stats.domains_checked += 1

                if domain:
                    stats.domains_with_mx += 1
                    stats.current_domain = domain
                    logger.debug(f"Mapped '{brokerage}' → {domain}")
                else:
                    stats.domains_no_mx += 1
                    logger.debug(f"No domain for '{brokerage}'")

            domain = domain_cache[brokerage]

            if not domain:
                stats.skipped_no_domain += 1
                stats.processed += 1
                continue

            stats.current_domain = domain

            # Find valid email for this contact
            try:
                result = find_valid_email(first, last, domain)

                if result and result.is_valid:
                    if result.is_catchall:
                        stats.catchall_found += 1
                        stats.domains_catchall += 1

                        if skip_catchall:
                            stats.processed += 1
                            continue

                    # Update the database
                    note_parts = []
                    if result.is_catchall:
                        note_parts.append("email:catchall-domain")
                    note_parts.append(f"email:verified-{datetime.now().strftime('%Y%m%d')}")

                    conn.execute(
                        """UPDATE contacts
                        SET email = ?, notes = CASE
                            WHEN notes = '' THEN ?
                            ELSE notes || '; ' || ?
                        END,
                        updated_at = ?
                        WHERE id = ?""",
                        (
                            result.email,
                            "; ".join(note_parts),
                            "; ".join(note_parts),
                            datetime.now().isoformat(),
                            contact_id,
                        ),
                    )
                    stats.emails_found += 1
                    logger.info(f"Found email: {first} {last} → {result.email}"
                                f"{' (catch-all)' if result.is_catchall else ''}")

            except Exception as e:
                stats.errors += 1
                logger.warning(f"Error enriching {first} {last}: {e}")

            stats.processed += 1

            # Commit every 50 records
            if stats.processed % 50 == 0:
                conn.commit()
                logger.info(
                    f"Progress: {stats.processed}/{stats.total_to_process} "
                    f"({stats.emails_found} emails found, "
                    f"{stats.rate_per_minute:.0f}/min)"
                )

        conn.commit()

        if stats.status != "paused":
            stats.status = "completed"

        logger.info(
            f"Enrichment {'completed' if stats.status == 'completed' else 'paused'}: "
            f"{stats.processed} processed, {stats.emails_found} emails found "
            f"({stats.catchall_found} catch-all), {stats.errors} errors"
        )

    except Exception as e:
        stats.status = "error"
        stats.current_contact = f"Error: {str(e)[:100]}"
        logger.error(f"Enrichment error: {e}")
        raise
    finally:
        conn.close()

    return stats


def get_enrichment_status() -> dict:
    """Get the current enrichment status as a dict for the API."""
    return enrichment_stats.to_dict()
