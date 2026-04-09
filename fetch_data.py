"""
fetch_data.py
-------------
PURPOSE: Fetches financial data using FREE sources and saves it to MySQL.

Use this script ONLY if you do NOT have WRDS access.
If you have WRDS access (likely, since you're in grad school),
use wrds_version.py instead — it has the real Compustat/CRSP/Execucomp data.

DATA SOURCES (all free):
  - S&P 500 company list → Wikipedia
  - Stock prices & returns → Yahoo Finance (via yfinance) — CRSP substitute
  - Financial statements  → Yahoo Finance (via yfinance) — Compustat substitute
  - Executive officers    → Yahoo Finance (via yfinance) — Execucomp substitute
                           ⚠️ Very limited: current data only, not historical

HOW TO RUN:
    python fetch_data.py

ESTIMATED TIME:
    ~30-60 minutes for all 500 S&P 500 companies.
    The script pauses briefly between requests so Yahoo Finance doesn't
    block us for making too many requests too fast.

REQUIREMENTS:
    - Run setup_database.py first (just once)
    - .env file with your MySQL credentials
"""

# --- Standard library imports ---
import time       # For pausing between requests
import datetime   # For working with dates

# --- Third-party library imports (installed via requirements.txt) ---
import pandas as pd         # Data manipulation (like Excel in Python)
import yfinance as yf       # Yahoo Finance data
import requests             # Makes web requests
from sqlalchemy import create_engine, text  # MySQL connection
from tqdm import tqdm       # Progress bar

# --- Our config file ---
import config

# -----------------------------------------------------------------------
# How many seconds to wait between fetching each company's data.
# Increase this if you get errors from Yahoo Finance (rate limiting).
# Decrease it to go faster (risky — might get blocked).
# -----------------------------------------------------------------------
DELAY_BETWEEN_REQUESTS = 1.0  # seconds


def get_mysql_engine():
    """
    Creates and returns a SQLAlchemy engine (the MySQL connection object).
    We create it once and reuse it throughout the script.
    """
    engine = create_engine(config.MYSQL_CONNECTION_STRING)
    return engine


# =======================================================================
# STEP 1: Fetch the S&P 500 company list from Wikipedia
# =======================================================================

def fetch_sp500_list():
    """
    Downloads the current S&P 500 company list from Wikipedia.

    Returns:
        A pandas DataFrame with columns: ticker, company, sector, etc.

    Why Wikipedia?
      - Wikipedia maintains a reasonably up-to-date S&P 500 table.
      - It's completely free to scrape.
      - The real S&P 500 constituent list is sold by S&P Global,
        but for most research purposes, the Wikipedia list is fine.
    """
    print("\n[Step 1/3] Fetching S&P 500 company list from Wikipedia...")

    # Wikipedia's S&P 500 page has a table we can read directly with pandas
    url = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"

    # pd.read_html downloads the page and extracts all HTML tables.
    # The first table ([0]) is the main S&P 500 list.
    tables = pd.read_html(url)
    sp500_df = tables[0]

    # Rename columns to match our database table
    sp500_df = sp500_df.rename(columns={
        "Symbol":         "ticker",
        "Security":       "company",
        "GICS Sector":    "sector",
        "GICS Sub-Industry": "sub_sector",
        "Headquarters Location": "hq_location",
        "Date added":     "date_added",
        "CIK":            "cik",
        "Founded":        "founded"
    })

    # Some tickers on Wikipedia use dots (e.g. BRK.B), but Yahoo Finance
    # uses dashes (BRK-B). Fix that here.
    sp500_df["ticker"] = sp500_df["ticker"].str.replace(".", "-", regex=False)

    # Keep only the columns we want
    keep_cols = ["ticker", "company", "sector", "sub_sector",
                 "hq_location", "date_added", "cik", "founded"]
    # Only keep columns that exist (Wikipedia page layout can change)
    keep_cols = [c for c in keep_cols if c in sp500_df.columns]
    sp500_df = sp500_df[keep_cols]

    print(f"   Found {len(sp500_df)} companies in the S&P 500.")
    return sp500_df


def save_sp500_list(df, engine):
    """
    Saves the S&P 500 company list to the 'sp500_companies' MySQL table.

    Args:
        df:     The DataFrame returned by fetch_sp500_list()
        engine: The MySQL connection (from get_mysql_engine())
    """
    print("   Saving S&P 500 list to MySQL...")

    # to_sql uploads a DataFrame directly to MySQL.
    # if_exists='replace' clears the old data and replaces it.
    # index=False means don't write the DataFrame row numbers as a column.
    df.to_sql(
        name="sp500_companies",
        con=engine,
        if_exists="replace",  # Overwrite the table if it already exists
        index=False
    )
    print(f"   ✅ Saved {len(df)} companies to 'sp500_companies' table.")


# =======================================================================
# STEP 2: Fetch daily stock prices (CRSP substitute)
# =======================================================================

def fetch_and_save_stock_prices(tickers, engine):
    """
    Downloads daily stock price data for all S&P 500 tickers from
    Yahoo Finance and saves it to the 'stock_prices' MySQL table.

    This is the free alternative to CRSP's daily stock file (dsf).

    What you get:
      - Open, High, Low, Close prices
      - Adjusted Close (corrects for stock splits and dividends)
      - Trading volume
      - Daily return (how much the stock went up or down each day)

    What's missing vs. real CRSP:
      - CRSP goes back to 1926; Yahoo Finance typically goes to ~1962
      - CRSP has delisted stock returns; Yahoo Finance doesn't
      - CRSP has more data quality checks

    Args:
        tickers: List of stock tickers, e.g. ["AAPL", "MSFT", ...]
        engine:  MySQL connection object
    """
    print(f"\n[Step 2/3] Fetching stock prices for {len(tickers)} companies...")
    print(f"   Date range: {config.START_DATE} to {config.END_DATE}")
    print(f"   This may take a while. Grab a coffee! ☕")

    # We fetch all tickers at once using yfinance's batch download.
    # This is MUCH faster than fetching one ticker at a time.
    print("   Downloading price data from Yahoo Finance (batch download)...")

    try:
        # Download all tickers at once
        # auto_adjust=True means prices are already adjusted for splits/dividends
        raw = yf.download(
            tickers=tickers,
            start=config.START_DATE,
            end=config.END_DATE,
            auto_adjust=True,    # Adjust prices for dividends and splits
            progress=True,       # Show download progress bar
            group_by="ticker",   # Organize data by ticker symbol
            threads=True         # Use multiple threads for speed
        )
    except Exception as e:
        print(f"   ❌ Error downloading price data: {e}")
        return

    # The raw download returns a multi-level DataFrame.
    # We need to reshape it into one row per (ticker, date).
    print("   Reshaping data and calculating daily returns...")

    all_rows = []

    for ticker in tqdm(tickers, desc="   Processing tickers"):
        try:
            # Extract this ticker's data from the multi-level DataFrame
            if len(tickers) == 1:
                ticker_df = raw.copy()
            else:
                ticker_df = raw[ticker].copy()

            # Drop rows where all prices are missing (non-trading days)
            ticker_df = ticker_df.dropna(how="all")

            if ticker_df.empty:
                continue

            # Reset the index so 'Date' becomes a regular column
            ticker_df = ticker_df.reset_index()
            ticker_df.columns.name = None  # Remove the multi-index name

            # Rename columns to match our database
            ticker_df = ticker_df.rename(columns={
                "Date":   "price_date",
                "Open":   "open_price",
                "High":   "high_price",
                "Low":    "low_price",
                "Close":  "close_price",  # This IS the adjusted close when auto_adjust=True
                "Volume": "volume"
            })

            # Add the ticker column
            ticker_df["ticker"] = ticker

            # adj_close = Close when auto_adjust=True
            ticker_df["adj_close"] = ticker_df["close_price"]

            # Calculate daily return: (today's price - yesterday's price) / yesterday's price
            # This tells you what percentage the stock moved each day.
            ticker_df["daily_return"] = ticker_df["close_price"].pct_change()

            # Keep only the columns our database table expects
            cols = ["ticker", "price_date", "open_price", "high_price",
                    "low_price", "close_price", "adj_close", "volume", "daily_return"]
            ticker_df = ticker_df[[c for c in cols if c in ticker_df.columns]]

            all_rows.append(ticker_df)

        except Exception as e:
            # If one ticker fails, log it and continue with the others
            print(f"   ⚠️  Skipping {ticker}: {e}")
            continue

    if not all_rows:
        print("   ❌ No stock price data was collected.")
        return

    # Combine all tickers into one big DataFrame
    combined_df = pd.concat(all_rows, ignore_index=True)

    # Convert date column to proper date format for MySQL
    combined_df["price_date"] = pd.to_datetime(combined_df["price_date"]).dt.date

    # Round numeric columns to 4 decimal places
    numeric_cols = ["open_price", "high_price", "low_price",
                    "close_price", "adj_close", "daily_return"]
    combined_df[numeric_cols] = combined_df[numeric_cols].round(6)

    print(f"   Saving {len(combined_df):,} rows to MySQL...")

    # Save to MySQL in chunks to avoid memory issues
    # chunksize=10000 means we write 10,000 rows at a time
    combined_df.to_sql(
        name="stock_prices",
        con=engine,
        if_exists="append",   # Add to existing data, don't replace
        index=False,
        chunksize=10000,
        method="multi"        # Faster batch insert
    )

    print(f"   ✅ Saved {len(combined_df):,} stock price rows.")


# =======================================================================
# STEP 3: Fetch annual financial statements (Compustat substitute)
# =======================================================================

def fetch_and_save_financials(tickers, engine):
    """
    Downloads annual financial statement data from Yahoo Finance
    and saves it to the 'financial_statements' MySQL table.

    This is the free alternative to Compustat's annual fundamentals (funda).

    What you get:
      - Income statement: revenue, gross profit, net income, EPS
      - Balance sheet: total assets, liabilities, equity, debt, cash
      - Cash flow: operating cash flow, capex, free cash flow

    What's missing vs. real Compustat:
      - Compustat has 200+ standardized variables; this has ~20
      - Compustat has quarterly data; this is annual only
      - Compustat has more historical depth
      - Compustat has industry-specific items (banking, insurance, etc.)

    Args:
        tickers: List of stock tickers
        engine:  MySQL connection object
    """
    print(f"\n[Step 3/3] Fetching annual financial statements...")
    print(f"   (This takes longer because we fetch each company one at a time)")

    all_financials = []

    for ticker in tqdm(tickers, desc="   Fetching financials"):
        try:
            stock = yf.Ticker(ticker)

            # --- Income Statement ---
            income = stock.financials  # Annual income statement (last 4 years)

            # --- Balance Sheet ---
            balance = stock.balance_sheet  # Annual balance sheet

            # --- Cash Flow ---
            cashflow = stock.cashflow  # Annual cash flow statement

            # Each of these is a DataFrame where:
            #   - Rows are financial items (e.g., "Total Revenue")
            #   - Columns are fiscal year end dates
            # We loop through each year's data.

            if income is None or income.empty:
                continue

            for year_col in income.columns:
                # Helper function to safely extract a value from a DataFrame
                def get_val(df, *possible_keys):
                    """Try multiple possible row names and return the first one found."""
                    if df is None or df.empty:
                        return None
                    for key in possible_keys:
                        if key in df.index:
                            val = df.loc[key, year_col]
                            # pandas uses NaN for missing; convert to None for MySQL
                            if pd.isna(val):
                                return None
                            return int(val) if abs(val) < 1e15 else None
                    return None

                def get_float_val(df, *possible_keys):
                    """Like get_val but returns a float (for EPS)."""
                    if df is None or df.empty:
                        return None
                    for key in possible_keys:
                        if key in df.index:
                            val = df.loc[key, year_col]
                            if pd.isna(val):
                                return None
                            return round(float(val), 4)
                    return None

                row = {
                    "ticker":            ticker,
                    "fiscal_year_end":   year_col.date() if hasattr(year_col, 'date') else year_col,

                    # Income Statement
                    "total_revenue":     get_val(income, "Total Revenue"),
                    "gross_profit":      get_val(income, "Gross Profit"),
                    "operating_income":  get_val(income, "Operating Income", "EBIT"),
                    "net_income":        get_val(income, "Net Income"),
                    "ebitda":            get_val(income, "EBITDA", "Normalized EBITDA"),
                    "eps_basic":         get_float_val(income, "Basic EPS"),
                    "eps_diluted":       get_float_val(income, "Diluted EPS"),

                    # Balance Sheet
                    "total_assets":      get_val(balance, "Total Assets"),
                    "total_liabilities": get_val(balance, "Total Liabilities Net Minority Interest",
                                                          "Total Liabilities"),
                    "total_equity":      get_val(balance, "Stockholders Equity",
                                                          "Total Equity Gross Minority Interest"),
                    "cash_and_equiv":    get_val(balance, "Cash And Cash Equivalents",
                                                          "Cash Cash Equivalents And Short Term Investments"),
                    "total_debt":        get_val(balance, "Total Debt"),
                    "shares_outstanding": get_val(balance, "Share Issued",
                                                           "Ordinary Shares Number"),

                    # Cash Flow
                    "operating_cashflow": get_val(cashflow, "Operating Cash Flow",
                                                            "Cash Flow From Continuing Operating Activities"),
                    "capex":             get_val(cashflow, "Capital Expenditure"),
                    "free_cashflow":     get_val(cashflow, "Free Cash Flow"),
                }
                all_financials.append(row)

            # Be polite to Yahoo Finance's servers — pause between requests
            time.sleep(DELAY_BETWEEN_REQUESTS)

        except Exception as e:
            print(f"   ⚠️  Skipping {ticker} financials: {e}")
            continue

    if not all_financials:
        print("   ❌ No financial data was collected.")
        return

    financials_df = pd.DataFrame(all_financials)

    print(f"   Saving {len(financials_df):,} rows to MySQL...")

    financials_df.to_sql(
        name="financial_statements",
        con=engine,
        if_exists="append",
        index=False,
        chunksize=1000
    )

    print(f"   ✅ Saved {len(financials_df):,} financial statement rows.")


# =======================================================================
# STEP 4: Fetch executive officer info (very limited Execucomp substitute)
# =======================================================================

def fetch_and_save_exec_info(tickers, engine):
    """
    Downloads current executive officer information from Yahoo Finance.

    ⚠️  IMPORTANT LIMITATION:
    This is NOT a real substitute for Execucomp. Real Execucomp has:
      - Historical compensation data going back decades
      - Detailed salary, bonus, stock option grant values
      - Standardized compensation components

    Yahoo Finance's free data only gives you:
      - Current officer names and titles
      - No compensation amounts (those are paywalled)

    For real Execucomp data, use wrds_version.py.
    """
    print(f"\n[Bonus Step] Fetching executive officer info (limited free data)...")
    print(f"   ⚠️  This only gives names/titles, NOT compensation amounts.")
    print(f"   For real compensation data, use wrds_version.py")

    all_execs = []
    current_year = datetime.date.today().year

    for ticker in tqdm(tickers, desc="   Fetching exec info"):
        try:
            stock = yf.Ticker(ticker)
            info = stock.info  # General company info dictionary

            # Yahoo Finance sometimes puts officer info here
            officers = info.get("companyOfficers", [])
            for officer in officers:
                row = {
                    "ticker":     ticker,
                    "exec_name":  officer.get("name", ""),
                    "exec_title": officer.get("title", ""),
                    "total_pay":  officer.get("totalPay", None),
                    "data_year":  current_year,
                    "data_source": "Yahoo Finance (current only)"
                }
                all_execs.append(row)

            time.sleep(DELAY_BETWEEN_REQUESTS)

        except Exception as e:
            continue

    if not all_execs:
        print("   ❌ No exec data collected (Yahoo Finance may not have this).")
        return

    exec_df = pd.DataFrame(all_execs)
    exec_df.to_sql(
        name="exec_compensation",
        con=engine,
        if_exists="append",
        index=False,
        chunksize=1000
    )
    print(f"   ✅ Saved {len(exec_df)} executive records (names/titles only).")


# =======================================================================
# Main execution
# =======================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("  Financial Data Fetch Script (FREE version)")
    print("  For WRDS/Compustat/CRSP/Execucomp, see wrds_version.py")
    print("=" * 60)

    # Validate config before we do anything
    config.validate_config()

    # Create the MySQL connection
    engine = get_mysql_engine()

    # ------ Step 1: Get S&P 500 list ------
    sp500_df = fetch_sp500_list()
    save_sp500_list(sp500_df, engine)

    # Extract just the ticker symbols as a list
    tickers = sp500_df["ticker"].tolist()
    print(f"\n   Will fetch data for {len(tickers)} companies.")

    # ------ Step 2: Stock prices ------
    fetch_and_save_stock_prices(tickers, engine)

    # ------ Step 3: Financial statements ------
    fetch_and_save_financials(tickers, engine)

    # ------ Step 4: Executive info (limited) ------
    fetch_and_save_exec_info(tickers, engine)

    print("\n" + "=" * 60)
    print("  ✅ All done! Data is now in your MySQL database.")
    print("  Next step: open query_examples.py to see how to use the data.")
    print("=" * 60 + "\n")
