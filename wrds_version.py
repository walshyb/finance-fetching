"""
wrds_version.py
---------------
PURPOSE: Fetches the REAL Compustat, Execucomp, and CRSP data
         using your university's WRDS (Wharton Research Data Services) access.

USE THIS SCRIPT if your institution provides WRDS access.
(Most finance/business grad programs do — check with your librarian or advisor.)

HOW TO GET WRDS ACCESS:
  1. Go to: https://wrds-www.wharton.upenn.edu/
  2. Click "Register" and use your university email address
  3. Your university library/research office must sponsor you
  4. Once approved, you'll get a WRDS username
  5. Add your username to .env as:  WRDS_USERNAME=your_username_here

HOW TO INSTALL THE WRDS LIBRARY:
    pip install wrds

    First time connecting, WRDS will prompt you to set up an SSH key.
    Just follow the on-screen instructions.

HOW TO RUN THIS SCRIPT:
    python wrds_version.py

DATA THIS SCRIPT FETCHES:
  - CRSP Daily Stock File (dsf)        → stock_prices_crsp table
  - CRSP S&P 500 Constituents (dsp500) → sp500_crsp table
  - Compustat Annual Fundamentals       → compustat_annual table
  - Execucomp Annual Compensation       → execucomp_annual table

NOTE: This data is large. For 10 years of S&P 500 data:
  - CRSP daily: ~1.5 million rows
  - Compustat:  ~5,000 rows (500 companies × ~10 years)
  - Execucomp:  ~30,000 rows (500 companies × ~5 executives × ~10 years)
"""

# --- Standard library ---
import sys

# --- Third-party ---
import pandas as pd
from sqlalchemy import create_engine

# --- Our config ---
import config


# -----------------------------------------------------------------------
# Safety check: make sure WRDS credentials are set
# -----------------------------------------------------------------------
def check_wrds_credentials():
    if not config.WRDS_USERNAME:
        print("❌ WRDS_USERNAME is not set in your .env file.")
        print("   Add this line to your .env file:")
        print("   WRDS_USERNAME=your_wrds_username")
        print("   Then run this script again.")
        sys.exit(1)


def get_mysql_engine():
    """Creates the MySQL connection object."""
    return create_engine(config.MYSQL_CONNECTION_STRING)


def connect_to_wrds():
    """
    Connects to the WRDS database.
    The first time you run this, WRDS will ask you to set up a password.
    Subsequent runs will use your stored credentials.
    """
    try:
        import wrds
    except ImportError:
        print("❌ The 'wrds' library is not installed.")
        print("   Run:  pip install wrds")
        sys.exit(1)

    print(f"Connecting to WRDS as '{config.WRDS_USERNAME}'...")
    print("(First time? WRDS will ask you to set a password — that's normal)\n")

    db = wrds.Connection(wrds_username=config.WRDS_USERNAME)
    print("✅ Connected to WRDS!\n")
    return db


# =======================================================================
# STEP 1: Get S&P 500 constituents from CRSP
# =======================================================================

def fetch_sp500_constituents_crsp(db, engine):
    """
    Fetches the historical list of S&P 500 constituents from CRSP.

    This is BETTER than the Wikipedia list because:
      - It shows which companies were IN the index at any given date
      - Companies enter and leave the S&P 500 over time
      - For academic research, you typically want the constituents
        as of a specific date (to avoid "survivorship bias")

    What is survivorship bias?
      If you only look at companies currently in the S&P 500, you miss
      companies that were in the index but later went bankrupt or got
      acquired. This biases your results — only "survivors" are counted.
      CRSP's constituent list avoids this problem.

    CRSP Table: crsp.dsp500list
      - permno:  CRSP's unique company identifier
      - start:   Date the company entered the S&P 500
      - ending:  Date the company left (or '9999-12-31' if still in it)
    """
    print("[Step 1/4] Fetching S&P 500 constituents from CRSP...")

    query = f"""
        SELECT
            a.permno,          -- CRSP permanent company number
            a.start,           -- Date entered S&P 500
            a.ending,          -- Date left S&P 500 (9999-12-31 = still in)
            b.ticker,          -- Stock ticker symbol
            b.comnam,          -- Company name
            b.exchcd,          -- Exchange code (1=NYSE, 2=AMEX, 3=NASDAQ)
            b.siccd            -- SIC industry code (like Compustat's sich)

        FROM crsp.dsp500list a              -- S&P 500 constituent list
        JOIN crsp.msenames b                -- Company name/ticker mapping
          ON a.permno = b.permno
         AND b.namedt  <= '{config.END_DATE}'
         AND b.nameendt >= '{config.START_DATE}'

        WHERE a.start  <= '{config.END_DATE}'   -- Was in the index at some
          AND a.ending >= '{config.START_DATE}'  -- point in our date range

        ORDER BY b.ticker, a.start
    """

    sp500_crsp = db.raw_sql(query, date_cols=["start", "ending", "namedt", "nameendt"])
    print(f"   Found {len(sp500_crsp)} constituent-period records.")

    # Save to MySQL
    sp500_crsp.to_sql(
        "sp500_crsp", engine, if_exists="replace", index=False, chunksize=5000
    )
    print(f"   ✅ Saved to 'sp500_crsp' table.\n")

    return sp500_crsp


# =======================================================================
# STEP 2: Fetch CRSP daily stock data
# =======================================================================

def fetch_crsp_daily(db, engine, sp500_crsp):
    """
    Fetches daily stock price and return data from CRSP's Daily Stock File (dsf).

    This is the gold standard for stock return data in academic finance.

    Key columns:
      - permno:  CRSP's unique company identifier
      - date:    Trading date
      - prc:     Price (negative means it's a bid/ask average, not an actual trade price)
      - ret:     Daily return (includes dividends — a "total return")
      - retx:    Daily return excluding dividends
      - shrout:  Shares outstanding (in thousands)
      - vol:     Trading volume (shares)
      - cfacpr:  Cumulative factor for adjusting prices (for splits, etc.)

    Why |prc|? CRSP sometimes reports negative prices when there's no
    actual closing trade — the negative sign is their flag, not a real
    negative price. We take the absolute value.
    """
    print("[Step 2/4] Fetching CRSP daily stock data...")
    print(f"   Date range: {config.START_DATE} to {config.END_DATE}")
    print("   This query may take several minutes (it's a big dataset)...")

    # Get the list of PERMNOs (CRSP company IDs) for our S&P 500 companies
    permnos = sp500_crsp["permno"].unique().tolist()
    permno_list = ", ".join(str(p) for p in permnos)

    query = f"""
        SELECT
            a.permno,
            a.date,
            ABS(a.prc)   AS price,          -- Price (abs because CRSP uses negative to flag bid/ask)
            a.ret,                           -- Total daily return (includes dividends)
            a.retx,                          -- Return excluding dividends
            a.vol,                           -- Volume
            a.shrout,                        -- Shares outstanding (thousands)
            a.cfacpr,                        -- Cumulative price adjustment factor
            a.cfacshr,                       -- Cumulative share adjustment factor
            (ABS(a.prc) * a.shrout) AS market_cap_thousands  -- Market cap in thousands

        FROM crsp.dsf a                      -- Daily Stock File

        WHERE a.permno IN ({permno_list})
          AND a.date BETWEEN '{config.START_DATE}' AND '{config.END_DATE}'
          AND a.ret IS NOT NULL              -- Skip days with no return data

        ORDER BY a.permno, a.date
    """

    crsp_daily = db.raw_sql(query, date_cols=["date"])

    print(f"   Downloaded {len(crsp_daily):,} daily observations.")

    # Save to MySQL
    print("   Saving to MySQL (this may take a minute for large datasets)...")
    crsp_daily.to_sql(
        "stock_prices_crsp", engine,
        if_exists="replace",
        index=False,
        chunksize=50000,   # Write 50k rows at a time to manage memory
        method="multi"
    )
    print(f"   ✅ Saved to 'stock_prices_crsp' table.\n")

    return crsp_daily


# =======================================================================
# STEP 3: Fetch Compustat annual fundamentals
# =======================================================================

def fetch_compustat_annual(db, engine):
    """
    Fetches annual financial statement data from Compustat.

    Compustat is the standard source for firm-level accounting data
    in academic finance research.

    Key filters we apply:
      - indfmt = 'INDL':  Industrial format (excludes banks/insurance/utilities
                           which have different accounting)
      - datafmt = 'STD':  Standardized format (consistent across companies)
      - popsrc  = 'D':    Domestic US companies
      - consol  = 'C':    Consolidated statements (the whole company, not a subsidiary)

    Key variables:
      - gvkey:  Compustat's unique firm identifier (like CRSP's permno)
      - fyear:  Fiscal year
      - at:     Total assets
      - sale:   Net sales / revenue
      - ni:     Net income
      - dltt:   Long-term debt
      - ceq:    Common equity
      - csho:   Common shares outstanding
      - prcc_f: Stock price (fiscal year end)
      - sich:   Historical SIC code (industry)

    For a full list of Compustat variables, see:
    https://wrds-www.wharton.upenn.edu/pages/support/data-overview/wrds-overview-compustat/
    """
    print("[Step 3/4] Fetching Compustat annual fundamentals...")

    start_year = config.START_DATE[:4]   # Extract just the year, e.g. "2015"
    end_year   = config.END_DATE[:4]

    query = f"""
        SELECT
            -- Identifiers
            a.gvkey,          -- Compustat firm identifier
            a.fyear,          -- Fiscal year
            a.datadate,       -- Fiscal year end date
            a.tic,            -- Ticker symbol (may differ from CRSP)
            a.conm,           -- Company name
            a.sich,           -- Historical SIC code (industry)
            a.fic,            -- Country of incorporation (FIC='USA' for US firms)

            -- Income Statement
            a.sale,           -- Net sales (revenue)
            a.revt,           -- Total revenues (sometimes different from sale)
            a.cogs,           -- Cost of goods sold
            a.gp,             -- Gross profit (= sale - cogs)
            a.xsga,           -- Selling, general & administrative expense
            a.xrd,            -- Research & development expense
            a.ebitda,         -- EBITDA
            a.oibdp,          -- Operating income before depreciation
            a.oiadp,          -- Operating income after depreciation
            a.nopi,           -- Non-operating income
            a.pi,             -- Pretax income
            a.txt,            -- Income taxes
            a.ni,             -- Net income
            a.epspx,          -- EPS (basic, excluding extraordinary items)
            a.epspi,          -- EPS (diluted, including extraordinary items)

            -- Balance Sheet: Assets
            a.act,            -- Current assets
            a.che,            -- Cash and short-term investments
            a.rect,           -- Receivables
            a.invt,           -- Inventories
            a.ppent,          -- Net PP&E (property, plant, equipment)
            a.gdwl,           -- Goodwill
            a.intan,          -- Intangibles
            a.at,             -- Total assets

            -- Balance Sheet: Liabilities & Equity
            a.lct,            -- Current liabilities
            a.dlc,            -- Debt in current liabilities (short-term debt)
            a.dltt,           -- Long-term debt
            a.lt,             -- Total liabilities
            a.ceq,            -- Common equity
            a.teq,            -- Total equity
            a.csho,           -- Common shares outstanding
            a.prcc_f,         -- Stock price at fiscal year end

            -- Cash Flow
            a.oancf,          -- Operating activities net cash flow
            a.capx,           -- Capital expenditures
            a.dv,             -- Cash dividends
            a.fcf,            -- Free cash flow (if available)

            -- Leverage/Derived
            a.dd1,            -- Long-term debt due in 1 year
            a.mib,            -- Minority interest (balance sheet)

            -- Profitability ratios (pre-computed by Compustat)
            a.roa,            -- Return on assets
            a.roe             -- Return on equity

        FROM comp.funda a                   -- Compustat Fundamentals Annual

        WHERE a.fyear BETWEEN {start_year} AND {end_year}
          AND a.indfmt = 'INDL'            -- Industrial format only
          AND a.datafmt = 'STD'            -- Standardized data
          AND a.popsrc  = 'D'             -- Domestic firms
          AND a.consol  = 'C'             -- Consolidated statements
          AND a.at > 0                    -- Must have positive assets (removes bad obs)
          AND a.fic = 'USA'               -- US firms only

        ORDER BY a.gvkey, a.fyear
    """

    print("   Running Compustat query (may take 1-2 minutes)...")
    compustat_df = db.raw_sql(query, date_cols=["datadate"])

    print(f"   Downloaded {len(compustat_df):,} firm-year observations.")

    compustat_df.to_sql(
        "compustat_annual", engine,
        if_exists="replace",
        index=False,
        chunksize=10000
    )
    print(f"   ✅ Saved to 'compustat_annual' table.\n")

    return compustat_df


# =======================================================================
# STEP 4: Fetch Execucomp executive compensation data
# =======================================================================

def fetch_execucomp(db, engine):
    """
    Fetches executive compensation data from Execucomp.

    Execucomp contains detailed compensation data for top executives
    (typically the top 5 named in proxy statements) at S&P 1500 companies,
    going back to 1992.

    Key variables:
      - gvkey:      Compustat firm identifier (links to Compustat data)
      - year:       Fiscal year
      - execid:     Unique executive identifier
      - exec_fullname: Executive's full name
      - titleann:   Annual title (e.g. "CEO", "Chief Financial Officer")
      - ceoann:     'CEO' if this person was CEO this year, else blank
      - tdc1:       Total compensation (salary + bonus + options at grant + stock + other)
                    This is the most commonly used compensation measure.
      - tdc2:       Total compensation (salary + bonus + options exercised + other)
      - salary:     Base salary
      - bonus:      Actual bonus paid
      - stock_awards_fv: Fair value of stock awards granted
      - option_awards_fv: Fair value of option awards granted
      - noneq_incent: Non-equity incentive plan compensation
      - othcomp:    Other compensation (perks, etc.)
      - shrown_tot: Total shares owned by executive

    For full variable list:
    https://wrds-www.wharton.upenn.edu/pages/support/data-overview/wrds-overview-execucomp/
    """
    print("[Step 4/4] Fetching Execucomp executive compensation data...")

    start_year = config.START_DATE[:4]
    end_year   = config.END_DATE[:4]

    query = f"""
        SELECT
            -- Identifiers
            a.gvkey,            -- Links to Compustat
            a.year,             -- Fiscal year
            a.execid,           -- Unique executive ID (stable across companies)
            a.exec_fullname,    -- Executive's full name
            a.titleann,         -- Title this year
            a.ceoann,           -- 'CEO' if they were CEO this year

            -- Total Compensation (USE tdc1 FOR MOST ANALYSES)
            a.tdc1,             -- Total comp: salary+bonus+stock+options(grant)+other
            a.tdc2,             -- Total comp: salary+bonus+stock+options(exercised)+other

            -- Compensation Components
            a.salary,           -- Base salary (thousands of dollars)
            a.bonus,            -- Bonus paid (thousands)
            a.stock_awards_fv,  -- Stock award fair value (thousands) [post-2006]
            a.option_awards_fv, -- Option award fair value (thousands) [post-2006]
            a.noneq_incent,     -- Non-equity incentive pay (thousands)
            a.othcomp,          -- Other compensation (perks, etc.) (thousands)
            a.defer_balance_tot, -- Deferred compensation balance

            -- Equity Holdings
            a.shrown_tot,       -- Total shares owned (thousands)
            a.shrown_excl_opts, -- Shares owned excluding options

            -- Firm info (from Execucomp's linked data)
            a.coname,           -- Company name
            a.ticker            -- Ticker symbol

        FROM execcomp.anncomp a             -- Execucomp Annual Compensation

        WHERE a.year BETWEEN {start_year} AND {end_year}

        ORDER BY a.gvkey, a.year, a.tdc1 DESC  -- Sort by total comp (highest paid first)
    """

    print("   Running Execucomp query...")
    execucomp_df = db.raw_sql(query)

    print(f"   Downloaded {len(execucomp_df):,} executive-year observations.")

    execucomp_df.to_sql(
        "execucomp_annual", engine,
        if_exists="replace",
        index=False,
        chunksize=10000
    )
    print(f"   ✅ Saved to 'execucomp_annual' table.\n")

    return execucomp_df


# =======================================================================
# BONUS: CRSP-Compustat Merge (CCM Link)
# =======================================================================

def fetch_crsp_compustat_link(db, engine):
    """
    Fetches the CRSP-Compustat Merge (CCM) link table.

    This is VERY IMPORTANT if you want to combine CRSP and Compustat data.

    CRSP uses 'permno' as the company identifier.
    Compustat uses 'gvkey' as the company identifier.
    They are different systems and use different IDs for the same companies.

    The CCM link table tells you: "This CRSP permno = this Compustat gvkey"
    so you can merge the two datasets.

    Filter: linktype IN ('LU', 'LC') and linkprim IN ('P', 'C')
    This is the standard filter used in academic papers to get the best
    primary link between the two databases.
    """
    print("[Bonus] Fetching CRSP-Compustat Merge link table...")

    query = f"""
        SELECT
            gvkey,         -- Compustat identifier
            lpermno AS permno,   -- CRSP identifier
            linktype,      -- Link type ('LC'=confirmed, 'LU'=unconfirmed but good)
            linkprim,      -- Primary link? ('P'=primary, 'C'=primary for that period)
            linkdt,        -- Date link starts
            linkenddt      -- Date link ends (high date = still valid)

        FROM crsp.ccmxpf_linktable

        WHERE linktype IN ('LC', 'LU')      -- Use only high-quality links
          AND linkprim IN ('P', 'C')        -- Use only primary links

        ORDER BY gvkey, linkdt
    """

    link_df = db.raw_sql(query, date_cols=["linkdt", "linkenddt"])
    print(f"   Downloaded {len(link_df):,} link records.")

    link_df.to_sql(
        "crsp_compustat_link", engine,
        if_exists="replace",
        index=False,
        chunksize=10000
    )
    print(f"   ✅ Saved to 'crsp_compustat_link' table.\n")

    return link_df


# =======================================================================
# Main execution
# =======================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("  WRDS Data Fetch Script")
    print("  Sources: CRSP + Compustat + Execucomp")
    print("=" * 60)

    # Validate configuration
    config.validate_config()
    check_wrds_credentials()

    # Set up connections
    engine = get_mysql_engine()
    db = connect_to_wrds()

    try:
        # Fetch data in order
        sp500_crsp  = fetch_sp500_constituents_crsp(db, engine)
        crsp_daily  = fetch_crsp_daily(db, engine, sp500_crsp)
        compustat   = fetch_compustat_annual(db, engine)
        execucomp   = fetch_execucomp(db, engine)
        link_table  = fetch_crsp_compustat_link(db, engine)

        print("=" * 60)
        print("  ✅ All WRDS data has been saved to MySQL!")
        print()
        print("  Tables created:")
        print("    - sp500_crsp           (S&P 500 constituents)")
        print("    - stock_prices_crsp    (daily prices & returns)")
        print("    - compustat_annual     (annual financial statements)")
        print("    - execucomp_annual     (executive compensation)")
        print("    - crsp_compustat_link  (key to merge CRSP + Compustat)")
        print()
        print("  Next step: open query_examples.py")
        print("=" * 60 + "\n")

    finally:
        # Always close the WRDS connection when done
        db.close()
        print("WRDS connection closed.")
