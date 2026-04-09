"""
config.py
---------
This file loads your settings and credentials from the .env file.
It is imported by all the other scripts — you do NOT run this directly.

Why do we store credentials in a .env file?
  - It keeps passwords out of your code files
  - You can share your code without accidentally sharing your passwords
  - Each person on the team can have their own .env with their own credentials
"""

import os
from dotenv import load_dotenv

# Tell Python to read the .env file and load its values into the environment
load_dotenv()

# -------------------------------------------------------
# MySQL connection settings
# These come from your .env file
# -------------------------------------------------------
MYSQL_HOST     = os.getenv("MYSQL_HOST",     "localhost")
MYSQL_PORT     = int(os.getenv("MYSQL_PORT", "3306"))
MYSQL_USER     = os.getenv("MYSQL_USER",     "root")
MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD", "")
MYSQL_DATABASE = os.getenv("MYSQL_DATABASE", "financial_data")

# -------------------------------------------------------
# Date range for data collection
# Change START_DATE and END_DATE in your .env file
# -------------------------------------------------------
START_DATE = os.getenv("START_DATE", "2015-01-01")
END_DATE   = os.getenv("END_DATE",   "2024-12-31")

# -------------------------------------------------------
# WRDS credentials (only needed if using wrds_version.py)
# -------------------------------------------------------
WRDS_USERNAME = os.getenv("WRDS_USERNAME", "")

# -------------------------------------------------------
# Build the MySQL connection string
# This is the "address" SQLAlchemy uses to connect to your database
# Format: mysql+mysqlconnector://username:password@host:port/database_name
# -------------------------------------------------------
MYSQL_CONNECTION_STRING = (
    f"mysql+mysqlconnector://{MYSQL_USER}:{MYSQL_PASSWORD}"
    f"@{MYSQL_HOST}:{MYSQL_PORT}/{MYSQL_DATABASE}"
)


def validate_config():
    """
    Check that the required settings are filled in.
    Call this at the start of any script to catch missing credentials early.
    """
    errors = []

    if not MYSQL_PASSWORD:
        errors.append("MYSQL_PASSWORD is not set in your .env file")
    if not MYSQL_USER:
        errors.append("MYSQL_USER is not set in your .env file")

    if errors:
        print("\n❌ Configuration errors found:")
        for e in errors:
            print(f"   - {e}")
        print("\nPlease edit your .env file and fill in the missing values.")
        print("(Copy .env.example to .env if you haven't done that yet)\n")
        raise SystemExit(1)

    print(f"✅ Config loaded: connecting to MySQL at {MYSQL_HOST}/{MYSQL_DATABASE}")
    print(f"   Date range: {START_DATE} → {END_DATE}")
