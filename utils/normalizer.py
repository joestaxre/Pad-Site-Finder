"""Normalize phone numbers, emails, and names for consistency."""

import re


def normalize_phone(phone: str) -> str:
    """Normalize phone to (XXX) XXX-XXXX format."""
    if not phone:
        return ""
    digits = re.sub(r"\D", "", phone)
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    if len(digits) != 10:
        return ""
    return f"({digits[:3]}) {digits[3:6]}-{digits[6:]}"


def normalize_email(email: str) -> str:
    """Normalize email to lowercase, strip whitespace."""
    if not email:
        return ""
    email = email.strip().lower()
    if re.match(r"^[\w.+-]+@[\w-]+\.[\w.-]+$", email):
        return email
    return ""


def normalize_name(name: str) -> str:
    """Title-case a name, handle special cases."""
    if not name:
        return ""
    name = name.strip()

    # Handle all-caps
    if name.isupper():
        name = name.title()

    # Fix common name prefixes
    for prefix in ["Mc", "Mac", "O'"]:
        pattern = re.compile(rf"({prefix})(\w)", re.IGNORECASE)
        name = pattern.sub(lambda m: m.group(1) + m.group(2).upper(), name)

    # Handle suffixes like Jr, Sr, III, IV
    name = re.sub(r"\b(Jr|Sr|Ii|Iii|Iv)\b", lambda m: m.group(0).upper() if len(m.group(0)) <= 3 else m.group(0).title(), name, flags=re.IGNORECASE)

    return name


def normalize_record(record: dict) -> dict:
    """Normalize all fields in a broker record."""
    record["first_name"] = normalize_name(record.get("first_name", ""))
    record["last_name"] = normalize_name(record.get("last_name", ""))
    record["email"] = normalize_email(record.get("email", ""))
    record["phone"] = normalize_phone(record.get("phone", ""))
    record["office_phone"] = normalize_phone(record.get("office_phone", ""))
    record["brokerage"] = record.get("brokerage", "").strip()
    record["city"] = record.get("city", "").strip().title()
    record["state"] = record.get("state", "FL").strip().upper()
    return record
