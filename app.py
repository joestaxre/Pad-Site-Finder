#!/usr/bin/env python3
"""Flask admin UI for FL CRE Broker Contact Scraper."""

from __future__ import annotations

import csv
import io
import logging
import os
import sys
import threading

from flask import (
    Flask,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    Response,
    session,
    url_for,
)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config
import database
from enrichment.enricher import (
    run_enrichment,
    get_enrichment_status,
    stop_enrichment,
    enrichment_stats,
)

app = Flask(__name__)
app.secret_key = config.SECRET_KEY

# --- Scraper state (shared across requests via module-level vars) ---
scraper_state = {
    "running": False,
    "progress": "",
    "source": "",
    "records_found": 0,
    "error": "",
}


# --- Auth ---

def login_required(f):
    """Decorator to require password authentication."""
    from functools import wraps

    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get("authenticated"):
            return redirect(url_for("login"))
        return f(*args, **kwargs)

    return decorated


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        if request.form.get("password") == config.ADMIN_PASSWORD:
            session["authenticated"] = True
            return redirect(url_for("dashboard"))
        flash("Incorrect password.", "error")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# --- Dashboard ---

@app.route("/")
@login_required
def index():
    return redirect(url_for("dashboard"))


@app.route("/dashboard")
@login_required
def dashboard():
    stats = database.get_stats()
    return render_template(
        "dashboard.html",
        stats=stats,
        scraper=scraper_state,
        enrichment=get_enrichment_status(),
    )


# --- Contacts ---

@app.route("/contacts")
@login_required
def contacts():
    search = request.args.get("search", "").strip()
    source_filter = request.args.get("source", "").strip()
    city_filter = request.args.get("city", "").strip()
    brokerage_filter = request.args.get("brokerage", "").strip()
    sort_by = request.args.get("sort", "last_name")
    sort_dir = request.args.get("dir", "asc")
    page = max(1, int(request.args.get("page", 1)))

    rows, total = database.get_contacts(
        search=search,
        source_filter=source_filter,
        city_filter=city_filter,
        brokerage_filter=brokerage_filter,
        sort_by=sort_by,
        sort_dir=sort_dir,
        page=page,
    )

    total_pages = max(1, (total + config.CONTACTS_PER_PAGE - 1) // config.CONTACTS_PER_PAGE)
    filters = database.get_filter_options()

    return render_template(
        "contacts.html",
        contacts=[dict(r) for r in rows],
        total=total,
        page=page,
        total_pages=total_pages,
        search=search,
        source_filter=source_filter,
        city_filter=city_filter,
        brokerage_filter=brokerage_filter,
        sort_by=sort_by,
        sort_dir=sort_dir,
        filters=filters,
    )


@app.route("/contacts/<int:contact_id>/edit", methods=["POST"])
@login_required
def edit_contact(contact_id):
    data = {
        "first_name": request.form.get("first_name", ""),
        "last_name": request.form.get("last_name", ""),
        "email": request.form.get("email", ""),
        "phone": request.form.get("phone", ""),
        "office_phone": request.form.get("office_phone", ""),
        "brokerage": request.form.get("brokerage", ""),
        "city": request.form.get("city", ""),
        "notes": request.form.get("notes", ""),
    }
    database.update_contact(contact_id, data)
    flash("Contact updated.", "success")
    return redirect(request.referrer or url_for("contacts"))


@app.route("/contacts/<int:contact_id>/delete", methods=["POST"])
@login_required
def delete_contact(contact_id):
    database.delete_contact(contact_id)
    flash("Contact deleted.", "success")
    return redirect(request.referrer or url_for("contacts"))


@app.route("/contacts/<int:contact_id>/note", methods=["POST"])
@login_required
def update_note(contact_id):
    notes = request.form.get("notes", "")
    database.update_contact(contact_id, {"notes": notes})
    return jsonify({"ok": True})


# --- Export ---

@app.route("/export")
@login_required
def export():
    search = request.args.get("search", "")
    source_filter = request.args.get("source", "")
    city_filter = request.args.get("city", "")
    brokerage_filter = request.args.get("brokerage", "")

    rows = database.export_contacts(search, source_filter, city_filter, brokerage_filter)

    output = io.StringIO()
    writer = csv.DictWriter(
        output,
        fieldnames=config.OUTPUT_COLUMNS + ["notes"],
        extrasaction="ignore",
    )
    writer.writeheader()
    writer.writerows(rows)

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=fl_brokers_export.csv"},
    )


# --- Scraper ---

def _run_scraper_thread(sources: list, brokerage_keys: list | None):
    """Run the scraper in a background thread."""
    global scraper_state

    try:
        from scrapers.dbpr_scraper import DBPRScraper
        from scrapers.brokerlist_scraper import BrokerListScraper
        from scrapers.brokerage_scrapers import BrokerageScraperManager
        from utils.deduplication import deduplicate_and_merge
        from utils.csv_writer import write_csv

        all_records = []

        if "dbpr" in sources:
            scraper_state["progress"] = "Scraping DBPR license database..."
            scraper_state["source"] = "dbpr"
            scraper = DBPRScraper()
            records = scraper.run()
            all_records.extend(records)
            scraper_state["records_found"] = len(all_records)

        if "brokerlist" in sources:
            scraper_state["progress"] = "Scraping TheBrokerList.com (this takes ~25 min)..."
            scraper_state["source"] = "brokerlist"
            scraper = BrokerListScraper()
            records = scraper.run()
            all_records.extend(records)
            scraper_state["records_found"] = len(all_records)

        if "brokerages" in sources:
            scraper_state["progress"] = "Scraping brokerage websites..."
            scraper_state["source"] = "brokerages"
            manager = BrokerageScraperManager()
            records = manager.run(scraper_keys=brokerage_keys)
            all_records.extend(records)
            scraper_state["records_found"] = len(all_records)

        if all_records:
            scraper_state["progress"] = "Deduplicating records..."
            final = deduplicate_and_merge(all_records)

            scraper_state["progress"] = "Saving to CSV..."
            write_csv(final)

            scraper_state["progress"] = "Importing to database..."
            imported = database.import_from_csv(config.DEFAULT_OUTPUT_FILE)

            scraper_state["progress"] = f"Done! {len(final)} records processed, {imported} new contacts imported."
            scraper_state["records_found"] = len(final)
        else:
            scraper_state["progress"] = "No records found."

    except Exception as e:
        scraper_state["error"] = str(e)
        scraper_state["progress"] = f"Error: {e}"
    finally:
        scraper_state["running"] = False


@app.route("/scrape", methods=["POST"])
@login_required
def start_scrape():
    global scraper_state

    if scraper_state["running"]:
        flash("Scraper is already running.", "error")
        return redirect(url_for("dashboard"))

    sources = request.form.getlist("sources")
    if not sources:
        sources = ["dbpr"]

    scraper_state = {
        "running": True,
        "progress": "Starting...",
        "source": "",
        "records_found": 0,
        "error": "",
    }

    thread = threading.Thread(
        target=_run_scraper_thread,
        args=(sources, None),
        daemon=True,
    )
    thread.start()

    flash("Scraper started! Check progress below.", "success")
    return redirect(url_for("dashboard"))


@app.route("/scrape/status")
@login_required
def scrape_status():
    return jsonify(scraper_state)


# --- Enrichment ---

enrichment_thread = None


@app.route("/enrich", methods=["POST"])
@login_required
def start_enrichment():
    global enrichment_thread

    if enrichment_stats.status == "running":
        flash("Enrichment is already running.", "error")
        return redirect(url_for("dashboard"))

    batch_size = int(request.form.get("batch_size", 100))
    skip_catchall = request.form.get("skip_catchall") == "on"
    guess_domains = request.form.get("guess_domains", "on") == "on"

    enrichment_thread = threading.Thread(
        target=run_enrichment,
        kwargs={
            "batch_size": batch_size,
            "skip_catchall": skip_catchall,
            "guess_domains": guess_domains,
        },
        daemon=True,
    )
    enrichment_thread.start()

    flash(f"Enrichment started! Processing up to {batch_size} contacts.", "success")
    return redirect(url_for("dashboard"))


@app.route("/enrich/stop", methods=["POST"])
@login_required
def stop_enrichment_route():
    stop_enrichment()
    flash("Enrichment stop requested.", "success")
    return redirect(url_for("dashboard"))


@app.route("/enrich/status")
@login_required
def enrichment_status():
    return jsonify(get_enrichment_status())


# --- Jinja Filters ---


@app.template_filter("basename")
def basename_filter(path):
    """Get the filename from a path."""
    return os.path.basename(path) if path else ""


# --- Startup ---

if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%H:%M:%S",
    )
    database.init_db()

    # Auto-import existing CSV if database is empty
    stats = database.get_stats()
    if stats["total"] == 0:
        for csv_file in [config.DEFAULT_OUTPUT_FILE, os.path.join(config.OUTPUT_DIR, "test_dbpr.csv")]:
            if os.path.exists(csv_file):
                print(f"Importing {csv_file}...")
                imported = database.import_from_csv(csv_file)
                print(f"Imported {imported} contacts.")
                break

    app.run(debug=True, host="0.0.0.0", port=5050)
