"""Data fetching and caching layer for the Massive.com (formerly Polygon.io) API.

Provides functions to fetch historical options chains and stock prices,
with automatic CSV caching so backtests are reproducible offline.
"""

from __future__ import annotations
import logging
import os
import time
from datetime import date, timedelta
from pathlib import Path
import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

CACHE_DIR = Path(__file__).parent / "cache"
CACHE_DIR.mkdir(exist_ok=True)

# Options Starter tier — much higher rate limit
DEFAULT_RATE_LIMIT_SLEEP = 0.2


def get_client(api_key: str | None = None):
    """Create a Massive REST client.

    Reads MASSIVE_API_KEY from the environment if no key is provided.
    """
    from massive import RESTClient

    key = api_key or os.environ.get("MASSIVE_API_KEY", "")
    if not key:
        raise ValueError(
            "No API key provided. Set MASSIVE_API_KEY env var or pass api_key="
        )
    return RESTClient(api_key=key)


class ThetaScanClient:
    """Pace batch stock calls and back off when Massive throttles the scan."""

    def __init__(self, client, stock_interval: float = 13.0):
        self.client = client
        self.stock_interval = stock_interval
        self.next_stock_request = 0.0
        self.cooldown_until = 0.0

    def _request(self, request, *, stock: bool):
        for attempt in range(3):
            earliest = max(self.cooldown_until, self.next_stock_request if stock else 0)
            delay = earliest - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            if stock:
                self.next_stock_request = time.monotonic() + self.stock_interval
            try:
                return list(request())
            except Exception as exc:
                if "429" not in str(exc):
                    raise
                self.cooldown_until = time.monotonic() + 65
                if attempt == 2:
                    raise
                logger.warning("Massive rate-limited the Theta scan. Retrying after 65 seconds.")

    def list_aggs(self, *args, **kwargs):
        return self._request(lambda: self.client.list_aggs(*args, **kwargs), stock=True)

    def get_grouped_daily_aggs(self, *args, **kwargs):
        return self._request(lambda: self.client.get_grouped_daily_aggs(*args, **kwargs), stock=True)

    def list_snapshot_options_chain(self, *args, **kwargs):
        return self._request(lambda: self.client.list_snapshot_options_chain(*args, **kwargs), stock=False)


def build_occ_ticker(
    underlying: str, expiry: date, call_put: str, strike: float
) -> str:
    """Build an OCC-format option ticker symbol.

    Example: SPY, 2025-02-21, "C", 595.0 -> "O:SPY250221C00595000"
    """
    date_str = expiry.strftime("%y%m%d")
    strike_int = int(round(strike * 1000))
    return f"O:{underlying}{date_str}{call_put}{strike_int:08d}"


# ---------------------------------------------------------------------------
# Date helpers
# ---------------------------------------------------------------------------

def _third_friday(year: int, month: int) -> date:
    """Return the third Friday of a given month (standard options expiry)."""
    # First day of month
    first = date(year, month, 1)
    # Weekday of first day (Mon=0 ... Sun=6)
    # First Friday: day = 1 + (4 - first.weekday()) % 7
    first_friday = 1 + (4 - first.weekday()) % 7
    third_friday = first_friday + 14
    return date(year, month, third_friday)


def find_nearest_expiry_friday(obs_date: date, days_forward: int) -> date:
    """Find the standard monthly options expiry (third Friday) nearest to
    obs_date + days_forward.

    Generates third-Friday candidates for surrounding months and picks
    the closest one that is on or after obs_date.
    """
    target = obs_date + timedelta(days=days_forward)

    # Generate candidates: third Friday of target month +/- 1 month
    candidates = []
    for month_offset in range(-1, 3):
        y = target.year
        m = target.month + month_offset
        if m < 1:
            m += 12
            y -= 1
        elif m > 12:
            m -= 12
            y += 1
        fri = _third_friday(y, m)
        if fri >= obs_date:
            candidates.append(fri)

    if not candidates:
        # Fallback: just snap to nearest Friday
        weekday = target.weekday()
        delta = (4 - weekday) % 7
        if delta > 3:
            delta -= 7
        return target + timedelta(days=delta)

    # Prefer the first expiry on or after the target date
    # (so 30d and 45d don't collapse to the same expiry)
    on_or_after = [c for c in candidates if c >= target]
    if on_or_after:
        return min(on_or_after)
    # Fallback: closest candidate
    return min(candidates, key=lambda d: abs((d - target).days))


# ---------------------------------------------------------------------------
# Cache helpers
# ---------------------------------------------------------------------------

def _chain_cache_path(ticker: str, on_date: date, expiry_date: date) -> Path:
    return CACHE_DIR / f"{ticker}_{on_date.isoformat()}_chain_{expiry_date.isoformat()}.csv"


def _spot_cache_path(ticker: str, on_date: date) -> Path:
    return CACHE_DIR / f"{ticker}_{on_date.isoformat()}_spot.csv"


# ---------------------------------------------------------------------------
# Stock prices
# ---------------------------------------------------------------------------

def fetch_spot_price(
    ticker: str,
    on_date: date,
    client=None,
    api_key: str | None = None,
    rate_limit_sleep: float = DEFAULT_RATE_LIMIT_SLEEP,
) -> float:
    """Get the closing stock price for a ticker on a given date.

    Requires the exact observation date. Never silently substitutes another day.
    """
    legacy = _spot_cache_path(ticker, on_date)
    cache_path = legacy.with_name("dated_v2_" + legacy.name)
    if cache_path.exists():
        df = pd.read_csv(cache_path)
        return float(df.iloc[0]["close"])

    if client is None:
        client = get_client(api_key)

    # Look back up to 7 calendar days to find a trading day
    from_date = on_date
    time.sleep(rate_limit_sleep)
    bars = list(client.list_aggs(ticker, 1, "day", str(from_date), str(on_date), adjusted=False, sort="asc", limit=10))

    if not bars:
        raise ValueError(f"No price data for {ticker} near {on_date}")

    # Take the last (most recent) bar
    bar = bars[-1]
    df = pd.DataFrame([{"date": on_date.isoformat(), "close": bar.close}])
    df.to_csv(cache_path, index=False)
    logger.info("fetch_spot_price: %s on %s -> %.2f (cached)", ticker, on_date, bar.close)
    return float(bar.close)


# ---------------------------------------------------------------------------
# Options chains
# ---------------------------------------------------------------------------

def _try_snapshot_chain(
    client,
    ticker: str,
    expiry_date: date,
    rate_limit_sleep: float,
) -> pd.DataFrame | None:
    """Try fetching chain via the snapshot endpoint (fast path, one call)."""
    try:
        time.sleep(rate_limit_sleep)
        rows = []
        for o in client.list_snapshot_options_chain(
            ticker,
            params={
                "expiration_date.gte": str(expiry_date),
                "expiration_date.lte": str(expiry_date),
                "contract_type": "call",
            },
        ):
            strike = o.details.strike_price if hasattr(o, "details") else None
            if strike is None:
                continue

            last_price = 0.0
            bid = 0.0
            ask = 0.0

            if hasattr(o, "day") and o.day:
                last_price = getattr(o.day, "close", 0.0) or 0.0

            if hasattr(o, "last_quote") and o.last_quote:
                bid = getattr(o.last_quote, "bid", 0.0) or 0.0
                ask = getattr(o.last_quote, "ask", 0.0) or 0.0

            # Fall back to last_trade if day.close is missing
            if last_price == 0.0 and hasattr(o, "last_trade") and o.last_trade:
                last_price = getattr(o.last_trade, "price", 0.0) or 0.0

            if last_price > 0:
                rows.append({
                    "strike": strike,
                    "last_price": last_price,
                    "bid": bid if bid > 0 else last_price,
                    "ask": ask if ask > 0 else last_price,
                })

        if rows:
            df = pd.DataFrame(rows).sort_values("strike").reset_index(drop=True)
            logger.info("Snapshot chain: %s exp %s -> %d contracts", ticker, expiry_date, len(df))
            return df
    except Exception as e:
        logger.warning("Snapshot chain failed for %s: %s", ticker, e)

    return None


def _fetch_chain_per_contract(
    client,
    ticker: str,
    on_date: date,
    expiry_date: date,
    spot: float,
    rate_limit_sleep: float,
) -> pd.DataFrame:
    """Fallback: construct OCC tickers and fetch per-contract OHLC.

    Generates call strikes from 0.5x to 1.5x spot and fetches daily
    bars for each. Slower but works when snapshot endpoint is down.
    """
    # Generate strike candidates — tighter range with wider steps
    # to minimize API calls. Most probability mass is within +/-30% of spot.
    if spot > 200:
        step = 5.0
    elif spot > 50:
        step = 2.5
    else:
        step = 1.0

    lo = max(step, round(spot * 0.7 / step) * step)
    hi = round(spot * 1.3 / step) * step
    strikes = np.arange(lo, hi + step, step)

    logger.info(
        "Per-contract fallback: %s, %d candidate strikes [%.0f-%.0f], exp %s",
        ticker, len(strikes), lo, hi, expiry_date,
    )

    rows = []
    for strike in strikes:
        occ = build_occ_ticker(ticker, expiry_date, "C", strike)
        try:
            time.sleep(rate_limit_sleep)
            bars = list(client.list_aggs(
                occ, 1, "day", str(on_date), str(on_date), adjusted=False, limit=1,
            ))
            if bars:
                bar = bars[-1]
                rows.append({
                    "strike": strike,
                    "last_price": bar.close,
                    "bid": bar.low,
                    "ask": bar.high,
                })
        except Exception as e:
            logger.debug("No data for %s: %s", occ, e)

    if not rows:
        raise ValueError(
            f"No options data found for {ticker} on {on_date} exp {expiry_date}"
        )

    df = pd.DataFrame(rows).sort_values("strike").reset_index(drop=True)
    logger.info("Per-contract chain: %s on %s -> %d contracts", ticker, on_date, len(df))
    return df


def fetch_options_chain(
    ticker: str,
    on_date: date,
    expiry_date: date,
    spot: float | None = None,
    client=None,
    api_key: str | None = None,
    rate_limit_sleep: float = DEFAULT_RATE_LIMIT_SLEEP,
) -> pd.DataFrame:
    """Fetch only the requested historical date and expiry, never a live snapshot."""
    if on_date >= date.today() or expiry_date <= on_date:
        raise ValueError("Historical chains require a completed observation day before expiry")
    legacy = _chain_cache_path(ticker, on_date, expiry_date)
    # Old cache entries may contain live snapshots or a substituted expiry.
    cache_path = legacy.with_name("dated_v2_" + legacy.name)
    if cache_path.exists():
        return pd.read_csv(cache_path)
    client = client or get_client(api_key)
    if spot is None:
        spot = fetch_spot_price(ticker, on_date, client, rate_limit_sleep=rate_limit_sleep)
    frame = _fetch_chain_per_contract(client, ticker, on_date, expiry_date, spot, rate_limit_sleep)
    if len(frame) < 5:
        raise ValueError("Fewer than five contracts on the exact observation date and expiry")
    frame.to_csv(cache_path, index=False)
    return frame

# ---------------------------------------------------------------------------
# Screener helpers (live snapshot with full fields)
# ---------------------------------------------------------------------------

def fetch_snapshot_for_screener(
    client,
    ticker: str,
    expiry_date: date,
    contract_type: str = "call",
    rate_limit_sleep: float = DEFAULT_RATE_LIMIT_SLEEP,
    *,
    include_unpriced: bool = False,
) -> list[dict]:
    """Fetch full snapshot data for screener — IV, greeks, OI, bid/ask.

    Returns list of dicts per contract with all fields needed for screening.
    """
    time.sleep(rate_limit_sleep)
    rows = []

    def _attr(obj, name: str, default=0):
        return getattr(obj, name, default) if obj else default

    try:
        for o in client.list_snapshot_options_chain(
            ticker,
            params={
                "expiration_date.gte": str(expiry_date),
                "expiration_date.lte": str(expiry_date),
                "contract_type": contract_type,
                "limit": 250,
            },
        ):
            strike = getattr(o.details, "strike_price", None) if hasattr(o, "details") else None
            if strike is None:
                continue

            bid = 0.0
            ask = 0.0
            last_price = 0.0
            iv = 0.0
            oi = 0
            volume = 0
            delta = 0.0
            theta = 0.0
            spot = 0.0
            price_source = ""
            quote_updated_ns = None
            day_updated_ns = None
            trade_updated_ns = None
            underlying_updated_ns = None
            bid_size = 0
            ask_size = 0
            contract_ticker = getattr(o.details, "ticker", "") if hasattr(o, "details") else ""

            if hasattr(o, "last_quote") and o.last_quote:
                bid = _attr(o.last_quote, "bid", 0.0) or 0.0
                ask = _attr(o.last_quote, "ask", 0.0) or 0.0
                bid_size = _attr(o.last_quote, "bid_size", 0) or 0
                ask_size = _attr(o.last_quote, "ask_size", 0) or 0
                quote_updated_ns = _attr(o.last_quote, "last_updated", None) or _attr(o.last_quote, "sip_timestamp", None)
                if bid > 0 and ask > 0:
                    price_source = "last_quote"

            if hasattr(o, "day") and o.day:
                last_price = _attr(o.day, "close", 0.0) or 0.0
                volume = _attr(o.day, "volume", 0) or 0
                day_updated_ns = _attr(o.day, "last_updated", None)
                if last_price > 0 and not price_source:
                    price_source = "day_close"

            if last_price == 0.0 and hasattr(o, "last_trade") and o.last_trade:
                last_price = _attr(o.last_trade, "price", 0.0) or 0.0
                trade_updated_ns = _attr(o.last_trade, "sip_timestamp", None) or _attr(o.last_trade, "participant_timestamp", None)
                if last_price > 0 and not price_source:
                    price_source = "last_trade"

            if last_price == 0.0:
                last_price = getattr(o, "fmv", 0.0) or 0.0
                if last_price > 0 and not price_source:
                    price_source = "fmv"

            iv = getattr(o, "implied_volatility", 0.0) or 0.0
            oi = getattr(o, "open_interest", 0) or 0

            if hasattr(o, "greeks") and o.greeks:
                delta = getattr(o.greeks, "delta", 0.0) or 0.0
                theta = getattr(o.greeks, "theta", 0.0) or 0.0

            if hasattr(o, "underlying_asset") and o.underlying_asset:
                spot = _attr(o.underlying_asset, "price", 0.0) or 0.0
                underlying_updated_ns = _attr(o.underlying_asset, "last_updated", None)

            if include_unpriced or last_price > 0 or (bid > 0 and ask > 0):
                rows.append({
                    "contract_ticker": contract_ticker,
                    "strike": strike,
                    "bid": bid,
                    "ask": ask,
                    "last_price": last_price,
                    "price_source": price_source or "unknown",
                    "iv": iv,
                    "open_interest": oi,
                    "volume": volume,
                    "delta": delta,
                    "theta": theta,
                    "spot": spot,
                    "bid_size": bid_size,
                    "ask_size": ask_size,
                    "quote_updated_ns": quote_updated_ns,
                    "day_updated_ns": day_updated_ns,
                    "trade_updated_ns": trade_updated_ns,
                    "underlying_updated_ns": underlying_updated_ns,
                })
    except Exception as e:
        logger.warning("Screener snapshot failed for %s %s exp %s: %s", ticker, contract_type, expiry_date, e)

    return sorted(rows, key=lambda r: r["strike"])


def fetch_daily_bars(
    client,
    ticker: str,
    days: int = 30,
    rate_limit_sleep: float = DEFAULT_RATE_LIMIT_SLEEP,
) -> list[float]:
    """Fetch daily closing prices for the last N calendar days.

    Returns a list of close prices (oldest first).
    """
    to_date = date.today()
    from_date = to_date - timedelta(days=int(days * 1.5))  # pad for weekends/holidays
    time.sleep(rate_limit_sleep)
    try:
        bars = list(client.list_aggs(ticker, 1, "day", str(from_date), str(to_date), limit=days + 10))
        closes = [b.close for b in bars if b.close is not None]
        return closes[-days:] if len(closes) > days else closes
    except Exception as e:
        logger.warning("fetch_daily_bars failed for %s: %s", ticker, e)
        return []
