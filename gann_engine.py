#!/usr/bin/env python3
"""
W.D. GANN CYCLE ENGINE
Automated backend for tracking 100 NSE F&O stocks across 8 sectors.
Generates gann_data.json for GitHub Pages and sends optional Telegram HTML alerts.
"""

import os
import sys
import json
import math
import time
import logging
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Any, Optional, Tuple

import numpy as np
import pandas as pd
import yfinance as yf
import requests

# Configure Logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("GANN_ENGINE")

# IST Timezone (UTC+5:30)
IST = timezone(timedelta(hours=5, minutes=30))

# ==============================================================================
# 1. EXACT 100 NSE F&O STOCKS & 8 SECTOR INDICES
# ==============================================================================
SECTORS: Dict[str, Dict[str, Any]] = {
    "Banking & Finance": {
        "index": "^NSEBANK",
        "stocks": [
            "HDFCBANK", "ICICIBANK", "SBIN", "AXISBANK", "KOTAKBANK",
            "INDUSINDBK", "BANKBARODA", "PNB", "CANBK", "IDFCFIRSTB",
            "FEDERALBNK", "AUBANK", "BANDHANBNK", "RBLBANK", "BAJFINANCE",
            "BAJAJFINSV", "CHOLAFIN", "SHRIRAMFIN", "SBILIFE", "HDFCLIFE",
        ],
    },
    "IT & Tech": {
        "index": "^CNXIT",
        "stocks": [
            "TCS", "INFY", "WIPRO", "HCLTECH", "TECHM",
            "LTIM", "PERSISTENT", "COFORGE", "MPHASIS", "OFSS",
            "TATAELXSI", "KPITTECH",
        ],
    },
    "Energy & Power": {
        "index": "^CNXENERGY",
        "stocks": [
            "RELIANCE", "ONGC", "BPCL", "IOC", "GAIL",
            "NTPC", "POWERGRID", "COALINDIA", "TATAPOWER", "ADANIGREEN",
            "ADANIPORTS", "PETRONET",
        ],
    },
    "Auto & Mobility": {
        "index": "^CNXAUTO",
        "stocks": [
            "TMPV", "M&M", "MARUTI", "BAJAJ-AUTO", "EICHERMOT",
            "HEROMOTOCO", "TVSMOTOR", "ASHOKLEY", "MOTHERSON", "BALKRISIND",
            "BHARATFORG", "EXIDEIND",
        ],
    },
    "Pharma & Healthcare": {
        "index": "^CNXPHARMA",
        "stocks": [
            "SUNPHARMA", "CIPLA", "DRREDDY", "DIVISLAB", "LUPIN",
            "AUROPHARMA", "TORNTPHARM", "ALKEM", "BIOCON", "LAURUSLABS",
            "APOLLOHOSP", "MAXHEALTH",
        ],
    },
    "Metals & Mining": {
        "index": "^CNXMETAL",
        "stocks": [
            "TATASTEEL", "HINDALCO", "JSWSTEEL", "VEDL", "JINDALSTEL",
            "NMDC", "SAIL", "NATIONALUM", "HINDCOPPER", "APLAPOLLO",
        ],
    },
    "FMCG & Consumer": {
        "index": "^CNXFMCG",
        "stocks": [
            "ITC", "HINDUNILVR", "NESTLEIND", "BRITANNIA", "DABUR",
            "MARICO", "GODREJCP", "COLPAL", "TATACONSUM", "ETERNAL",
            "TITAN", "TRENT",
        ],
    },
    "Telecom & Infra": {
        "index": "^CNXINFRA",
        "stocks": [
            "BHARTIARTL", "LT", "ULTRACEMCO", "GRASIM", "AMBUJACEM",
            "ACC", "SIEMENS", "ABB", "HAVELLS", "INDUSTOWER",
        ],
    },
}

CYCLE_DAYS = [
    (45, "45d"),
    (60, "60d"),
    (89, "89d Fibo"),
    (90, "90d"),
    (120, "120d"),
    (144, "144d MASTER"),
    (180, "180d"),
    (270, "270d"),
    (360, "360d"),
]

SEASONAL_DATES = {(3, 21), (6, 21), (9, 23), (12, 22)}


# ==============================================================================
# 2. HELPER FUNCTIONS (SANITIZATION, DATES, MATH)
# ==============================================================================
def clean_float(val: Any, decimals: int = 2) -> float:
    """Sanitize any float to ensure zero NaN/Infinity in JSON output."""
    try:
        f = float(val)
        if math.isnan(f) or math.isinf(f):
            return 0.0
        return round(f, decimals)
    except (ValueError, TypeError):
        return 0.0


def shift_to_weekday(dt: datetime) -> datetime:
    """Shift Saturday/Sunday to next Monday."""
    if dt.weekday() == 5:  # Saturday
        return dt + timedelta(days=2)
    elif dt.weekday() == 6:  # Sunday
        return dt + timedelta(days=1)
    return dt


def is_seasonal_date(dt: datetime) -> bool:
    """Check universal seasonal dates (21 Mar, 21 Jun, 23 Sep, 22 Dec) or windows 5-7 / 20-23."""
    if (dt.month, dt.day) in SEASONAL_DATES:
        return True
    if dt.day in (5, 6, 7, 20, 21, 22, 23):
        return True
    return False


def calc_gann_sq9(base_price: float) -> Dict[str, Any]:
    """Calculate Gann Square of 9 upside/downside levels from a base price."""
    base = max(clean_float(base_price, 4), 0.01)
    sqrt_base = math.sqrt(base)
    angles = [45, 90, 135, 180, 270, 360]

    upside = {}
    downside = {}
    for deg in angles:
        step = deg / 180.0
        upside[str(deg)] = clean_float((sqrt_base + step) ** 2, 2)
        d_root = sqrt_base - step
        downside[str(deg)] = clean_float((d_root ** 2) if d_root > 0 else 0.0, 2)

    return {
        "buy_above": upside["45"],
        "sell_below": downside["45"],
        "upside": upside,
        "downside": downside,
    }


def compute_technicals(df: pd.DataFrame) -> Dict[str, float]:
    """Compute 14-period RSI, 14-period ATR (INR), and RVOL (vs 10-day avg)."""
    if df is None or len(df) < 15:
        return {"rsi": 50.0, "atr": 0.0, "rvol": 1.0}

    close = df["Close"].astype(float)
    high = df["High"].astype(float)
    low = df["Low"].astype(float)
    vol = df["Volume"].astype(float) if "Volume" in df.columns else pd.Series(1.0, index=df.index)

    # RSI 14
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)
    avg_gain = gain.ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    rsi_series = 100 - (100 / (1 + rs))
    rsi = clean_float(rsi_series.iloc[-1], 2)
    if rsi == 0.0 and avg_loss.iloc[-1] == 0 and avg_gain.iloc[-1] > 0:
        rsi = 100.0

    # ATR 14
    prev_close = close.shift(1)
    tr = pd.concat(
        [high - low, (high - prev_close).abs(), (low - prev_close).abs()],
        axis=1,
    ).max(axis=1)
    atr_series = tr.ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
    atr = clean_float(atr_series.iloc[-1], 2)

    # RVOL vs 10-day avg
    if len(vol) >= 11:
        avg_vol_10 = vol.iloc[-11:-1].mean()
        cur_vol = vol.iloc[-1]
        rvol = clean_float(cur_vol / avg_vol_10, 2) if avg_vol_10 > 0 else 1.0
    else:
        rvol = 1.0

    return {"rsi": rsi, "atr": atr, "rvol": rvol}


def find_major_swings(df: pd.DataFrame, lookback_bars: int = 120) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """
    Detect latest major Swing Low (Bottom-to-Top) and latest major Swing High (Top-to-Bottom).
    """
    if df is None or len(df) < 10:
        last_dt = datetime.now(IST).strftime("%Y-%m-%d")
        return (
            {"date": last_dt, "price": 0.0, "idx": 0},
            {"date": last_dt, "price": 0.0, "idx": 0},
        )

    sub = df.iloc[-lookback_bars:] if len(df) > lookback_bars else df
    # Avoid picking the absolute last bar if possible so cycles have elapsed
    if len(sub) > 15:
        search_sub = sub.iloc[:-5]
    else:
        search_sub = sub

    low_idx_label = search_sub["Low"].idxmin()
    high_idx_label = search_sub["High"].idxmax()

    low_pos = df.index.get_loc(low_idx_label)
    high_pos = df.index.get_loc(high_idx_label)
    if isinstance(low_pos, slice):
        low_pos = low_pos.start
    if isinstance(high_pos, slice):
        high_pos = high_pos.start

    swing_low = {
        "date": pd.Timestamp(low_idx_label).strftime("%Y-%m-%d"),
        "price": clean_float(df.loc[low_idx_label, "Low"], 2),
        "idx": int(low_pos),
    }
    swing_high = {
        "date": pd.Timestamp(high_idx_label).strftime("%Y-%m-%d"),
        "price": clean_float(df.loc[high_idx_label, "High"], 2),
        "idx": int(high_pos),
    }
    return swing_low, swing_high


def get_historical_close_on_or_after(df: pd.DataFrame, target_dt: datetime) -> Optional[Dict[str, Any]]:
    """Fetch actual historical bar on or immediately after a completed cycle date."""
    target_date_str = target_dt.strftime("%Y-%m-%d")
    idx_dates = pd.to_datetime(df.index).tz_localize(None).strftime("%Y-%m-%d")
    matches = np.where(idx_dates >= target_date_str)[0]
    if len(matches) == 0:
        return None
    pos = int(matches[0])
    row = df.iloc[pos]
    o = clean_float(row["Open"], 2)
    c = clean_float(row["Close"], 2)
    color = "Green" if c >= o else "Red"
    return {
        "close": c,
        "open": o,
        "color": color,
        "actual_date": idx_dates[pos],
    }


def analyze_swing(
    df: pd.DataFrame,
    swing: Dict[str, Any],
    direction: str,  # "low" (Bottom-to-Top) or "high" (Top-to-Bottom)
    ltp: float,
    today_dt: datetime,
) -> Dict[str, Any]:
    """Compute Active Cycles, Post-Mortem Log, Sq9, Price-Time Squaring, and Post-Cycle Flip."""
    base_dt = datetime.strptime(swing["date"], "%Y-%m-%d")
    base_price = swing["price"]
    sq9 = calc_gann_sq9(base_price)

    cycles: Dict[str, Dict[str, Any]] = {}
    next_cycle_name = ""
    next_cycle_date = ""
    next_cycle_diff = 999999
    recent_completed_diff = -999999
    recent_completed_name = ""
    has_144_or_seasonal = False
    active_cycle_trigger = False

    for days, label in CYCLE_DAYS:
        raw_dt = base_dt + timedelta(days=days)
        c_dt = shift_to_weekday(raw_dt)
        c_date_str = c_dt.strftime("%Y-%m-%d")
        diff = (c_dt.date() - today_dt.date()).days
        seasonal = is_seasonal_date(c_dt)

        hist = None
        net_pts = 0.0
        net_pct = 0.0
        candle_color = ""
        close_price = None

        if diff < 0:
            hist = get_historical_close_on_or_after(df, c_dt)
            if hist:
                close_price = hist["close"]
                candle_color = hist["color"]
                net_pts = clean_float(close_price - base_price, 2)
                net_pct = clean_float(((close_price - base_price) / base_price) * 100.0 if base_price > 0 else 0.0, 2)
            if diff >= -2 and diff > recent_completed_diff:
                recent_completed_diff = diff
                recent_completed_name = label
        else:
            if diff < next_cycle_diff:
                next_cycle_diff = diff
                next_cycle_name = label
                next_cycle_date = c_date_str
            if diff <= 3:
                active_cycle_trigger = True
                if days == 144 or seasonal:
                    has_144_or_seasonal = True

        if diff == 0:
            active_cycle_trigger = True
            recent_completed_diff = 0
            recent_completed_name = label
            if days == 144 or seasonal:
                has_144_or_seasonal = True

        cycles[label] = {
            "days": days,
            "date": c_date_str,
            "diff": int(diff),
            "seasonal": seasonal,
            "is_master": days == 144,
            "close": close_price,
            "color": candle_color,
            "net_pts": net_pts,
            "net_pct": net_pct,
        }

    # Price-Time Squaring (1:1)
    elapsed_bars = max(0, (len(df) - 1) - swing["idx"])
    pts_move = abs(ltp - base_price)
    pct_move = (pts_move / base_price * 100.0) if base_price > 0 else 0.0
    gann_deg_move = abs(math.sqrt(max(ltp, 0.01)) - math.sqrt(max(base_price, 0.01))) * 180.0

    is_squared = False
    square_reason = ""
    if elapsed_bars >= 5:
        if abs(elapsed_bars - pct_move) <= 2.0:
            is_squared = True
            square_reason = f"{elapsed_bars} bars ≈ {pct_move:.1f}% move"
        elif abs(elapsed_bars - pts_move) <= max(2.0, base_price * 0.01):
            is_squared = True
            square_reason = f"{elapsed_bars} bars ≈ {pts_move:.1f} pts"
        elif abs(elapsed_bars - gann_deg_move) <= 5.0:
            is_squared = True
            square_reason = f"{elapsed_bars} bars ≈ {gann_deg_move:.1f}° Gann"

    # Post-Cycle Trend Flip (T+0 to T+2)
    trend_flip = False
    flip_signal = ""
    if recent_completed_diff in (-2, -1, 0):
        if direction == "low" and ltp < sq9["sell_below"]:
            trend_flip = True
            flip_signal = "FLIPPED TO BEARISH -> TAKE PUT SIDE"
        elif direction == "high" and ltp > sq9["buy_above"]:
            trend_flip = True
            flip_signal = "FLIPPED TO BULLISH -> TAKE CALL SIDE"

    # Bias Determination
    if trend_flip:
        bias = "BEARISH" if "BEARISH" in flip_signal else "BULLISH"
    elif ltp >= sq9["buy_above"]:
        bias = "BULLISH"
    elif ltp <= sq9["sell_below"]:
        bias = "BEARISH"
    else:
        bias = "BULLISH" if direction == "low" else "BEARISH"

    return {
        "base_date": swing["date"],
        "base_price": base_price,
        "direction": direction,
        "elapsed_bars": int(elapsed_bars),
        "gann_deg_move": clean_float(gann_deg_move, 1),
        "pts_move": clean_float(pts_move, 2),
        "pct_move": clean_float(pct_move, 2),
        "sq9": sq9,
        "cycles": cycles,
        "next_cycle": next_cycle_name,
        "next_date": next_cycle_date,
        "next_diff": int(next_cycle_diff) if next_cycle_diff != 999999 else 999,
        "is_squared": is_squared,
        "square_reason": square_reason,
        "trend_flip": trend_flip,
        "flip_signal": flip_signal,
        "recent_cycle": recent_completed_name,
        "bias": bias,
        "active_cycle_trigger": active_cycle_trigger,
        "has_144_or_seasonal": has_144_or_seasonal,
    }


def fetch_stock_df(symbol: str) -> Tuple[Optional[pd.DataFrame], float, float]:
    """Fetch 4y Daily OHLCV and patch latest bar with fast_info['last_price']."""
    ticker_sym = f"{symbol}.NS"
    try:
        tk = yf.Ticker(ticker_sym)
        df = tk.history(period="4y", interval="1d", auto_adjust=False)
        if df is None or df.empty:
            return None, 0.0, 0.0

        df = df.dropna(subset=["Close"]).copy()
        if df.empty:
            return None, 0.0, 0.0

        # Ensure index is timezone-naive
        if df.index.tz is not None:
            df.index = df.index.tz_convert(IST).tz_localize(None)

        prev_close = clean_float(df["Close"].iloc[-2], 2) if len(df) >= 2 else clean_float(df["Close"].iloc[-1], 2)
        ltp = clean_float(df["Close"].iloc[-1], 2)

        # Update latest bar using fast_info
        try:
            fi = tk.fast_info
            fast_ltp = fi.get("last_price") if hasattr(fi, "get") else getattr(fi, "last_price", None)
            if fast_ltp is not None and not math.isnan(float(fast_ltp)) and float(fast_ltp) > 0:
                ltp = clean_float(fast_ltp, 2)
                last_idx = df.index[-1]
                df.loc[last_idx, "Close"] = ltp
                if ltp > float(df.loc[last_idx, "High"]):
                    df.loc[last_idx, "High"] = ltp
                if ltp < float(df.loc[last_idx, "Low"]):
                    df.loc[last_idx, "Low"] = ltp
        except Exception:
            pass

        chg_pct = clean_float(((ltp - prev_close) / prev_close) * 100.0 if prev_close > 0 else 0.0, 2)
        return df, ltp, chg_pct
    except Exception as e:
        logger.warning(f"Failed fetching {ticker_sym}: {e}")
        return None, 0.0, 0.0


def fetch_sector_indices() -> Dict[str, Dict[str, Any]]:
    """Fetch 8 NSE Sector Indices for trend matching & overview cards."""
    sector_data: Dict[str, Dict[str, Any]] = {}
    for s_name, s_info in SECTORS.items():
        idx_sym = s_info["index"]
        try:
            tk = yf.Ticker(idx_sym)
            df = tk.history(period="1mo", interval="1d", auto_adjust=False)
            if df is not None and not df.empty:
                last_c = clean_float(df["Close"].iloc[-1], 2)
                prev_c = clean_float(df["Close"].iloc[-2], 2) if len(df) >= 2 else last_c
                sma5 = clean_float(df["Close"].tail(5).mean(), 2)
                chg_pct = clean_float(((last_c - prev_c) / prev_c) * 100.0 if prev_c > 0 else 0.0, 2)
                trend = "BULLISH" if last_c >= sma5 else "BEARISH"
                sector_data[s_name] = {
                    "index": idx_sym,
                    "price": last_c,
                    "chg_pct": chg_pct,
                    "trend": trend,
                    "count": len(s_info["stocks"]),
                }
            else:
                sector_data[s_name] = {
                    "index": idx_sym,
                    "price": 0.0,
                    "chg_pct": 0.0,
                    "trend": "NEUTRAL",
                    "count": len(s_info["stocks"]),
                }
        except Exception as e:
            logger.warning(f"Sector index error {idx_sym}: {e}")
            sector_data[s_name] = {
                "index": idx_sym,
                "price": 0.0,
                "chg_pct": 0.0,
                "trend": "NEUTRAL",
                "count": len(s_info["stocks"]),
            }
    return sector_data


def resample_ohlcv(df: pd.DataFrame, rule: str) -> pd.DataFrame:
    """Resample Daily OHLCV into Weekly ('W-FRI') or Monthly ('ME')."""
    agg_dict = {
        "Open": "first",
        "High": "max",
        "Low": "min",
        "Close": "last",
        "Volume": "sum",
    }
    cols = {k: v for k, v in agg_dict.items() if k in df.columns}
    resampled = df.resample(rule).agg(cols).dropna(subset=["Close"])
    return resampled


def send_telegram_alert(payload: Dict[str, Any]) -> None:
    """Send HTML summary alerts to Telegram using environment variables."""
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        logger.info("Telegram env vars not set; skipping alert.")
        return

    stocks = payload.get("stocks", [])
    flips = [s for s in stocks if s["daily"]["low"]["trend_flip"] or s["daily"]["high"]["trend_flip"]]
    squared = [s for s in stocks if s["daily"]["low"]["is_squared"] or s["daily"]["high"]["is_squared"]]
    high_stars = [s for s in stocks if s["stars"] >= 4]

    lines = [
        "<b>⚡ W.D. GANN CYCLE — LIVE UPDATE</b>",
        f"<i>{payload['updated_at']} IST | Loaded: {len(stocks)}/100</i>",
        "",
        f"🔄 <b>Post-Cycle Flips (T+0 to T+2):</b> {len(flips)}",
    ]
    for s in flips[:6]:
        sig = s["daily"]["low"]["flip_signal"] or s["daily"]["high"]["flip_signal"]
        lines.append(f"• <b>{s['symbol']}</b> (₹{s['ltp']}): {sig}")

    lines.append("")
    lines.append(f"⚡ <b>Price-Time Squared:</b> {len(squared)}")
    for s in squared[:6]:
        lines.append(f"• <b>{s['symbol']}</b> (₹{s['ltp']}) | {s['stars']}⭐ | {s['confluence']}")

    lines.append("")
    lines.append(f"🔥 <b>4★ / 5★ Setups:</b> {len(high_stars)}")
    for s in sorted(high_stars, key=lambda x: x["stars"], reverse=True)[:8]:
        lines.append(f"• <b>{s['symbol']}</b> ({s['stars']}⭐) | {s['primary_bias']} | Next: {s['daily']['low']['next_date']}")

    message = "\n".join(lines)
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        r = requests.post(
            url,
            json={"chat_id": chat_id, "text": message, "parse_mode": "HTML"},
            timeout=15,
        )
        if r.status_code == 200:
            logger.info("Telegram alert sent successfully.")
        else:
            logger.warning(f"Telegram API returned {r.status_code}: {r.text}")
    except Exception as e:
        logger.warning(f"Failed sending Telegram alert: {e}")


# ==============================================================================
# 3. MAIN ENGINE EXECUTION
# ==============================================================================
def main() -> None:
    start_time = time.time()
    today_dt = datetime.now(IST)
    logger.info("Starting W.D. GANN CYCLE Engine...")

    sector_data = fetch_sector_indices()
    all_stocks_output: List[Dict[str, Any]] = []
    skipped_tickers: List[str] = []

    total_expected = sum(len(v["stocks"]) for v in SECTORS.values())
    processed = 0

    for sector_name, s_info in SECTORS.items():
        sector_trend = sector_data.get(sector_name, {}).get("trend", "NEUTRAL")
        for sym in s_info["stocks"]:
            processed += 1
            logger.info(f"[{processed}/{total_expected}] Processing {sym} ({sector_name})...")
            df_daily, ltp, chg_pct = fetch_stock_df(sym)
            if df_daily is None or ltp <= 0:
                skipped_tickers.append(sym)
                logger.warning(f"Skipped {sym} due to missing/empty data.")
                continue

            tech = compute_technicals(df_daily)

            # Multi-timeframe resampling
            df_weekly = resample_ohlcv(df_daily, "W-FRI")
            df_monthly = resample_ohlcv(df_daily, "ME")

            # Dual Swings for D, W, M
            d_low_sw, d_high_sw = find_major_swings(df_daily, lookback_bars=180)
            w_low_sw, w_high_sw = find_major_swings(df_weekly, lookback_bars=104)
            m_low_sw, m_high_sw = find_major_swings(df_monthly, lookback_bars=36)

            daily_low = analyze_swing(df_daily, d_low_sw, "low", ltp, today_dt)
            daily_high = analyze_swing(df_daily, d_high_sw, "high", ltp, today_dt)

            weekly_low = analyze_swing(df_weekly, w_low_sw, "low", ltp, today_dt)
            weekly_high = analyze_swing(df_weekly, w_high_sw, "high", ltp, today_dt)

            monthly_low = analyze_swing(df_monthly, m_low_sw, "low", ltp, today_dt)
            monthly_high = analyze_swing(df_monthly, m_high_sw, "high", ltp, today_dt)

            # Multi-Timeframe Confluence Check
            d_active = daily_low["active_cycle_trigger"] or daily_high["active_cycle_trigger"] or daily_low["is_squared"] or daily_high["is_squared"]
            w_active = weekly_low["active_cycle_trigger"] or weekly_high["active_cycle_trigger"] or weekly_low["is_squared"] or weekly_high["is_squared"]
            m_active = monthly_low["active_cycle_trigger"] or monthly_high["active_cycle_trigger"] or monthly_low["is_squared"] or monthly_high["is_squared"]

            tf_hits = []
            if d_active:
                tf_hits.append("D")
            if w_active:
                tf_hits.append("W")
            if m_active:
                tf_hits.append("M")
            confluence = "+".join(tf_hits) if tf_hits else "NONE"
            confluence_count = len(tf_hits)

            # Primary Bias (prioritize trend flip, then daily low/high)
            if daily_low["trend_flip"]:
                primary_bias = "BEARISH"
            elif daily_high["trend_flip"]:
                primary_bias = "BULLISH"
            elif daily_low["next_diff"] <= daily_high["next_diff"]:
                primary_bias = daily_low["bias"]
            else:
                primary_bias = daily_high["bias"]

            # 5-Star Rating System
            stars = 0
            # 1. Cycle or Squared trigger
            if d_active or daily_low["trend_flip"] or daily_high["trend_flip"]:
                stars += 1
            # 2. 144 Master / Seasonal Confluence
            if daily_low["has_144_or_seasonal"] or daily_high["has_144_or_seasonal"]:
                stars += 1
            # 3. RVOL >= 1.5x
            if tech["rvol"] >= 1.5:
                stars += 1
            # 4. Parent Sector Trend Match
            if sector_trend == primary_bias:
                stars += 1
            # 5. 2+ or 3/3 Timeframe Confluence
            if confluence_count >= 2:
                stars += 1
            stars = max(1, min(5, stars)) if (d_active or w_active or m_active) else max(1, min(3, stars))

            # Last 60 Daily Candles for Chart Modal
            tail_60 = df_daily.tail(60)
            candles_60 = []
            for idx_dt, row in tail_60.iterrows():
                candles_60.append({
                    "d": pd.Timestamp(idx_dt).strftime("%Y-%m-%d"),
                    "o": clean_float(row["Open"], 2),
                    "h": clean_float(row["High"], 2),
                    "l": clean_float(row["Low"], 2),
                    "c": clean_float(row["Close"], 2),
                    "v": int(clean_float(row.get("Volume", 0), 0)),
                })

            all_stocks_output.append({
                "symbol": sym,
                "sector": sector_name,
                "sector_trend": sector_trend,
                "ltp": ltp,
                "chg_pct": chg_pct,
                "rsi": tech["rsi"],
                "atr": tech["atr"],
                "rvol": tech["rvol"],
                "stars": int(stars),
                "confluence": confluence,
                "confluence_count": int(confluence_count),
                "primary_bias": primary_bias,
                "daily": {"low": daily_low, "high": daily_high},
                "weekly": {"low": weekly_low, "high": weekly_high},
                "monthly": {"low": monthly_low, "high": monthly_high},
                "candles": candles_60,
            })

    payload = {
        "title": "W.D. GANN CYCLE",
        "updated_at": today_dt.strftime("%Y-%m-%d %H:%M:%S"),
        "loaded_count": len(all_stocks_output),
        "expected_count": total_expected,
        "skipped": skipped_tickers,
        "sectors": sector_data,
        "stocks": all_stocks_output,
    }

    output_path = "gann_data.json"
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, allow_nan=False, indent=None)

    elapsed = round(time.time() - start_time, 1)
    logger.info(f"Done! Wrote {output_path} ({len(all_stocks_output)}/{total_expected} stocks) in {elapsed}s.")
    if skipped_tickers:
        logger.warning(f"Skipped tickers: {skipped_tickers}")

    send_telegram_alert(payload)


if __name__ == "__main__":
    main()
