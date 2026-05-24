"""Map brokerage names to their website domains for email lookup."""

from __future__ import annotations

import re
from difflib import SequenceMatcher


# Known brokerage name → email domain mappings
# These are verified domains for major FL CRE brokerages
KNOWN_DOMAINS: dict[str, str] = {
    # --- National CRE firms ---
    "cbre": "cbre.com",
    "jones lang lasalle": "jll.com",
    "jll": "jll.com",
    "cushman & wakefield": "cushwake.com",
    "cushman wakefield": "cushwake.com",
    "marcus & millichap": "marcusmillichap.com",
    "marcus millichap": "marcusmillichap.com",
    "colliers": "colliers.com",
    "colliers international": "colliers.com",
    "avison young": "avisonyoung.com",
    "newmark": "ngkf.com",
    "newmark knight frank": "ngkf.com",
    "lee & associates": "lee-associates.com",
    "svn": "svn.com",
    "sperry van ness": "svn.com",
    "keller williams": "kw.com",
    "berkshire hathaway": "bhhsamb.com",
    "re/max": "remax.com",
    "remax": "remax.com",
    "century 21": "century21.com",
    "sotheby's": "sothebysrealty.com",
    "sothebys": "sothebysrealty.com",
    "compass": "compass.com",

    # --- Large FL brokerages from our DB ---
    "exp commercial": "expcommercial.com",
    "exp realty": "exprealty.com",
    "watson realty": "watsonrealtycorp.com",
    "coldwell banker": "coldwellbanker.com",
    "coldwell banker commercial paradise": "cbcparadise.com",
    "coldwell banker commercial": "cbcworldwide.com",
    "coldwell banker residential real estate": "floridamoves.com",
    "john r wood": "johnrwood.com",
    # "watermark realty": no valid MX found
    "nai talcor": "talcor.com",
    "nai hallmark": "naihallmark.com",
    # "tropical realty": no valid MX found
    "slc commercial": "slccommercial.com",
    "jeremiah baron": "jbaron.com",
    "premier properties of southwest florida": "premierfl.com",
    "coastal properties group": "coastalpropertiesgroup.com",
    "florida network": "floridanetworkrealty.com",
    "douglas elliman": "elliman.com",
    # "american realty of northwest florida": no valid MX found
    # "schmidt real estate": no valid MX found
    "dwntwn realty advisors": "dwntwnrealtyadvisors.com",
    "front street commercial": "fscre.com",
    "crosby & associates": "crosbyandassociates.com",
    "saunders real estate": "saundersrealestate.com",
    "premiere plus realty": "premiereplusrealty.com",
    "the keyes company": "keyes.com",
    "keyes": "keyes.com",
    "lpt realty": "lptrealty.com",
    "lennar realty": "lennar.com",
    "esslinger wooten maxwell": "ewm.com",
    "ciminelli real estate": "ciminelli.com",
    "side real estate": "side.com",
    "real broker": "realbroker.com",
    "counts real estate": "countsrealestate.com",
    # "big bend realty": no valid MX found
    "franklin street": "franklinst.com",

    # --- Additional FL CRE firms ---
    "lq commercial": "lqcre.com",
    "rayson partners": "rayson.com",
    "principal properties": "ppinc.net",
    # "blue realty partners": no valid MX found
    "talcor commercial": "talcor.com",
    "five star real estate": "fivestarre.com",
    "florida investment group": "floridainvestmentgroup.com",
}


def _normalize_brokerage_name(name: str) -> str:
    """Normalize a brokerage name for matching against the known domains dict."""
    name = name.lower().strip()
    # Remove common suffixes
    for suffix in [
        " llc", " inc", " corp", " co", " pllc", " lc",
        " l.l.c.", " l.l.c", " l c",
        " of florida", " florida", " south",
        ", llc", ", inc", ", corp",
    ]:
        if name.endswith(suffix):
            name = name[: -len(suffix)].strip()
    # Remove pipe-delimited location tags (e.g., "LQ Commercial | Orlando")
    if " | " in name:
        name = name.split(" | ")[0].strip()
    # Remove punctuation except &
    name = re.sub(r"[.,'\"]", "", name)
    return name.strip()


def get_domain_for_brokerage(brokerage_name: str) -> str | None:
    """Look up the email domain for a brokerage name.

    Tries exact match first, then fuzzy/partial matching.
    Returns the domain string or None if no match found.
    """
    if not brokerage_name:
        return None

    normalized = _normalize_brokerage_name(brokerage_name)

    # 1. Exact match in known domains
    if normalized in KNOWN_DOMAINS:
        return KNOWN_DOMAINS[normalized]

    # 2. Check if any known key is contained in the normalized name
    for key, domain in KNOWN_DOMAINS.items():
        if key in normalized:
            return domain

    # 3. Check if normalized name is contained in any known key
    if len(normalized) > 4:
        for key, domain in KNOWN_DOMAINS.items():
            if normalized in key:
                return domain

    # 4. Fuzzy matching for close names (threshold 0.8)
    best_score = 0.0
    best_domain = None
    for key, domain in KNOWN_DOMAINS.items():
        score = SequenceMatcher(None, normalized, key).ratio()
        if score > best_score and score >= 0.80:
            best_score = score
            best_domain = domain

    return best_domain


def get_all_brokerage_domains(brokerages: list[str]) -> dict[str, str]:
    """Map a list of brokerage names to their domains.

    Returns dict of {brokerage_name: domain} for matched brokerages.
    """
    result = {}
    for name in brokerages:
        domain = get_domain_for_brokerage(name)
        if domain:
            result[name] = domain
    return result


def get_coverage_stats(brokerages_with_counts: list[tuple[str, int]]) -> dict:
    """Given a list of (brokerage_name, count) tuples, show how many
    contacts we can potentially enrich with domain-based email lookup."""
    total_contacts = 0
    covered_contacts = 0
    covered_brokerages = 0
    uncovered = []

    for name, count in brokerages_with_counts:
        total_contacts += count
        domain = get_domain_for_brokerage(name)
        if domain:
            covered_contacts += count
            covered_brokerages += 1
        else:
            uncovered.append((name, count))

    return {
        "total_contacts": total_contacts,
        "covered_contacts": covered_contacts,
        "coverage_pct": round(covered_contacts / total_contacts * 100, 1) if total_contacts else 0,
        "covered_brokerages": covered_brokerages,
        "total_brokerages": len(brokerages_with_counts),
        "uncovered": uncovered[:30],  # top 30 uncovered
    }
