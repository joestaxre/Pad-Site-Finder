"""Generate possible email addresses from first name, last name, and domain."""

from __future__ import annotations

import re


def _clean_name_part(name: str) -> str:
    """Clean a name part for email generation: lowercase, remove special chars."""
    name = name.lower().strip()
    # Remove suffixes like Jr, Sr, III, etc.
    name = re.sub(r"\b(jr|sr|ii|iii|iv|v|esq|phd|md)\b\.?", "", name, flags=re.I)
    # Remove everything except letters and hyphens
    name = re.sub(r"[^a-z\-]", "", name)
    # Remove leading/trailing hyphens
    name = name.strip("-")
    return name


def generate_permutations(first_name: str, last_name: str, domain: str) -> list[str]:
    """Generate common email address patterns from a name and domain.

    Returns a list of possible email addresses, ordered from most common
    to least common patterns in corporate environments.
    """
    first = _clean_name_part(first_name)
    last = _clean_name_part(last_name)

    if not first or not last or not domain:
        return []

    # Get first initial
    fi = first[0]
    # Get last initial
    li = last[0]

    # Handle hyphenated names (e.g., "Mary-Jane" → also try "maryjane", "mary")
    first_nohyphen = first.replace("-", "")
    last_nohyphen = last.replace("-", "")
    first_part = first.split("-")[0]  # Just the first part of a hyphenated name

    patterns = []

    # Most common corporate email patterns (ordered by frequency)
    patterns.append(f"{first}.{last}@{domain}")          # john.smith@company.com
    patterns.append(f"{first}{last}@{domain}")            # johnsmith@company.com
    patterns.append(f"{fi}{last}@{domain}")               # jsmith@company.com
    patterns.append(f"{first}@{domain}")                  # john@company.com
    patterns.append(f"{first}{li}@{domain}")              # johns@company.com
    patterns.append(f"{fi}.{last}@{domain}")              # j.smith@company.com
    patterns.append(f"{last}.{first}@{domain}")           # smith.john@company.com
    patterns.append(f"{last}{fi}@{domain}")               # smithj@company.com
    patterns.append(f"{last}@{domain}")                   # smith@company.com
    patterns.append(f"{first}_{last}@{domain}")           # john_smith@company.com
    patterns.append(f"{first}-{last}@{domain}")           # john-smith@company.com
    patterns.append(f"{fi}{last[0:5]}@{domain}")          # jsmit@company.com (truncated)

    # Handle hyphenated names - add variants without hyphen
    if "-" in first:
        patterns.append(f"{first_nohyphen}.{last}@{domain}")
        patterns.append(f"{first_part}.{last}@{domain}")
        patterns.append(f"{first_nohyphen}@{domain}")
    if "-" in last:
        patterns.append(f"{first}.{last_nohyphen}@{domain}")
        patterns.append(f"{fi}{last_nohyphen}@{domain}")

    # Remove duplicates while preserving order
    seen = set()
    unique = []
    for email in patterns:
        if email not in seen:
            seen.add(email)
            unique.append(email)

    return unique


def generate_top_patterns(first_name: str, last_name: str, domain: str, n: int = 6) -> list[str]:
    """Generate only the top N most likely email patterns.

    This is the default for bulk operations to minimize verification calls.
    """
    all_perms = generate_permutations(first_name, last_name, domain)
    return all_perms[:n]
