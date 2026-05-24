"""Verify email addresses via DNS MX records and SMTP mailbox checks.

This module verifies emails WITHOUT sending any messages. It:
1. Checks that the domain has valid MX records
2. Connects to the mail server via SMTP
3. Uses RCPT TO to check if the mailbox exists
4. Returns verification result

Note: Some mail servers use "catch-all" configurations where they
accept any address. We detect and flag those cases.
"""

from __future__ import annotations

import asyncio
import dns.resolver
import logging
import smtplib
import socket
import time
from dataclasses import dataclass, field
from typing import Optional

logger = logging.getLogger(__name__)

# Cache MX records and catch-all status per domain
_mx_cache: dict[str, list[str]] = {}
_catchall_cache: dict[str, Optional[bool]] = {}
_domain_fail_cache: set[str] = set()

# Rate limit: max SMTP checks per domain per minute
SMTP_DELAY = 1.5  # seconds between checks to same domain
_last_check_time: dict[str, float] = {}

# SMTP timeout
SMTP_TIMEOUT = 10

# Our "from" address for SMTP MAIL FROM
# Using empty sender (null reverse path) per RFC 5321 for verification
# This avoids SPF rejection issues with strict mail servers
VERIFY_FROM = ""


@dataclass
class VerifyResult:
    """Result of an email verification check."""
    email: str
    is_valid: bool = False
    is_catchall: bool = False
    smtp_code: int = 0
    smtp_message: str = ""
    mx_host: str = ""
    error: str = ""


def get_mx_records(domain: str) -> list[str]:
    """Get MX records for a domain, cached.

    Returns list of MX hostnames sorted by priority.
    """
    if domain in _mx_cache:
        return _mx_cache[domain]

    if domain in _domain_fail_cache:
        return []

    try:
        answers = dns.resolver.resolve(domain, "MX")
        mx_hosts = sorted(
            [(r.preference, str(r.exchange).rstrip(".")) for r in answers],
            key=lambda x: x[0],
        )
        result = [host for _, host in mx_hosts]
        _mx_cache[domain] = result
        return result
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer, dns.resolver.NoNameservers):
        _domain_fail_cache.add(domain)
        return []
    except dns.exception.Timeout:
        logger.debug(f"DNS timeout for {domain}")
        return []
    except Exception as e:
        logger.debug(f"DNS error for {domain}: {e}")
        _domain_fail_cache.add(domain)
        return []


def has_valid_mx(domain: str) -> bool:
    """Check if a domain has valid MX records (i.e., can receive email)."""
    return len(get_mx_records(domain)) > 0


def _rate_limit_domain(domain: str):
    """Enforce rate limiting per domain."""
    now = time.time()
    last = _last_check_time.get(domain, 0)
    wait = SMTP_DELAY - (now - last)
    if wait > 0:
        time.sleep(wait)
    _last_check_time[domain] = time.time()


def _check_catchall(mx_host: str, domain: str) -> bool:
    """Test if a domain is catch-all by trying a random nonexistent address."""
    if domain in _catchall_cache:
        return _catchall_cache[domain]

    fake_email = f"zzznonexistent999test@{domain}"
    try:
        with smtplib.SMTP(mx_host, 25, timeout=SMTP_TIMEOUT) as smtp:
            smtp.ehlo("8palms.com")
            smtp.mail(f"postmaster@{domain}")
            code, _ = smtp.rcpt(fake_email)
            is_catchall = code == 250
            _catchall_cache[domain] = is_catchall
            return is_catchall
    except Exception:
        _catchall_cache[domain] = None  # unknown
        return False


def verify_email(email: str) -> VerifyResult:
    """Verify a single email address via SMTP.

    Steps:
    1. Extract domain, get MX records
    2. Connect to MX server
    3. EHLO → MAIL FROM → RCPT TO
    4. Check response code (250 = exists, 550 = doesn't exist)
    """
    result = VerifyResult(email=email)

    if not email or "@" not in email:
        result.error = "Invalid email format"
        return result

    domain = email.split("@")[1].lower()
    # Use a plausible sender from the same domain to avoid SPF rejection
    mail_from = f"postmaster@{domain}"

    # Check MX records
    mx_hosts = get_mx_records(domain)
    if not mx_hosts:
        result.error = f"No MX records for {domain}"
        return result

    # Rate limit
    _rate_limit_domain(domain)

    # Try each MX host
    for mx_host in mx_hosts[:2]:  # Try top 2 MX hosts
        result.mx_host = mx_host
        try:
            with smtplib.SMTP(mx_host, 25, timeout=SMTP_TIMEOUT) as smtp:
                smtp.ehlo("8palms.com")

                # Some servers require STARTTLS
                try:
                    if smtp.has_extn("STARTTLS"):
                        smtp.starttls()
                        smtp.ehlo("8palms.com")
                except Exception:
                    pass

                smtp.mail(mail_from)
                code, msg = smtp.rcpt(email)
                result.smtp_code = code
                result.smtp_message = msg.decode("utf-8", errors="replace") if isinstance(msg, bytes) else str(msg)

                if code == 250:
                    result.is_valid = True

                    # Check if catch-all
                    if domain not in _catchall_cache:
                        result.is_catchall = _check_catchall(mx_host, domain)
                    else:
                        result.is_catchall = _catchall_cache.get(domain, False) or False

                    return result
                elif code in (550, 551, 552, 553, 554):
                    # Mailbox doesn't exist
                    result.is_valid = False
                    return result
                elif code == 450 or code == 451:
                    # Temporary failure / greylisting — might be valid
                    result.error = f"Greylisted (code {code})"
                    result.is_valid = False
                    return result
                else:
                    result.error = f"Unexpected SMTP code: {code}"

        except smtplib.SMTPServerDisconnected:
            result.error = f"Server {mx_host} disconnected"
            continue
        except smtplib.SMTPConnectError:
            result.error = f"Could not connect to {mx_host}"
            continue
        except socket.timeout:
            result.error = f"Timeout connecting to {mx_host}"
            continue
        except ConnectionRefusedError:
            result.error = f"Connection refused by {mx_host}"
            continue
        except Exception as e:
            result.error = f"Error with {mx_host}: {str(e)[:100]}"
            continue

    return result


def verify_batch(emails: list[str]) -> list[VerifyResult]:
    """Verify a batch of emails sequentially with rate limiting."""
    results = []
    for email in emails:
        result = verify_email(email)
        results.append(result)
        # Extra delay if we got blocked on the last one
        if result.error and "disconnect" in result.error.lower():
            time.sleep(5)
    return results


def find_valid_email(
    first_name: str,
    last_name: str,
    domain: str,
    patterns: list[str] | None = None,
) -> VerifyResult | None:
    """Try email permutations and return the first valid one.

    If domain is catch-all, returns the first pattern with a catch-all flag.
    """
    from enrichment.email_permutator import generate_top_patterns

    if not has_valid_mx(domain):
        return None

    if patterns is None:
        patterns = generate_top_patterns(first_name, last_name, domain, n=6)

    # Check catch-all first to save time
    mx_hosts = get_mx_records(domain)
    if mx_hosts and domain not in _catchall_cache:
        _rate_limit_domain(domain)
        _check_catchall(mx_hosts[0], domain)

    if _catchall_cache.get(domain):
        # Domain is catch-all — return best guess pattern (first.last@)
        best_guess = patterns[0] if patterns else f"{first_name.lower()}.{last_name.lower()}@{domain}"
        result = VerifyResult(
            email=best_guess,
            is_valid=True,
            is_catchall=True,
            mx_host=mx_hosts[0] if mx_hosts else "",
        )
        return result

    # Try each pattern
    for email in patterns:
        result = verify_email(email)
        if result.is_valid:
            return result
        # If server is blocking us, stop trying this domain
        if result.error and ("disconnect" in result.error.lower() or "refused" in result.error.lower()):
            break

    return None


def clear_caches():
    """Clear all caches (useful for fresh runs)."""
    _mx_cache.clear()
    _catchall_cache.clear()
    _domain_fail_cache.clear()
    _last_check_time.clear()
