# Financial Data Pipeline

### CRSP · Compustat · Execucomp → MySQL

This project fetches financial data and stores it in a local MySQL database so your group can query it without hitting API limits or crashing on large datasets.

## Key things to tell her group

1. They almost certainly have WRDS access through their grad school — check with their advisor or library. It's free for students. Register at wrds-www.wharton.upenn.edu with their
   university email.
2. The only credentials they need:

- MySQL password (they set it when installing MySQL — it's local/free)
- WRDS username (free through institution)
- No paid API keys required for either path

3. Execucomp caveat: The free path has no real Execucomp equivalent — Yahoo Finance only gives current executive names, no pay data. WRDS gives full historical compensation
   (salary, bonus, stock awards, options — the works).
4. Why MySQL? Downloading 500 stocks of data every time they run an analysis would be slow and risk getting blocked. Download once, store in MySQL, query in seconds forever after.
5. Survivorship bias note in the README — academically important for grad school work.
6. The run order is: `pip install -r requirements.txt` → copy `.env.example` to `.env` → `python setup_database.py` → `python wrds_version.py` → `python query_examples.py`

---

## Files Overview

| File                | Purpose                                                         | Run?                         |
| ------------------- | --------------------------------------------------------------- | ---------------------------- |
| `requirements.txt`  | List of Python packages to install                              | No — used by pip             |
| `.env.example`      | Template for your credentials                                   | No — copy to `.env`          |
| `config.py`         | Reads your `.env` settings                                      | No — used by other scripts   |
| `setup_database.py` | Creates the MySQL database & tables                             | **Once, first**              |
| `wrds_version.py`   | **Recommended:** Fetches real CRSP/Compustat/Execucomp via WRDS | Run after setup              |
| `fetch_data.py`     | Backup: Fetches free data from Yahoo Finance                    | Run after setup (if no WRDS) |
| `query_examples.py` | Example queries to explore your data                            | Run after fetching           |

---

## Which Script Should We Use?

**If you have WRDS access (recommended for grad school):**
→ Use `wrds_version.py` — real Compustat, CRSP, and Execucomp data

**If you don't have WRDS access:**
→ Use `fetch_data.py` — free Yahoo Finance data (less historical depth, fewer variables)

> **Getting WRDS Access:**
>
> 1. Go to https://wrds-www.wharton.upenn.edu/
> 2. Register with your university email
> 3. Your institution's library/research office approves access
> 4. Most finance/business grad programs provide this — ask your advisor or librarian

---

## Step-by-Step Setup

### Step 1 — Install Python packages

```bash
pip install -r requirements.txt
```

If you're using WRDS, also install:

```bash
pip install wrds
```

### Step 2 — Install and start MySQL

Download MySQL Community Server (free):

- https://dev.mysql.com/downloads/mysql/

After installing, make note of your root password — you'll need it.

### Step 3 — Create your `.env` file

```bash
# Copy the example file
cp .env.example .env
```

Then open `.env` in a text editor and fill in your values:

```
MYSQL_HOST=localhost
MYSQL_PORT=3306
MYSQL_USER=root
MYSQL_PASSWORD=your_actual_mysql_password
MYSQL_DATABASE=financial_data

START_DATE=2015-01-01
END_DATE=2024-12-31

WRDS_USERNAME=your_wrds_username   # if you have WRDS access
```

**Change `START_DATE` and `END_DATE` to whatever time period you need.**

### Step 4 — Create the database tables

```bash
python setup_database.py
```

You should see: `✅ Setup complete!`

### Step 5 — Fetch the data

**Option A — WRDS (recommended):**

```bash
python wrds_version.py
```

The first time you run this, WRDS will prompt you to set a password. Follow the on-screen instructions.

**Option B — Free data (backup):**

```bash
python fetch_data.py
```

This takes 30-60 minutes for all 500 S&P 500 companies.

### Step 6 — Query your data

```bash
python query_examples.py
```

Or open `query_examples.py` and copy individual query functions into your own analysis script.

---

## What Data Do You Get?

### With WRDS (`wrds_version.py`):

| MySQL Table           | Source              | What's In It                                             |
| --------------------- | ------------------- | -------------------------------------------------------- |
| `sp500_crsp`          | CRSP `dsp500list`   | Historical S&P 500 membership (avoids survivorship bias) |
| `stock_prices_crsp`   | CRSP `dsf`          | Daily prices, total returns, volume, market cap          |
| `compustat_annual`    | Compustat `funda`   | ~30 annual accounting variables per firm                 |
| `execucomp_annual`    | Execucomp `anncomp` | Executive compensation (salary, bonus, stock, options)   |
| `crsp_compustat_link` | CRSP CCM            | Key to merge CRSP and Compustat data                     |

### With free data (`fetch_data.py`):

| MySQL Table            | Source        | What's In It                                    |
| ---------------------- | ------------- | ----------------------------------------------- |
| `sp500_companies`      | Wikipedia     | Current S&P 500 company list                    |
| `stock_prices`         | Yahoo Finance | Daily OHLCV prices and returns                  |
| `financial_statements` | Yahoo Finance | ~20 annual accounting variables                 |
| `exec_compensation`    | Yahoo Finance | Current officer names/titles only (no pay data) |

---

## API Keys / Credentials Needed

| Credential     | Required For      | Where to Get It                                                      | Cost                 |
| -------------- | ----------------- | -------------------------------------------------------------------- | -------------------- |
| MySQL password | Both versions     | You set this when installing MySQL                                   | Free                 |
| WRDS username  | `wrds_version.py` | https://wrds-www.wharton.upenn.edu/ — register with university email | Free via institution |
| (none)         | `fetch_data.py`   | Yahoo Finance requires no API key                                    | Free                 |

> **Note on Yahoo Finance:** No API key needed, but Yahoo Finance occasionally changes
> its data format, which can break the `yfinance` library. If you get errors, try
> updating: `pip install --upgrade yfinance`

---

## Common Issues

**`Access denied for user 'root'`**
→ Wrong password in your `.env` file. Double-check `MYSQL_PASSWORD`.

**`Can't connect to MySQL server`**
→ MySQL isn't running. Open your MySQL application or run `mysql.server start` in terminal.

**Yahoo Finance rate limiting / empty data**
→ Increase `DELAY_BETWEEN_REQUESTS` at the top of `fetch_data.py` (try `2.0` or `3.0`)

**WRDS `Connection refused`**
→ Make sure `WRDS_USERNAME` is set in `.env` and your WRDS account is active

**`ModuleNotFoundError: No module named 'wrds'`**
→ Run: `pip install wrds`

---

## Why Store Data in MySQL?

Without a database, every time you run an analysis you'd have to:

1. Re-download all the data from Yahoo Finance / WRDS
2. Wait 30-60 minutes
3. Risk getting rate-limited or blocked

With MySQL:

- Data is downloaded **once** and stored permanently
- Queries take **seconds** instead of minutes
- Multiple people on your team can connect to the same database
- The data doesn't change unexpectedly between analyses

---

## Note on Survivorship Bias

The free script (`fetch_data.py`) pulls the **current** S&P 500 from Wikipedia.
This means companies that were in the index in 2015 but later left are **missing**.

The WRDS script (`wrds_version.py`) uses CRSP's historical constituent list,
which tracks every company that was ever in the S&P 500, including ones that
were later delisted, went bankrupt, or were acquired. For academic research,
use the WRDS version to avoid this bias.
