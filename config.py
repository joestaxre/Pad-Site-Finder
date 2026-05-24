"""Configuration for FL CRE Broker Scraper."""

import os

# Output
OUTPUT_DIR = os.path.join(os.path.dirname(__file__), "output")
DEFAULT_OUTPUT_FILE = os.path.join(OUTPUT_DIR, "fl_cre_brokers.csv")

# Rate limiting (seconds between requests)
RATE_LIMIT_DEFAULT = 2.0
RATE_LIMIT_BROKERLIST = 3.0
RATE_LIMIT_BROKERAGE = 2.5

# Retry settings
MAX_RETRIES = 3
RETRY_BACKOFF_FACTOR = 2  # exponential backoff multiplier

# Request timeout (seconds)
REQUEST_TIMEOUT = 30

# User agents for rotation
USER_AGENTS = [
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.2 Safari/605.1.15",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:123.0) Gecko/20100101 Firefox/123.0",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
]

# --- DBPR (Florida Dept of Business & Professional Regulation) ---
# Weekly CSV extracts of all licensed RE brokers, organized by region
DBPR_BASE_URL = "https://www2.myfloridalicense.com/sto/file_download/extracts/"
DBPR_REGION_FILES = [
    "RE_rgn1.csv",   # Escambia/Okaloosa/Santa Rosa/Walton/Bay/Holmes/Washington
    "RE_rgn2.csv",   # Calhoun/Dixie/Franklin/Gadsden/Gulf/Hamilton/Jackson/Jefferson/Lafayette/Leon/Liberty/Madison/Suwannee/Taylor/Wakulla
    "RE_rgn3.csv",   # Baker/Clay/Duval/Flagler/Nassau/St Johns
    "RE_rgn4.csv",   # Alachua/Bradford/Columbia/Gilchrist/Levy/Marion/Putnam/Union
    "RE_rgn5.csv",   # Brevard/Lake/Orange/Osceola/Seminole/Volusia
    "RE_rgn6.csv",   # Citrus/Hernando/Hillsborough/Pasco/Pinellas/Sumter
    "RE_rgn7.csv",   # DeSoto/Hardee/Highlands/Manatee/Polk/Sarasota
    "RE_rgn8.csv",   # Charlotte/Collier/Glades/Hendry/Lee
    "RE_rgn9.csv",   # Indian River/Martin/Okeechobee/St Lucie
    "RE_rgn10.csv",  # Palm Beach
    "RE_rgn11.csv",  # Broward
    "RE_rgn12.csv",  # Miami-Dade
    "RE_rgn13.csv",  # Monroe
    "RE_rgn14.csv",  # Out of state / Unknown
]

# Alternative: single file with all brokers/sales associates (occupation 2501)
DBPR_SINGLE_FILE = "REALESTATE2501LICENSE_1.csv"

# DBPR CSV column mapping (0-indexed)
DBPR_COLUMNS = [
    "board_code",
    "occupation",
    "licensee_name",
    "dba_name",
    "rank",
    "address1",
    "address2",
    "address3",
    "city",
    "state",
    "zip_code",
    "county_code",
    "county",
    "license_number",
    "status",
    "active_status",
    "original_license_date",
    "status_effective_date",
    "expiration_date",
    "full_license_id",
    "managing_broker",
    "employer_name",
    "employer_license_number",
]

# --- TheBrokerList.com ---
BROKERLIST_BASE_URL = "https://www.thebrokerlist.com"
BROKERLIST_FL_URL = f"{BROKERLIST_BASE_URL}/directory/florida-commercial-real-estate-brokers"

# --- Brokerage Websites ---
# Each entry: (name, team page URL, scraper_key)
BROKERAGE_SITES = [
    {
        "name": "CBRE",
        "url": "https://www.cbre.com/people?q=&offices=Miami-FL,Orlando-FL,Tampa-FL,Fort%20Lauderdale-FL,Jacksonville-FL&roles=Broker",
        "scraper_key": "cbre",
    },
    {
        "name": "JLL",
        "url": "https://www.us.jll.com/en/people?location=Florida",
        "scraper_key": "jll",
    },
    {
        "name": "Cushman & Wakefield",
        "url": "https://www.cushmanwakefield.com/en/united-states/people?q=&location=Florida",
        "scraper_key": "cushman",
    },
    {
        "name": "Marcus & Millichap",
        "url": "https://www.marcusmillichap.com/agents?state=FL",
        "scraper_key": "marcus",
    },
    {
        "name": "Colliers",
        "url": "https://www.colliers.com/en-us/experts?query=&market=Florida",
        "scraper_key": "colliers",
    },
    {
        "name": "Avison Young",
        "url": "https://www.avisonyoung.com/professionals?query=&location=Florida",
        "scraper_key": "avison",
    },
    {
        "name": "Lee & Associates",
        "url": "https://www.lee-associates.com/brokers/?state=FL",
        "scraper_key": "lee",
    },
    {
        "name": "SVN",
        "url": "https://svn.com/advisors/?state=FL",
        "scraper_key": "svn",
    },
    {
        "name": "Newmark",
        "url": "https://www.nmrk.com/professionals?location=Florida",
        "scraper_key": "newmark",
    },
    {
        "name": "Franklin Street",
        "url": "https://franklinst.com/team/",
        "scraper_key": "franklin",
    },
]

# --- Admin UI ---
ADMIN_PASSWORD = "8palms2024"  # Change this before deploying
SECRET_KEY = "change-this-to-a-random-secret-key"
DB_PATH = os.path.join(os.path.dirname(__file__), "data", "brokers.db")
CONTACTS_PER_PAGE = 50

# --- API Keys (for Pad Sites Scanner) ---
# Get a Google Maps Platform key at: https://console.cloud.google.com/google/maps-api
# Enable: Places API (New), Maps Static API, Street View Static API
GOOGLE_MAPS_API_KEY = os.environ.get("GOOGLE_MAPS_API_KEY", "")

# For AI satellite image analysis (choose one):
# Anthropic Claude: https://console.anthropic.com/
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
# OpenAI GPT-4V: https://platform.openai.com/
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")

# RapidAPI key (for LoopNet pad site search)
RAPIDAPI_KEY = os.environ.get("RAPIDAPI_KEY", "")

# CSV output columns
OUTPUT_COLUMNS = [
    "first_name",
    "last_name",
    "email",
    "phone",
    "office_phone",
    "brokerage",
    "license_number",
    "city",
    "state",
    "source",
]
