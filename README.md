# Decay And Conquer!

Predict where a stock is headed by reverse-engineering probability distributions from 90 million+ options data points. Extracts the market-implied risk-neutral PDF of future prices using Black-Scholes inversion, B-spline smoothing, and the Breeden-Litzenberger formula.

[Try it out](https://www.decayandconquer.com)

## How It Works

The pipeline runs in five steps:

1. **Validate** — Check option quotes, sort by strike
2. **Implied Volatility** — Invert Black-Scholes to solve for IV at each strike (Brent or Newton)
3. **IV Smoothing** — Fit a B-spline to the raw IV smile, resample onto a dense grid
4. **PDF Extraction** — Apply Breeden-Litzenberger: `PDF = e^(rT) * d²C/dK²` via finite differences, normalise to integrate to 1
5. **KDE Smoothing** *(optional)* — Gaussian kernel density estimation for a cleaner final density

Output: a DataFrame with `Price` (strike), `PDF` (density), and `CDF` (cumulative probability).

The public home page introduces the research tools with actual, historical app
screenshots. Dashboard routes are `/app/predictions` and `/app/theta-plays`;
the `/app/` prefix keeps browser deep links separate from the API routes used by
Vite and Nginx. Google sign-in from the home page opens Predictions after successful
verification. Browsing the home page does not run predictions or paid AI calls.
Screenshots in `frontend/public/screenshots/` are examples, not current quotes;
the Theta capture explicitly includes flagged candidates for inspection.

### Dacey and Market Context

Dacey uses Google ADK with Gemini Flash for conversation and tool orchestration.
Set `GOOGLE_API_KEY` in the repo-root `.env`; optionally set
`CHAT_MODEL=gemini-3.8-flash`. Prediction, database, ticker comparison and
quality-filtered Theta tools remain available. Browser conversation history is
replayed into a fresh ADK session per request, without sharing user sessions.
Requests are limited to 60 messages, 15 model calls and 20 tool calls.
Anthropic is no longer used by the application; `ANTHROPIC_API_KEY` and
`ANTHROPIC_MODEL` are ignored. Existing cloud secrets are not deleted.

Market Context uses Gemini Flash-Lite with Google Search grounding. Configure the same
`GOOGLE_API_KEY` in the repo-root
`.env`. The default model is `gemini-3.5-flash-lite`; optionally override it with
`MARKET_CONTEXT_MODEL`. Restart the backend after changing environment settings.

Search first produces cited prose. A second call formats only the cited segments
as structured JSON; publisher names come from Google's citation metadata, not
model-written source labels. Event dates are checked against the observation
period. Citations are evidence pointers, not independent fact verification.
Provider, parsing and grounding failures are shown as
errors instead of "no significant events". There is no Anthropic fallback.

### AI Sign-In and Usage Limits

The dashboard, predictions and saved Theta results remain public. **Dacey and
Market Context require Google sign-in. Any Google account may sign in**; access
is not restricted to the project owner or organization. This does not grant
visitors access to your Google Cloud project, API keys, Gmail or Drive.

The backend fails closed: without sign-in configuration, or if usage storage is
unavailable, it does not run paid AI requests. There is no localhost auth bypass.

#### How a Request Works

```text
Google sign-in -> browser holds an ID token in memory
  -> Authorization: Bearer <token> on /chat or /market-context
  -> backend verifies Google's signature, issuer, client ID and expiry
  -> SQLite transaction checks limits and reserves one request
  -> Gemini runs; returned token usage is collected
  -> request is marked finished/failed and its concurrency slot is released
```

The stable Google `sub` claim owns the account allowance. IP headers and
browser-supplied email addresses cannot choose an identity or reset a counter.
Tokens are not stored in local/session storage or in the usage database. Refreshing
the page requires signing in again. Sign-out clears this browser's token; it does
not revoke a previously copied token, which remains valid until Google's expiry.
Do not share ID tokens. Conversation content and API keys are not stored in the
usage ledger, only account IDs, request timestamps, endpoint, status and counts.

#### Configurable Limits

All values are server-side environment variables. Defaults are deliberately
small for an initial public trial; raise them after observing real usage.

| Variable | Default | Scope |
| --- | ---: | --- |
| `AI_REQUESTS_PER_MINUTE` | 4 | Each account; rolling 60 seconds |
| `AI_USER_REQUESTS_PER_DAY` | 100 | Each account; UTC day |
| `AI_USER_REQUESTS_PER_MONTH` | 200 | Each account; UTC calendar month |
| `AI_REQUESTS_PER_DAY` | 100 | Shared across all accounts and both AI routes |
| `AI_REQUESTS_PER_MONTH` | 200 | Shared across all accounts and both AI routes |
| `AI_MAX_CONCURRENT` | 2 | Shared running AI requests |

Zero disables the corresponding allowance; negative/invalid values fail closed.
The signed-in navigation label shows daily credits used, for example
`Credits 0/100`. One credit is one admitted AI request, not a currency balance.
One chat turn is one request, even if it invokes multiple model/tools calls.
Market Context is one request, including its search and formatting calls. Running
a prediction also requests Market Context when signed in. Attempts admitted to
the budget count even if they fail, time out or the browser disconnects; rejected
requests do not count. A worker crash holds its slot for up to ten minutes but
does not refund the request. Limits return HTTP 429; missing/invalid credentials
return 401; missing configuration or unavailable control storage returns 503.

`AI_USAGE_DB_PATH` defaults to `backend/var/ai_usage.sqlite3` (Git-ignored).
It is separate from DuckDB and survives ordinary app restarts and data refreshes.
For the VM, prefer an explicit persistent location such as
`/data/decay/state/ai_usage.sqlite3`, writable by the `decay` service user. Do not
delete it to refresh market data: deleting it resets your usage counters.
SQLite's check-and-insert transaction is shared by both Uvicorn workers. Separate
machines/Cloud Run instances would need shared transactional storage instead.

**These are hard request limits, not a $100 billing cap.** Token totals reflect
reported responses, not billing reconciliation; interrupted calls, provider
retries and Google Search charges may be absent. Existing per-turn bounds remain
15 model calls, 20 tool calls, 4,096 output tokens per model response and a
180-second chat deadline. Google billing controls still matter. This protects
paid AI routes, not every public calculation/API endpoint or all denial-of-service
traffic. CORS is restricted to the local/production origins above (override with
comma-separated `APP_ALLOWED_ORIGINS`); CORS itself is not authentication.

To verify the gate without spending credits:

```bash
curl -i http://localhost:6173/market-context
# 401 once configured; 503 before sign-in setup. Neither calls Gemini.

cd backend
.venv/bin/python -m pytest tests/test_ai_access.py tests/test_chat_adk.py tests/test_market_context.py -q
```

## Testing

```bash
cd backend
source venv/bin/activate
venv/bin/python -m pytest tests/ -v
```

22 tests cover the prediction pipeline, API endpoints, and backtest scoring logic.

### Read-Only Query Benchmark

From the repository root, compare full-history queries with the optimized
recent-history and existence queries against your existing database:

```bash
backend/.venv/bin/python backend/programs/benchmark_queries.py --repeats 7 \
  --json /tmp/decay-queries-$(date +%Y%m%d-%H%M%S).json
backend/.venv/bin/python -m pytest backend/tests/test_db_queries.py -q
```

Use `--db /data/decay/db/options.duckdb` on the GCP instance. Optional
`--tickers SPY NVDA MSFT` and `--days 5 30 180` select the cases. This opens
DuckDB read-only, makes no external API calls, and does not delete data, build
indexes, or change the schema. Run when imports/scans are idle for comparable
measurements; an active database writer may prevent a read-only connection.

The benchmark warms both paths, alternates their execution order, reports
median timings and raw samples, and checks exact result equality. These are
warm-query measurements, not cold-disk or whole-application latency estimates.
Both daily-price paths use the same deterministic tie-break (lowest strike,
then earliest expiry, then contract ticker). The old strike-only ordering
could produce different prices on repeated parallel scans. Prices remain
options-derived estimates, not actual underlying stock closes.

Recent-price queries use the latest date in the database, not today's date,
and fall back to full history when the recent window has too few observations.
Sparse/inactive tickers may therefore be slightly slower. No result cache is
used, so newly imported data is immediately visible to these queries.

### Calculation Inputs and Data Health

Predictions, chat, and Prediction MCP share point-in-time input preparation.
Actual unadjusted Massive daily stock closes are requested for the options
observation dates and cached under `backend/app/data/cache/stock_daily/`.
Online cache entries refresh daily to pick up provider corrections. These
are completed daily bars, not live intraday prices. `MASSIVE_API_KEY` is needed;
the launcher scripts load it from the project `.env`.

When actual prices are unavailable, estimates are explicitly flagged with
their dates in result metadata. IV averaging uses each day's own stock price.
Option maturity is separate from forecast horizon; different-expiry horizon
projections disclose their constant-volatility assumption. Historical API
chains never use live snapshots, substituted expiries, or previous-day trades;
legacy chain/spot cache entries are ignored without deleting them.

Backtest scoring requires an actual stock close on the exact target date.
Missing/non-trading-day targets are not scored against later prices or
options-derived estimates. Density clipping diagnostics and model limitations
are included in responses. Dividend adjustments, American exercise modelling,
and empirical probability calibration are not yet implemented.

`GET /data-health` and the dashboard's expandable Data health strip report
options date coverage, calendar-day age, and scan timestamps. Weekday gaps are
explicitly unclassified: they may be holidays or failed imports. Coverage is
dataset-wide, not a guarantee that every ticker/contract is complete. Refresh
job state is reported as unknown, never inferred from a scan timestamp.
The endpoint does not download or alter data. Options history still needs the
normal flat-file refresh; fetching current stock prices does not refresh it.

### Theta Candidate Quality

Theta Plays uses the same read-time eligibility checks in the HTTP API and MCP.
Default rankings exclude unknown/stale inputs (over four calendar days), expired
or mismatched expiries, unverified underlying/HV sources, insufficient HV history,
HV at or below 1%, invalid IV/prices, IV asymmetry of at least 2x, unknown/low open
interest (below 10), zero/missing volume, and invalid or at least 20%-wide quotes.
These are conservative research heuristics, not calibrated measures of trade quality.
Daily marks with dates and liquidity can qualify, but are labeled as non-executable.
Scores retain quality penalties; zero scores never fall back to raw IV/HV ratios.

Use **Include flagged candidates** to inspect excluded rows. The ticker opens
source dates, per-leg inputs, HV coverage, ranking reasons and model limitations.
The API accepts `include_flagged=true`; MCP `get_theta_plays` accepts the same
boolean and returns category-specific eligibility counts. IV/HV means volatility
richness, not a dollar premium or directional prediction.

New scans use actual split-adjusted stock closes for HV and date-aligned beta,
with N+1 closes for N daily returns. The underlying reference is a dated raw stock
close or a newer timestamped snapshot. Failed IV is not copied from the other leg.
Old scans remain inspectable but cannot pass provenance checks retroactively.
No options-history purge is required: rerun the normal theta scan job to populate
the new fields. Schema columns are added on the next writable connection; read-only
servers can inspect older schemas without a migration. Dividend/earnings checks
and American-option modelling remain unverified, disclosed limitations.

Batch scans run the longest HV lookback first so shorter expiries reuse the same
fresh stock-history cache. Stock HTTP 429 responses receive up to three 65-second
backoffs in batch scans; interactive predictions do not inherit those long waits.
Snapshot requests use 250 contracts per page to reduce pagination overhead.
When available on the existing subscription, a grouped daily stock request warms
raw closing prices for the entire scan universe; unsupported bulk access falls
back to individual dated requests. The top-ticker universe is anchored to the
latest options date in DuckDB, with a warning when that volume history is stale.

## CLI Tools

All CLI tools live in `backend/programs/` and run from the `backend/` directory with the virtualenv activated. API keys are loaded from `.env` in the project root.

```bash
cd backend
source .venv/bin/activate
```

### Flat Files (Options Data)

Download and import daily options data from Massive.com S3 into DuckDB (~90M+ rows).

Flat-file downloads use Massive's S3 credentials, not the REST API key. Set these in the repo-root `.env`:

```bash
MASSIVE_API_KEY=your-massive-rest-api-key
MASSIVE_S3_ACCESS_KEY=your-massive-flat-files-s3-access-key
MASSIVE_S3_SECRET_KEY=your-massive-flat-files-s3-secret-key
```

```bash
# Download a specific month
python programs/download_flat_files.py --year 2025 --month 6

# Download a specific date
python programs/download_flat_files.py --date 2025-06-15

# Download and filter to specific tickers only
python programs/download_flat_files.py --year 2025 --month 1 --tickers SPY,AAPL,NVDA

# List available files without downloading
python programs/download_flat_files.py --year 2025 --month 1 --list

# Import downloaded flat files into DuckDB
python programs/import_flat_files.py                    # import all files in flat_files/
python programs/import_flat_files.py --file app/data/flat_files/2025-06-15.csv.gz  # single file
python programs/import_flat_files.py --stats            # show DB stats (row count, date range, tickers)

# Catch up — download and import everything since the last file
python programs/update_flat_files.py                    # download + import new files
python programs/update_flat_files.py --dry-run          # preview what would be downloaded
python programs/update_flat_files.py --download-only    # download without importing
```

**Note:** The backend server holds a DuckDB write lock. Stop it before importing (`scripts/stop-backend.sh`), then restart after.

### Theta Plays Screener

Scan tickers for overpriced options (IV > HV) and store results in DuckDB. The frontend serves pre-computed results instantly via `GET /theta-plays`.

```bash
# Scan default 30 high-liquidity tickers, 30-day DTE
python programs/run_theta_scan.py

# Scan top 500 tickers by options volume (~4 min)
python programs/run_theta_scan.py --top 500

# Scan top 100 tickers (~40 sec)
python programs/run_theta_scan.py --top 100

# Scan specific tickers
python programs/run_theta_scan.py --tickers AAPL,MSFT,NVDA,TSLA

# Custom DTE and HV lookback (how many trading days to compute historical volatility)
python programs/run_theta_scan.py --top 200 --days-forward 45 --hv-days 30

# Run all configured theta scans
python programs/run_theta_scan.py --config config/app_defaults.json

# On GCP, build scans in a private DB and briefly restart only to publish
python programs/refresh_data.py --theta-only

# Purge theta scan data
python programs/purge_theta.py                  # delete all theta data
python programs/purge_theta.py --days 30        # delete only 30-day DTE scans
python programs/purge_theta.py --dry-run        # preview what would be deleted
```

App defaults live in `backend/config/app_defaults.json`. It controls prediction defaults, sample chat questions, the timeline range, and the theta scan policy. The theta scanner computes upcoming monthly third-Friday expiries and `days_forward` at runtime. Results are stored in `theta_scans` and `theta_results` DuckDB tables. The API serves defaults at `GET /app-defaults` and the latest scan results at `GET /theta-plays`.

### Theta Plays MCP Server

The Theta Plays MCP server exposes saved screener results to MCP clients as read-only tools. It reads the same DuckDB tables as the app and opens the database in read-only mode, so it can run while the web app is running.

```bash
# Run the MCP server over stdio
scripts/start-theta-mcp.sh

# Run as a local HTTP MCP endpoint
cd backend
.venv/bin/python -m app.theta_mcp --transport streamable-http --port 6181

# Or from backend directly
cd backend
.venv/bin/python -m app.theta_mcp

# Inspect during development
cd backend
.venv/bin/mcp dev app/theta_mcp.py
```

Available MCP tools:

- `list_theta_expiries` — list configured and scanned expiries, including scan freshness.
- `get_theta_plays` — return ranked rows for `highest_premium`, `expensive_calls`, or `expensive_puts`, with optional diagnostics for bid/ask quality, IV skew, and put-call parity.
- `get_theta_play_detail` — return one ticker's row, diagnostics, and a concise interpretation.

Example client config:

```json
{
  "mcpServers": {
    "decay-theta-plays": {
      "command": "/Users/markus/src/decay_core/scripts/start-theta-mcp.sh"
    }
  }
}
```

Copyable skill file:

- `mcp-skills/decay-theta-plays/SKILL.md`

### Backtesting

Run the backtest CLI against historical data via the Massive.com API:

```bash
python programs/backtest.py --ticker SPY --days-forward 30
python programs/backtest.py --ticker AAPL --dates 2025-01-06 2025-01-13 --days-forward 60
```

### Prediction MCP Server

The Prediction MCP server exposes the Backtest & Forecast feature to MCP clients without modifying the historical DuckDB database. It reads local options data and fetches date-matched, unadjusted daily stock closes from Massive, with a local cache refreshed daily. Set `MASSIVE_API_KEY` in the project `.env`; the startup scripts load it. Missing underlying prices are explicitly flagged as estimates, and backtests are scored only when an actual target-date stock close is available.

```bash
# Run the MCP server over stdio
scripts/start-prediction-mcp.sh

# Run as a local HTTP MCP endpoint
cd backend
.venv/bin/python -m app.prediction_mcp --transport streamable-http --port 6182

# Or from backend directly
cd backend
.venv/bin/python -m app.prediction_mcp
```

Available MCP tools:

- `get_prediction_defaults` — return date-aware prediction defaults and local DuckDB stats.
- `run_prediction` — run a single-day or observation-window prediction and return compact distribution statistics.
- `run_backtest` — run a compact local backtest across explicit historical observation dates.

Example client config:

```json
{
  "mcpServers": {
    "decay-predictions": {
      "command": "/Users/markus/src/decay_core/scripts/start-prediction-mcp.sh"
    }
  }
}
```

Copyable skill file:

- `mcp-skills/decay-predictions/SKILL.md`

### Pipeline Trace (Dev/Debug)

Run the prediction pipeline step-by-step with detailed logging at each stage. Prints stats (row counts, IV ranges, PDF integral) and saves a diagnostic plot. Useful for debugging pipeline parameters.

```bash
python programs/pipeline_trace.py
```

Outputs `pipeline_trace.png` with PDF and CDF curves for sample data (SPY, NVIDIA).

## API

### `GET /ping`

Health check. Returns `{"pong": "Hello, world!"}`.

### `GET /predict`

Returns the estimated risk-neutral PDF and CDF.

| Parameter | Type | Default | Description |
|---|---|---|---|
| `ticker` | str | `SPY` | Ticker symbol |
| `spot` | float | `121.44` | Current spot price |
| `days_forward` | int | `100` | Days to expiration |
| `risk_free_rate` | float | `0.03` | Annualized risk-free rate |
| `solver` | str | `brent` | IV solver: `brent` or `newton` |
| `bspline_k` | int | `3` | Spline degree |
| `bspline_smooth` | float | `10.0` | Spline regularization |
| `bspline_dx` | float | `0.1` | Dense grid spacing |
| `kernel_smooth` | bool | `true` | Enable KDE smoothing |

## Project Structure

```
decay_core/
  scripts/
    start-backend.sh         # Start backend on :6173
    stop-backend.sh          # Stop backend
    restart-backend.sh       # Restart backend + tail logs
    start-frontend.sh        # Start frontend on :6161
    start-all.sh             # Start both
  backend/
    config/
      app_defaults.json      # Date-aware UI defaults + theta scan policy
    app/
      main.py                # FastAPI server
      screener.py            # Theta plays computation (IV/HV, beta, efficiency)
      theta_mcp.py           # Read-only MCP server for theta_scans/theta_results
      news.py                # Market context via Gemini Flash + Google Search
      prediction_pipeline/   # 5-step PDF estimation pipeline
      data/
        db.py                # DuckDB schema + queries (options, theta_scans, theta_results)
        fetcher.py           # Massive.com API client + CSV caching
        flat_files/          # Downloaded daily options data (.csv.gz)
        cache/               # Cached API responses
    tests/                   # 22 tests + plot output
    programs/
      download_flat_files.py # Download flat files from Massive S3
      import_flat_files.py   # Import flat files into DuckDB
      update_flat_files.py   # Catch up — download + import since last file
      run_theta_scan.py      # Batch theta plays screener
      purge_theta.py         # Purge theta scan data
      backtest.py            # CLI backtesting harness
    requirements.txt
  frontend/
    src/
      layouts/               # Header, sidebar navigation
      pages/                 # Analyze (home), Theta Plays, Predictions
      components/            # Charts, forms, timeline, stats, market context
      api/                   # Backend API client
    package.json
```
