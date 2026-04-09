"""
query_examples.py
-----------------
PURPOSE: Shows you how to pull data OUT of MySQL and use it for analysis.

Run this AFTER you've run either:
  - fetch_data.py      (free version), OR
  - wrds_version.py    (WRDS version — recommended for grad school)

HOW TO RUN:
    python query_examples.py

This file has multiple example queries. You can:
  1. Run the whole file to see all examples at once
  2. Copy individual functions into your own analysis script
  3. Modify the SQL queries to answer your specific research questions

HOW TO READ SQL IN THIS FILE:
  SELECT [columns you want]
  FROM   [table name]
  WHERE  [filters]
  ORDER BY [sort order]
  LIMIT  [max rows to return]
"""

import pandas as pd
from sqlalchemy import create_engine, text
import config

# Create the MySQL connection (used for all examples below)
engine = create_engine(config.MYSQL_CONNECTION_STRING)


# =======================================================================
# Helper function
# =======================================================================

def run_query(sql, description=""):
    """
    Runs a SQL query and returns the results as a pandas DataFrame.

    Args:
        sql:         The SQL query string
        description: Optional label for printing

    Returns:
        A pandas DataFrame with the query results
    """
    if description:
        print(f"\n{'='*60}")
        print(f"  {description}")
        print(f"{'='*60}")

    df = pd.read_sql(text(sql), engine)

    if description:
        print(f"  Rows returned: {len(df):,}")
        print(df.head(10).to_string(index=False))
        print()

    return df


# =======================================================================
# EXAMPLE 1: See what companies we have
# =======================================================================

def example_1_list_companies():
    """Show the S&P 500 companies grouped by sector."""

    sql = """
        SELECT
            sector,
            COUNT(*) AS num_companies
        FROM sp500_companies
        GROUP BY sector
        ORDER BY num_companies DESC
    """
    return run_query(sql, "S&P 500 Companies by Sector")


# =======================================================================
# EXAMPLE 2: Stock price history for a specific company
# =======================================================================

def example_2_stock_prices_for_one_company(ticker="AAPL"):
    """
    Pull daily stock prices for a specific company.
    Change 'AAPL' to any ticker you want.
    """

    sql = f"""
        SELECT
            price_date,
            close_price,
            adj_close,
            volume,
            daily_return
        FROM stock_prices
        WHERE ticker = '{ticker}'
        ORDER BY price_date DESC
        LIMIT 30
    """
    return run_query(sql, f"Last 30 Days of Stock Prices for {ticker}")


# =======================================================================
# EXAMPLE 3: Best and worst performing stocks in a given year
# =======================================================================

def example_3_annual_returns(year=2023):
    """
    Calculate each company's total return over a calendar year.
    This compounds the daily returns.
    """

    sql = f"""
        SELECT
            s.ticker,
            c.company,
            c.sector,
            -- Compound daily returns to get annual return
            -- Formula: multiply (1 + daily_return) for all days, then subtract 1
            ROUND(
                (EXP(SUM(LOG(1 + COALESCE(daily_return, 0)))) - 1) * 100,
                2
            ) AS annual_return_pct
        FROM stock_prices s
        JOIN sp500_companies c ON s.ticker = c.ticker
        WHERE YEAR(price_date) = {year}
          AND daily_return IS NOT NULL
          AND daily_return > -0.5   -- Exclude data errors (>50% daily drop)
          AND daily_return < 0.5    -- Exclude data errors (>50% daily gain)
        GROUP BY s.ticker, c.company, c.sector
        HAVING COUNT(*) > 200       -- Only include full year of trading
        ORDER BY annual_return_pct DESC
    """
    return run_query(sql, f"Top/Bottom Performing S&P 500 Stocks in {year}")


# =======================================================================
# EXAMPLE 4: Financial statement data for a company
# (Use this if you ran fetch_data.py — the free version)
# =======================================================================

def example_4_financials_free_version(ticker="AAPL"):
    """
    Pull financial statement data for a company (from the free data source).
    """

    sql = f"""
        SELECT
            fiscal_year_end,
            ROUND(total_revenue     / 1e9, 2) AS revenue_billions,
            ROUND(gross_profit      / 1e9, 2) AS gross_profit_billions,
            ROUND(net_income        / 1e9, 2) AS net_income_billions,
            ROUND(total_assets      / 1e9, 2) AS total_assets_billions,
            ROUND(total_debt        / 1e9, 2) AS total_debt_billions,
            ROUND(operating_cashflow/ 1e9, 2) AS op_cashflow_billions,
            eps_diluted
        FROM financial_statements
        WHERE ticker = '{ticker}'
        ORDER BY fiscal_year_end DESC
    """
    return run_query(sql, f"Annual Financials for {ticker} (free data)")


# =======================================================================
# EXAMPLE 5: Compustat data (if you ran wrds_version.py)
# =======================================================================

def example_5_compustat(ticker="AAPL"):
    """
    Pull Compustat data for a company.
    Only works if you ran wrds_version.py.
    """

    sql = f"""
        SELECT
            fyear                           AS fiscal_year,
            ROUND(sale    / 1000, 2)        AS revenue_billions,
            ROUND(ni      / 1000, 2)        AS net_income_billions,
            ROUND(at      / 1000, 2)        AS total_assets_billions,
            ROUND(dltt    / 1000, 2)        AS long_term_debt_billions,
            ROUND(ceq     / 1000, 2)        AS book_equity_billions,
            ROUND(ni / NULLIF(at, 0), 4)    AS roa,        -- Return on assets
            ROUND(ni / NULLIF(ceq,0), 4)    AS roe,        -- Return on equity
            ROUND((at - ceq) / NULLIF(at,0), 4) AS leverage,  -- Debt ratio
            epspx                           AS eps_basic
        FROM compustat_annual
        WHERE tic = '{ticker}'
        ORDER BY fyear DESC
    """
    return run_query(sql, f"Compustat Annual Data for {ticker}")


# =======================================================================
# EXAMPLE 6: CEO compensation trends (Execucomp — requires WRDS)
# =======================================================================

def example_6_ceo_compensation():
    """
    Shows CEO total compensation by year across all S&P 500 companies.
    Only works if you ran wrds_version.py.

    tdc1 = total compensation (most commonly used in research)
    tdc1 is in thousands of dollars, so we divide by 1000 to get millions.
    """

    sql = """
        SELECT
            year,
            COUNT(DISTINCT gvkey)              AS num_ceos,
            ROUND(AVG(tdc1) / 1000, 2)         AS avg_ceo_pay_millions,
            ROUND(MEDIAN(tdc1) / 1000, 2)      AS median_ceo_pay_millions,
            ROUND(MAX(tdc1) / 1000, 2)         AS max_ceo_pay_millions
        FROM execucomp_annual
        WHERE ceoann = 'CEO'           -- Only CEOs (not CFOs, etc.)
          AND tdc1 > 0                 -- Exclude missing/zero values
        GROUP BY year
        ORDER BY year
    """
    return run_query(sql, "Average CEO Total Compensation by Year ($ millions)")


# =======================================================================
# EXAMPLE 7: Highest-paid CEOs in a given year (Execucomp)
# =======================================================================

def example_7_highest_paid_ceos(year=2023):
    """
    Shows the highest-paid CEOs in a given year.
    Only works if you ran wrds_version.py.
    """

    sql = f"""
        SELECT
            e.coname                        AS company,
            e.exec_fullname                 AS ceo_name,
            ROUND(e.tdc1 / 1000, 2)        AS total_pay_millions,
            ROUND(e.salary / 1000, 2)       AS salary_millions,
            ROUND(e.bonus / 1000, 2)        AS bonus_millions,
            ROUND(e.stock_awards_fv / 1000, 2) AS stock_awards_millions,
            ROUND(e.option_awards_fv / 1000, 2) AS option_awards_millions
        FROM execucomp_annual e
        WHERE e.year = {year}
          AND e.ceoann = 'CEO'
          AND e.tdc1 > 0
        ORDER BY e.tdc1 DESC
        LIMIT 20
    """
    return run_query(sql, f"Top 20 Highest-Paid CEOs in {year}")


# =======================================================================
# EXAMPLE 8: Merge stock returns with Compustat (requires WRDS data)
# =======================================================================

def example_8_merge_crsp_compustat():
    """
    Shows how to link CRSP stock returns with Compustat financial data.

    This is a very common operation in finance research — you want to
    combine accounting data (Compustat) with market data (CRSP).

    The crsp_compustat_link table tells us which CRSP permno
    corresponds to which Compustat gvkey.
    """

    sql = """
        SELECT
            c.fyear,
            c.tic         AS ticker,
            c.conm        AS company,
            c.sich        AS sic_code,

            -- Accounting variables
            ROUND(c.at   / 1000, 2) AS total_assets_billions,
            ROUND(c.sale / 1000, 2) AS revenue_billions,
            ROUND(c.ni   / 1000, 2) AS net_income_billions,
            ROUND(c.dltt / 1000, 2) AS long_term_debt_billions,
            ROUND(c.ni / NULLIF(c.at, 0), 4) AS roa,

            -- Market data (annual average price from CRSP)
            ROUND(AVG(s.price), 2) AS avg_annual_price,
            ROUND(AVG(s.ret),   4) AS avg_daily_return

        FROM compustat_annual c

        -- Join using the link table to connect gvkey → permno
        JOIN crsp_compustat_link lnk
          ON c.gvkey = lnk.gvkey
         AND lnk.linktype IN ('LC', 'LU')
         AND lnk.linkprim IN ('P', 'C')

        -- Then join CRSP data on permno
        JOIN stock_prices_crsp s
          ON lnk.permno = s.permno
         AND YEAR(s.date) = c.fyear  -- Match on the fiscal year

        WHERE c.fyear >= 2015
          AND c.at > 0

        GROUP BY c.fyear, c.gvkey, c.tic, c.conm, c.sich,
                 c.at, c.sale, c.ni, c.dltt

        ORDER BY c.fyear, c.at DESC
        LIMIT 100
    """
    return run_query(sql, "Merged CRSP + Compustat Data (sample)")


# =======================================================================
# EXAMPLE 9: Executive pay vs. firm performance (pay-for-performance)
# =======================================================================

def example_9_pay_for_performance():
    """
    Classic finance research question: does CEO pay correlate with
    firm performance?

    This merges Execucomp (pay) with Compustat (performance).
    Both use gvkey as the identifier, so no link table needed.
    """

    sql = """
        SELECT
            e.year,
            e.coname                        AS company,
            e.exec_fullname                 AS ceo_name,
            ROUND(e.tdc1 / 1000, 2)        AS total_pay_millions,
            ROUND(c.ni   / 1000, 2)        AS net_income_billions,
            ROUND(c.at   / 1000, 2)        AS total_assets_billions,
            ROUND(c.ni / NULLIF(c.at, 0), 4) AS roa,
            ROUND(c.sale / NULLIF(c.at, 0), 4) AS asset_turnover

        FROM execucomp_annual e
        JOIN compustat_annual c
          ON e.gvkey = c.gvkey
         AND e.year  = c.fyear    -- Match on same year

        WHERE e.ceoann = 'CEO'
          AND e.tdc1   > 0
          AND c.at     > 0
          AND c.ni IS NOT NULL

        ORDER BY e.year, e.tdc1 DESC
        LIMIT 200
    """
    return run_query(sql, "CEO Pay vs. Firm Performance")


# =======================================================================
# EXAMPLE 10: Save query results to a CSV file
# =======================================================================

def example_10_save_to_csv():
    """
    Shows how to save your query results to a CSV file
    so you can open them in Excel or use them in another tool.
    """

    print("\n" + "="*60)
    print("  Saving data to CSV files")
    print("="*60)

    # Example: save the S&P 500 company list
    companies_df = run_query("SELECT * FROM sp500_companies")
    companies_df.to_csv("sp500_companies.csv", index=False)
    print("  ✅ Saved: sp500_companies.csv")

    # Example: save recent stock prices for a few companies
    prices_df = run_query("""
        SELECT ticker, price_date, close_price, daily_return
        FROM stock_prices
        WHERE ticker IN ('AAPL', 'MSFT', 'GOOGL', 'AMZN', 'NVDA')
          AND price_date >= '2023-01-01'
        ORDER BY ticker, price_date
    """)
    prices_df.to_csv("sample_stock_prices.csv", index=False)
    print("  ✅ Saved: sample_stock_prices.csv")

    print("\n  You can open these CSV files in Excel!")


# =======================================================================
# Run all examples
# =======================================================================

if __name__ == "__main__":
    print("\n" + "="*60)
    print("  Query Examples — Financial Database")
    print("="*60)

    config.validate_config()

    print("\nRunning example queries...")
    print("(Some may fail if you used the free version — that's OK)")
    print("(The WRDS-specific ones need wrds_version.py to have been run first)")

    # These work with the free version (fetch_data.py)
    try:
        example_1_list_companies()
    except Exception as e:
        print(f"  ⚠️  Example 1 failed: {e}")

    try:
        example_2_stock_prices_for_one_company("AAPL")
    except Exception as e:
        print(f"  ⚠️  Example 2 failed: {e}")

    try:
        example_3_annual_returns(2023)
    except Exception as e:
        print(f"  ⚠️  Example 3 failed: {e}")

    try:
        example_4_financials_free_version("AAPL")
    except Exception as e:
        print(f"  ⚠️  Example 4 failed (expected if using WRDS version): {e}")

    # These work only with WRDS version (wrds_version.py)
    print("\n--- WRDS-specific examples below ---")
    print("    (These need wrds_version.py to have been run first)")

    try:
        example_5_compustat("AAPL")
    except Exception as e:
        print(f"  ⚠️  Example 5 (Compustat) failed: {e}")

    try:
        example_6_ceo_compensation()
    except Exception as e:
        print(f"  ⚠️  Example 6 (Execucomp) failed: {e}")

    try:
        example_7_highest_paid_ceos(2022)
    except Exception as e:
        print(f"  ⚠️  Example 7 (Execucomp) failed: {e}")

    try:
        example_8_merge_crsp_compustat()
    except Exception as e:
        print(f"  ⚠️  Example 8 (CRSP+Compustat merge) failed: {e}")

    try:
        example_9_pay_for_performance()
    except Exception as e:
        print(f"  ⚠️  Example 9 (Pay-performance) failed: {e}")

    # CSV export always works
    try:
        example_10_save_to_csv()
    except Exception as e:
        print(f"  ⚠️  Example 10 (CSV export) failed: {e}")

    print("\n" + "="*60)
    print("  Done! Modify the queries above for your own research.")
    print("="*60 + "\n")
