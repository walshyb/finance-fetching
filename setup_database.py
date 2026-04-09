"""
setup_database.py
-----------------
PURPOSE: Creates the MySQL database and all the tables you need.

RUN THIS FIRST — only once, before running fetch_data.py.
It is safe to run again; it will NOT delete existing data.

HOW TO RUN:
    python setup_database.py

WHAT IT CREATES:
    - Database:  financial_data  (name from your .env file)
    - Table:     sp500_companies       → List of S&P 500 companies
    - Table:     stock_prices          → Daily stock prices (like CRSP)
    - Table:     financial_statements  → Annual financials (like Compustat)
    - Table:     exec_compensation     → Placeholder for Execucomp data
                                         (see note in README about free data limits)
"""

# --- Imports ---
import mysql.connector  # Connects to MySQL
import config           # Our config file (reads from .env)


def create_database_if_not_exists():
    """
    Connect to MySQL server (not a specific database yet) and create
    the database if it doesn't already exist.
    """
    print(f"\nStep 1: Creating database '{config.MYSQL_DATABASE}' if it doesn't exist...")

    # Connect WITHOUT specifying a database (so we can create it)
    conn = mysql.connector.connect(
        host=config.MYSQL_HOST,
        port=config.MYSQL_PORT,
        user=config.MYSQL_USER,
        password=config.MYSQL_PASSWORD
    )
    cursor = conn.cursor()

    # CREATE DATABASE IF NOT EXISTS means it won't fail if the DB already exists
    cursor.execute(f"CREATE DATABASE IF NOT EXISTS `{config.MYSQL_DATABASE}`;")
    print(f"   ✅ Database '{config.MYSQL_DATABASE}' is ready.")

    cursor.close()
    conn.close()


def create_tables():
    """
    Connect to the financial_data database and create all our tables.
    IF NOT EXISTS means existing tables and their data are left alone.
    """
    print(f"\nStep 2: Creating tables inside '{config.MYSQL_DATABASE}'...")

    # Now connect WITH the specific database
    conn = mysql.connector.connect(
        host=config.MYSQL_HOST,
        port=config.MYSQL_PORT,
        user=config.MYSQL_USER,
        password=config.MYSQL_PASSWORD,
        database=config.MYSQL_DATABASE
    )
    cursor = conn.cursor()

    # ------------------------------------------------------------------
    # TABLE 1: sp500_companies
    # Stores the list of companies that are (or were) in the S&P 500.
    # Source: Wikipedia / Yahoo Finance
    # ------------------------------------------------------------------
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS sp500_companies (
            ticker      VARCHAR(10)  NOT NULL,   -- Stock ticker symbol, e.g. "AAPL"
            company     VARCHAR(255),            -- Full company name
            sector      VARCHAR(100),            -- Industry sector, e.g. "Technology"
            sub_sector  VARCHAR(100),            -- More specific industry
            hq_location VARCHAR(100),            -- Headquarters location
            date_added  VARCHAR(20),             -- When it joined the S&P 500
            cik         VARCHAR(20),             -- SEC identifier (used for SEC EDGAR lookups)
            founded     VARCHAR(20),             -- Year founded
            fetched_at  DATETIME DEFAULT CURRENT_TIMESTAMP,  -- When we grabbed this data
            PRIMARY KEY (ticker)                 -- Ticker is the unique identifier
        );
    """)
    print("   ✅ Table 'sp500_companies' ready.")

    # ------------------------------------------------------------------
    # TABLE 2: stock_prices
    # Daily stock price data — this is the free equivalent of CRSP.
    # Source: Yahoo Finance (via yfinance library)
    #
    # This table will be LARGE: 500 companies × ~250 trading days/year
    # × 10 years = ~1.25 million rows. MySQL handles this fine.
    # ------------------------------------------------------------------
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS stock_prices (
            id             BIGINT AUTO_INCREMENT PRIMARY KEY,  -- Unique row ID
            ticker         VARCHAR(10)  NOT NULL,   -- Stock ticker, e.g. "AAPL"
            price_date     DATE         NOT NULL,   -- The trading day
            open_price     DECIMAL(15,4),           -- Opening price
            high_price     DECIMAL(15,4),           -- Highest price of the day
            low_price      DECIMAL(15,4),           -- Lowest price of the day
            close_price    DECIMAL(15,4),           -- Closing price
            adj_close      DECIMAL(15,4),           -- Adjusted close (accounts for dividends/splits)
            volume         BIGINT,                  -- Number of shares traded
            daily_return   DECIMAL(10,6),           -- Daily % return: (today - yesterday) / yesterday
            fetched_at     DATETIME DEFAULT CURRENT_TIMESTAMP,
            UNIQUE KEY uq_ticker_date (ticker, price_date)  -- No duplicate rows per stock per day
        );
    """)
    print("   ✅ Table 'stock_prices' ready.")

    # ------------------------------------------------------------------
    # TABLE 3: financial_statements
    # Annual financial statement data — free equivalent of Compustat.
    # Source: Yahoo Finance (via yfinance) — annual income statement,
    #         balance sheet, and cash flow statement.
    #
    # NOTE: Compustat has 200+ variables. This free version covers the
    # most commonly used ones. If you need more variables, you'll need
    # WRDS/Compustat access (see wrds_version.py).
    # ------------------------------------------------------------------
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS financial_statements (
            id                  BIGINT AUTO_INCREMENT PRIMARY KEY,
            ticker              VARCHAR(10)   NOT NULL,
            fiscal_year_end     DATE          NOT NULL,  -- End date of the fiscal year

            -- Income Statement items
            total_revenue       BIGINT,                  -- Total sales/revenue
            gross_profit        BIGINT,                  -- Revenue minus cost of goods sold
            operating_income    BIGINT,                  -- Profit from core operations
            net_income          BIGINT,                  -- Bottom-line profit
            ebitda              BIGINT,                  -- Earnings before interest/taxes/depreciation
            eps_basic           DECIMAL(15,4),           -- Earnings per share (basic)
            eps_diluted         DECIMAL(15,4),           -- Earnings per share (diluted)

            -- Balance Sheet items
            total_assets        BIGINT,                  -- Everything the company owns
            total_liabilities   BIGINT,                  -- Everything the company owes
            total_equity        BIGINT,                  -- Assets minus liabilities
            cash_and_equiv      BIGINT,                  -- Cash on hand
            total_debt          BIGINT,                  -- Short + long term debt
            shares_outstanding  BIGINT,                  -- Number of shares in existence

            -- Cash Flow items
            operating_cashflow  BIGINT,                  -- Cash generated from operations
            capex               BIGINT,                  -- Capital expenditures (investments)
            free_cashflow       BIGINT,                  -- Operating cash flow minus capex

            fetched_at          DATETIME DEFAULT CURRENT_TIMESTAMP,
            UNIQUE KEY uq_ticker_year (ticker, fiscal_year_end)
        );
    """)
    print("   ✅ Table 'financial_statements' ready.")

    # ------------------------------------------------------------------
    # TABLE 4: exec_compensation
    # Executive compensation data — equivalent of Execucomp.
    #
    # ⚠️  IMPORTANT LIMITATION:
    # Execucomp is a paid database with no good free equivalent.
    # The data below comes from Yahoo Finance's .info endpoint,
    # which only provides CURRENT officer info, not historical data.
    #
    # For full Execucomp data (historical CEO pay, etc.), you need
    # WRDS access. See wrds_version.py.
    # ------------------------------------------------------------------
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS exec_compensation (
            id              BIGINT AUTO_INCREMENT PRIMARY KEY,
            ticker          VARCHAR(10)  NOT NULL,
            exec_name       VARCHAR(255),           -- Executive's name
            exec_title      VARCHAR(255),           -- Their title (CEO, CFO, etc.)
            total_pay       BIGINT,                 -- Total compensation (if available)
            data_year       INT,                    -- Year this data is from
            data_source     VARCHAR(100),           -- Where we got this data
            fetched_at      DATETIME DEFAULT CURRENT_TIMESTAMP,
            UNIQUE KEY uq_exec_year (ticker, exec_name, data_year)
        );
    """)
    print("   ✅ Table 'exec_compensation' ready.")
    print("   ⚠️  Note: exec_compensation only has LIMITED free data.")
    print("      For full Execucomp data, use wrds_version.py with WRDS access.")

    # Save all changes and close the connection
    conn.commit()
    cursor.close()
    conn.close()


# ------------------------------------------------------------------
# Main execution
# When you run:  python setup_database.py
# Python runs everything inside this if block.
# ------------------------------------------------------------------
if __name__ == "__main__":
    print("=" * 60)
    print("  Database Setup Script")
    print("=" * 60)

    # Check that credentials are configured
    config.validate_config()

    try:
        create_database_if_not_exists()
        create_tables()

        print("\n" + "=" * 60)
        print("  ✅ Setup complete!")
        print("  Next step: run  python fetch_data.py")
        print("=" * 60 + "\n")

    except mysql.connector.Error as e:
        # This catches MySQL-specific errors and shows a helpful message
        print(f"\n❌ MySQL Error: {e}")
        print("\nPossible causes:")
        print("  - MySQL is not running (start it in your MySQL app or terminal)")
        print("  - Wrong username or password in your .env file")
        print("  - Wrong host/port in your .env file")
