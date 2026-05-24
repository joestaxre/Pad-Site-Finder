"""SQLite database layer for broker contacts."""

from __future__ import annotations

import csv
import os
import sqlite3
from datetime import datetime

import config


def get_db() -> sqlite3.Connection:
    """Get a database connection with row factory."""
    os.makedirs(os.path.dirname(config.DB_PATH), exist_ok=True)
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db():
    """Create the contacts table if it doesn't exist."""
    conn = get_db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS contacts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            first_name TEXT DEFAULT '',
            last_name TEXT DEFAULT '',
            email TEXT DEFAULT '',
            phone TEXT DEFAULT '',
            office_phone TEXT DEFAULT '',
            brokerage TEXT DEFAULT '',
            license_number TEXT DEFAULT '',
            city TEXT DEFAULT '',
            state TEXT DEFAULT 'FL',
            source TEXT DEFAULT '',
            notes TEXT DEFAULT '',
            created_at TEXT DEFAULT (datetime('now')),
            updated_at TEXT DEFAULT (datetime('now'))
        )
    """)
    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_contacts_name
        ON contacts(last_name, first_name)
    """)
    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_contacts_license
        ON contacts(license_number)
    """)
    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_contacts_source
        ON contacts(source)
    """)
    conn.commit()
    conn.close()


def import_from_csv(csv_path: str) -> int:
    """Import contacts from a CSV file into the database.

    Skips records that already exist (matched by license_number or first+last name).
    Returns number of new records imported.
    """
    if not os.path.exists(csv_path):
        return 0

    conn = get_db()
    imported = 0

    with open(csv_path, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            first = row.get("first_name", "").strip()
            last = row.get("last_name", "").strip()
            license_num = row.get("license_number", "").strip()

            # Check for existing record
            if license_num:
                existing = conn.execute(
                    "SELECT id FROM contacts WHERE license_number = ?",
                    (license_num,),
                ).fetchone()
            else:
                existing = conn.execute(
                    "SELECT id FROM contacts WHERE first_name = ? AND last_name = ? AND source = ?",
                    (first, last, row.get("source", "")),
                ).fetchone()

            if existing:
                # Update existing record with any new non-empty fields
                updates = []
                params = []
                for col in ["email", "phone", "office_phone", "brokerage", "city"]:
                    val = row.get(col, "").strip()
                    if val:
                        updates.append(f"{col} = ?")
                        params.append(val)
                if updates:
                    params.append(datetime.now().isoformat())
                    params.append(existing["id"])
                    conn.execute(
                        f"UPDATE contacts SET {', '.join(updates)}, updated_at = ? WHERE id = ?",
                        params,
                    )
            else:
                conn.execute(
                    """INSERT INTO contacts
                    (first_name, last_name, email, phone, office_phone, brokerage,
                     license_number, city, state, source)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        first,
                        last,
                        row.get("email", "").strip(),
                        row.get("phone", "").strip(),
                        row.get("office_phone", "").strip(),
                        row.get("brokerage", "").strip(),
                        license_num,
                        row.get("city", "").strip(),
                        row.get("state", "FL").strip(),
                        row.get("source", "").strip(),
                    ),
                )
                imported += 1

    conn.commit()
    conn.close()
    return imported


def get_contacts(
    search: str = "",
    source_filter: str = "",
    city_filter: str = "",
    brokerage_filter: str = "",
    sort_by: str = "last_name",
    sort_dir: str = "asc",
    page: int = 1,
    per_page: int = 0,
) -> tuple:
    """Get contacts with search, filter, sort, pagination.

    Returns (list_of_rows, total_count).
    """
    if per_page <= 0:
        per_page = config.CONTACTS_PER_PAGE

    allowed_sorts = {
        "first_name", "last_name", "email", "phone", "brokerage",
        "city", "source", "license_number", "updated_at",
    }
    if sort_by not in allowed_sorts:
        sort_by = "last_name"
    if sort_dir not in ("asc", "desc"):
        sort_dir = "asc"

    conn = get_db()
    where_clauses = []
    params = []

    if search:
        where_clauses.append(
            "(first_name LIKE ? OR last_name LIKE ? OR email LIKE ? OR brokerage LIKE ? OR license_number LIKE ?)"
        )
        s = f"%{search}%"
        params.extend([s, s, s, s, s])

    if source_filter:
        where_clauses.append("source = ?")
        params.append(source_filter)

    if city_filter:
        where_clauses.append("city = ?")
        params.append(city_filter)

    if brokerage_filter:
        where_clauses.append("brokerage = ?")
        params.append(brokerage_filter)

    where_sql = " AND ".join(where_clauses) if where_clauses else "1=1"

    # Get total count
    count = conn.execute(
        f"SELECT COUNT(*) FROM contacts WHERE {where_sql}", params
    ).fetchone()[0]

    # Get page of results
    offset = (page - 1) * per_page
    rows = conn.execute(
        f"""SELECT * FROM contacts
        WHERE {where_sql}
        ORDER BY {sort_by} {sort_dir}
        LIMIT ? OFFSET ?""",
        params + [per_page, offset],
    ).fetchall()

    conn.close()
    return rows, count


def get_contact(contact_id: int) -> dict | None:
    """Get a single contact by ID."""
    conn = get_db()
    row = conn.execute("SELECT * FROM contacts WHERE id = ?", (contact_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def update_contact(contact_id: int, data: dict) -> bool:
    """Update a contact's fields."""
    allowed = {
        "first_name", "last_name", "email", "phone", "office_phone",
        "brokerage", "license_number", "city", "state", "notes",
    }
    updates = []
    params = []
    for key, val in data.items():
        if key in allowed:
            updates.append(f"{key} = ?")
            params.append(val.strip() if isinstance(val, str) else val)

    if not updates:
        return False

    updates.append("updated_at = ?")
    params.append(datetime.now().isoformat())
    params.append(contact_id)

    conn = get_db()
    conn.execute(f"UPDATE contacts SET {', '.join(updates)} WHERE id = ?", params)
    conn.commit()
    conn.close()
    return True


def delete_contact(contact_id: int) -> bool:
    """Delete a contact."""
    conn = get_db()
    cursor = conn.execute("DELETE FROM contacts WHERE id = ?", (contact_id,))
    conn.commit()
    conn.close()
    return cursor.rowcount > 0


def get_stats() -> dict:
    """Get dashboard statistics."""
    conn = get_db()

    total = conn.execute("SELECT COUNT(*) FROM contacts").fetchone()[0]
    with_email = conn.execute("SELECT COUNT(*) FROM contacts WHERE email != ''").fetchone()[0]
    with_phone = conn.execute("SELECT COUNT(*) FROM contacts WHERE phone != '' OR office_phone != ''").fetchone()[0]

    sources = conn.execute(
        "SELECT source, COUNT(*) as cnt FROM contacts GROUP BY source ORDER BY cnt DESC"
    ).fetchall()

    top_cities = conn.execute(
        "SELECT city, COUNT(*) as cnt FROM contacts WHERE city != '' GROUP BY city ORDER BY cnt DESC LIMIT 10"
    ).fetchall()

    top_brokerages = conn.execute(
        "SELECT brokerage, COUNT(*) as cnt FROM contacts WHERE brokerage != '' GROUP BY brokerage ORDER BY cnt DESC LIMIT 10"
    ).fetchall()

    conn.close()

    return {
        "total": total,
        "with_email": with_email,
        "with_phone": with_phone,
        "sources": [dict(s) for s in sources],
        "top_cities": [dict(c) for c in top_cities],
        "top_brokerages": [dict(b) for b in top_brokerages],
    }


def get_filter_options() -> dict:
    """Get distinct values for filter dropdowns."""
    conn = get_db()
    sources = [
        r[0]
        for r in conn.execute(
            "SELECT DISTINCT source FROM contacts WHERE source != '' ORDER BY source"
        ).fetchall()
    ]
    cities = [
        r[0]
        for r in conn.execute(
            "SELECT DISTINCT city FROM contacts WHERE city != '' ORDER BY city"
        ).fetchall()
    ]
    conn.close()
    return {"sources": sources, "cities": cities}


def export_contacts(search: str = "", source_filter: str = "", city_filter: str = "", brokerage_filter: str = "") -> list:
    """Get all contacts matching filters for CSV export (no pagination)."""
    conn = get_db()
    where_clauses = []
    params = []

    if search:
        where_clauses.append(
            "(first_name LIKE ? OR last_name LIKE ? OR email LIKE ? OR brokerage LIKE ?)"
        )
        s = f"%{search}%"
        params.extend([s, s, s, s])
    if source_filter:
        where_clauses.append("source = ?")
        params.append(source_filter)
    if city_filter:
        where_clauses.append("city = ?")
        params.append(city_filter)
    if brokerage_filter:
        where_clauses.append("brokerage = ?")
        params.append(brokerage_filter)

    where_sql = " AND ".join(where_clauses) if where_clauses else "1=1"

    rows = conn.execute(
        f"SELECT * FROM contacts WHERE {where_sql} ORDER BY last_name, first_name",
        params,
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]
