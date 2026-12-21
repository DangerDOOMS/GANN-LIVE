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

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("GANN_ENGINE")

IST = timezone(timedelta(hours=5, minutes=30))

# ==============================================================================
# 1. UPDATED 100 NSE F&O ELITE STOCKS & 8 SECTORS
# ==============================================================================
SECTORS: Dict[str, Dict[str, Any]] = {
    "Banking & Financials": {
        "index": "^NSEBANK",
        "stocks": [
            "HDFCBANK", "SBIN", "ICICIBANK", "AXISBANK", "KOTAKBANK",
            "INDUSINDBK", "PNB", "BANKBARODA", "CANBK", "IDFCFIRSTB",
            "FEDERALBNK", "AUBANK", "BAJFINANCE", "BAJAJFINSV", "JIOFIN",
            "SHRIRAMFIN", "CHOLAFIN", "MUTHOOTFIN", "MANAPPURAM", "ABCAPITAL",
            "LTF",
        ],
    },
    "Capital Markets & Broking": {
        "index": "^CNXFIN",
        "stocks": [
            "BSE", "CDSL", "MCX", "ANGELONE", "360ONE",
            "MOTILALOFS", "HDFCAMC", "KFINTECH", "POLICYBZR",
        ],
    },
    "IT, Tech & Digital": {
        "index": "^CNXIT",
        "stocks": [
            "INFY", "TCS", "HCLTECH", "WIPRO", "TECHM",
            "LTM", "PERSISTENT", "COFORGE", "TATAELXSI", "KPITTECH",
            "ETERNAL", "SWIGGY", "NYKAA", "NAUKRI", "PAYTM",
        ],
    },
    "Auto & Ancillaries": {
        "index": "^CNXAUTO",
        "stocks": [
            "TMPV", "M&M", "MARUTI", "BAJAJ-AUTO", "HEROMOTOCO",
            "EICHERMOT", "TVSMOTOR", "MOTHERSON",
        ],
    },
    "Pharma & Healthcare": {
        "index": "^CNXPHARMA",
        "stocks": [
            "SUNPHARMA", "CIPLA", "DRREDDY", "LUPIN", "LAURUSLABS",
            "GLENMARK", "AUROPHARMA", "DIVISLAB",
        ],
    },
    "Defence, Railways & Power": {
        "index": "^CNXENERGY",
        "stocks": [
            "HAL", "BEL", "BDL", "COCHINSHIP", "MAZDOCK",
            "RVNL", "BHEL", "PFC", "RECLTD", "TATAPOWER",
            "ADANIPOWER", "JSWENERGY", "SUZLON", "CGPOWER", "LT",
        ],
    },
    "Metals, Adani & Energy": {
        "index": "^CNXMETAL",
        "stocks": [
            "RELIANCE", "ADANIENT", "ADANIPORTS", "VEDL",
            "HINDALCO", "JSWSTEEL", "JINDALSTEL",
        ],
    },
    "Consumer, Retail & Realty": {
        "index": "^CNXFMCG",
        "stocks": [
            "ASIANPAINT", "ULTRACEMCO", "TITAN", "KALYANKJIL", "TRENT",
            "DMART", "VBL", "VOLTAS", "DIXON", "POLYCAB",
            "DLF", "GODREJPROP", "OBEROIRLTY", "LODHA", "BHARTIARTL",
            "INDIGO", "INDHOTEL",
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

def clean_float(val: Any, decimals: int = 2) -> float:
    try:
        f = float(val)
        if math.isnan(f) or math.isinf(f):
            return 0.0
        return round(f, decimals)
    except (ValueError, TypeError):
        return 0.0

def shift_to_weekday(dt: datetime) -> datetime:
    if dt.weekday() == 5:
        return dt + timedelta(days=2)
    if dt.weekday() == 6:
        return dt + timedelta(days=1)
    return dt

def is_seasonal_date(dt: datetime) -> bool:
    return (dt.month, dt.day) in SEASONAL_DATES

def calc_gann_sq9(base_price: float) -> Dict[str, Any]:
    base = max(clean_float(base_price, 4), 0.01)
    sqrt_base = math.sqrt(base)
    angles = [45, 90, 135, 180, 270, 360]
    upside, downside = {}, {}
    for deg in angles:
        step = deg / 180.0
        upside[str(deg)] = clean_float((sqrt_base + step) ** 2, 2)
        d_root = sqrt_base - step
        downside[str(deg)] = clean_float((d_root ** 2) if d_root > 0 else 0.0, 2)
    return {"buy_above": upside["45"], "sell_below": downside["45"], "upside": upside, "downside": downside}

def compute_technicals(df: pd.DataFrame) -> Dict[str, float]:
    if df is None or len(df) < 15:
        return {"rsi": 50.0, "atr": 0.0, "rvol": 1.0}
    close = df["Close"].astype(float)
    high = df["High"].astype(float)
    low = df["Low"].astype(float)
    vol = df["Volume"].astype(float) if "Volume" in df.columns else pd.Series(1.0, index=df.index)
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)
    avg_gain = gain.ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    rsi = clean_float((100 - (100 / (1 + rs))).iloc[-1], 2)
    prev_close = close.shift(1)
    tr = pd.concat([high - low, (high - prev_close).abs(), (low - prev_close).abs()], axis=1).max(axis=1)
    atr = clean_float(tr.ewm(alpha=1 / 14, min_periods=14, adjust=False).mean().iloc[-1], 2)
    rvol = clean_float(vol.iloc[-1] / vol.iloc[-11:-1].mean(), 2) if len(vol) >= 11 and vol.iloc[-11:-1].mean() > 0 else 1.0
    return {"rsi": rsi, "atr": atr, "rvol": rvol}

def find_major_swings(df: pd.DataFrame, lookback_bars: int = 120) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    if df is None or len(df) < 10:
        last_dt = datetime.now(IST).strftime("%Y-%m-%d")
        return {"date": last_dt, "price": 0.0, "idx": 0}, {"date": last_dt, "price": 0.0, "idx": 0}
    sub = df.iloc[-lookback_bars:] if len(df) > lookback_bars else df
    search_sub = sub.iloc[:-5] if len(sub) > 15 else sub
    low_lbl = search_sub["Low"].idxmin()
    high_lbl = search_sub["High"].idxmax()
    low_pos = df.index.get_loc(low_lbl)
    high_pos = df.index.get_loc(high_lbl)
    if isinstance(low_pos, slice): low_pos = low_pos.start
    if isinstance(high_pos, slice): high_pos = high_pos.start
    return (
        {"date": pd.Timestamp(low_lbl).strftime("%Y-%m-%d"), "price": clean_float(df.loc[low_lbl, "Low"], 2), "idx": int(low_pos)},
        {"date": pd.Timestamp(high_lbl).strftime("%Y-%m-%d"), "price": clean_float(df.loc[high_lbl, "High"], 2), "idx": int(high_pos)},
    )

def get_historical_close_on_or_after(df: pd.DataFrame, target_dt: datetime) -> Optional[Dict[str, Any]]:
    target_date_str = target_dt.strftime("%Y-%m-%d")
    idx_dates = pd.to_datetime(df.index).tz_localize(None).strftime("%Y-%m-%d")
    matches = np.where(idx_dates >= target_date_str)[0]
    if len(matches) == 0:
        return None
    pos = int(matches[0])
    row = df.iloc[pos]
    o = clean_float(row["Open"], 2)
    c = clean_float(row["Close"], 2)
    return {"close": c, "open": o, "color": "Green" if c >= o else "Red", "actual_date": idx_dates[pos]}

def analyze_swing(df: pd.DataFrame, swing: Dict[str, Any], direction: str, ltp: float, today_dt: datetime) -> Dict[str, Any]:
    base_dt = datetime.strptime(swing["date"], "%Y-%m-%d")
    base_price = swing["price"]
    sq9 = calc_gann_sq9(base_price)
    cycles = {}
    next_cycle_name = next_cycle_date = recent_completed_name = ""
    next_cycle_diff = 999999
    recent_completed_diff = -999999
    has_144_or_seasonal = active_cycle_trigger = False

    for days, label in CYCLE_DAYS:
        c_dt = shift_to_weekday(base_dt + timedelta(days=days))
        c_date_str = c_dt.strftime("%Y-%m-%d")
        diff = (c_dt.date() - today_dt.date()).days
        seasonal = is_seasonal_date(c_dt)
        close_price = None
        candle_color = ""
        net_pts = net_pct = 0.0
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
                next_cycle_diff, next_cycle_name, next_cycle_date = diff, label, c_date_str
            if diff <= 3:
                active_cycle_trigger = True
                if days == 144 or seasonal:
                    has_144_or_seasonal = True
        if diff == 0:
            active_cycle_trigger = True
            recent_completed_diff, recent_completed_name = 0, label
            if days == 144 or seasonal:
                has_144_or_seasonal = True
        cycles[label] = {
            "days": days, "date": c_date_str, "diff": int(diff), "seasonal": seasonal,
            "is_master": days == 144, "close": close_price, "color": candle_color,
            "net_pts": net_pts, "net_pct": net_pct,
        }

    elapsed_bars = max(0, (len(df) - 1) - swing["idx"])
    pts_move = abs(ltp - base_price)
    pct_move = (pts_move / base_price * 100.0) if base_price > 0 else 0.0
    gann_deg_move = abs(math.sqrt(max(ltp, 0.01)) - math.sqrt(max(base_price, 0.01))) * 180.0
    is_squared = False
    square_reason = ""
    if elapsed_bars >= 5:
        if abs(elapsed_bars - pct_move) <= 2.0:
            is_squared, square_reason = True, f"{elapsed_bars} bars ≈ {pct_move:.1f}% move"
        elif abs(elapsed_bars - pts_move) <= max(2.0, base_price * 0.01):
            is_squared, square_reason = True, f"{elapsed_bars} bars ≈ {pts_move:.1f} pts"
        elif abs(elapsed_bars - gann_deg_move) <= 5.0:
            is_squared, square_reason = True, f"{elapsed_bars} bars ≈ {gann_deg_move:.1f}° Gann"

    trend_flip = False
    flip_signal = ""
    if recent_completed_diff in (-2, -1, 0):
        if direction == "low" and ltp < sq9["sell_below"]:
            trend_flip, flip_signal = True, "FLIPPED TO BEARISH -> TAKE PUT SIDE"
        elif direction == "high" and ltp > sq9["buy_above"]:
            trend_flip, flip_signal = True, "FLIPPED TO BULLISH -> TAKE CALL SIDE"

    if trend_flip:
        bias = "BEARISH" if "BEARISH" in flip_signal else "BULLISH"
    elif ltp >= sq9["buy_above"]:
        bias = "BULLISH"
    elif ltp <= sq9["sell_below"]:
        bias = "BEARISH"
    else:
        bias = "BULLISH" if direction == "low" else "BEARISH"

    return {
        "base_date": swing["date"], "base_price": base_price, "direction": direction,
        "elapsed_bars": int(elapsed_bars), "gann_deg_move": clean_float(gann_deg_move, 1),
        "pts_move": clean_float(pts_move, 2), "pct_move": clean_float(pct_move, 2),
        "sq9": sq9, "cycles": cycles, "next_cycle": next_cycle_name, "next_date": next_cycle_date,
        "next_diff": int(next_cycle_diff) if next_cycle_diff != 999999 else 999,
        "is_squared": is_squared, "square_reason": square_reason, "trend_flip": trend_flip,
        "flip_signal": flip_signal, "recent_cycle": recent_completed_name, "bias": bias,
        "active_cycle_trigger": active_cycle_trigger, "has_144_or_seasonal": has_144_or_seasonal,
    }

def fetch_stock_df(symbol: str) -> Tuple[Optional[pd.DataFrame], float, float]:
    ticker_sym = f"{symbol}.NS"
    try:
        tk = yf.Ticker(ticker_sym)
        df = tk.history(period="4y", interval="1d", auto_adjust=False)
        if df is None or df.empty:
            return None, 0.0, 0.0
        df = df.dropna(subset=["Close"]).copy()
        if df.empty:
            return None, 0.0, 0.0
        if df.index.tz is not None:
            df.index = df.index.tz_convert(IST).tz_localize(None)
        prev_close = clean_float(df["Close"].iloc[-2], 2) if len(df) >= 2 else clean_float(df["Close"].iloc[-1], 2)
        ltp = clean_float(df["Close"].iloc[-1], 2)
        try:
            fi = tk.fast_info
            fast_ltp = fi.get("last_price") if hasattr(fi, "get") else getattr(fi, "last_price", None)
            if fast_ltp is not None and not math.isnan(float(fast_ltp)) and float(fast_ltp) > 0:
                ltp = clean_float(fast_ltp, 2)
                last_idx = df.index[-1]
                df.loc[last_idx, "Close"] = ltp
                if ltp > float(df.loc[last_idx, "High"]): df.loc[last_idx, "High"] = ltp
                if ltp < float(df.loc[last_idx, "Low"]): df.loc[last_idx, "Low"] = ltp
        except Exception:
            pass
        chg_pct = clean_float(((ltp - prev_close) / prev_close) * 100.0 if prev_close > 0 else 0.0, 2)
        return df, ltp, chg_pct
    except Exception as e:
        logger.warning(f"Failed fetching {ticker_sym}: {e}")
        return None, 0.0, 0.0

def fetch_sector_indices() -> Dict[str, Dict[str, Any]]:
    sector_data = {}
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
                sector_data[s_name] = {"index": idx_sym, "price": last_c, "chg_pct": chg_pct, "trend": "BULLISH" if last_c >= sma5 else "BEARISH", "count": len(s_info["stocks"])}
            else:
                sector_data[s_name] = {"index": idx_sym, "price": 0.0, "chg_pct": 0.0, "trend": "NEUTRAL", "count": len(s_info["stocks"])}
        except Exception:
            sector_data[s_name] = {"index": idx_sym, "price": 0.0, "chg_pct": 0.0, "trend": "NEUTRAL", "count": len(s_info["stocks"])}
    return sector_data

def resample_ohlcv(df: pd.DataFrame, rule: str) -> pd.DataFrame:
    agg_dict = {"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"}
    cols = {k: v for k, v in agg_dict.items() if k in df.columns}
    return df.resample(rule).agg(cols).dropna(subset=["Close"])

def send_telegram_alert(payload: Dict[str, Any]) -> None:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        return
    stocks = payload.get("stocks", [])
    flips = [s for s in stocks if s["daily"]["low"]["trend_flip"] or s["daily"]["high"]["trend_flip"]]
    squared = [s for s in stocks if s["daily"]["low"]["is_squared"] or s["daily"]["high"]["is_squared"]]
    high_stars = [s for s in stocks if s["stars"] >= 4]
    lines = ["<b>⚡ W.D. GANN CYCLE — LIVE UPDATE</b>", f"<i>{payload['updated_at']} IST | Loaded: {len(stocks)}/{payload['expected_count']}</i>", "", f"🔄 <b>Post-Cycle Flips (T+0 to T+2):</b> {len(flips)}"]
    for s in flips[:6]:
        sig = s["daily"]["low"]["flip_signal"] or s["daily"]["high"]["flip_signal"]
        lines.append(f"• <b>{s['symbol']}</b> (₹{s['ltp']}): {sig}")
    lines.append(f"\n⚡ <b>Price-Time Squared:</b> {len(squared)}")
    for s in squared[:6]:
        lines.append(f"• <b>{s['symbol']}</b> (₹{s['ltp']}) | {s['stars']}⭐ | {s['confluence']}")
    lines.append(f"\n🔥 <b>4★ / 5★ Setups:</b> {len(high_stars)}")
    for s in sorted(high_stars, key=lambda x: x["stars"], reverse=True)[:8]:
        lines.append(f"• <b>{s['symbol']}</b> ({s['stars']}⭐) | {s['primary_bias']} | Next: {s['daily']['low']['next_date']}")
    try:
        requests.post(f"https://api.telegram.org/bot{token}/sendMessage", json={"chat_id": chat_id, "text": "\n".join(lines)[:4000], "parse_mode": "HTML"}, timeout=15)
    except Exception as e:
        logger.warning(f"Telegram error: {e}")

def main() -> None:
    start_time = time.time()
    today_dt = datetime.now(IST)
    sector_data = fetch_sector_indices()
    all_stocks_output, skipped_tickers = [], []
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
                continue
            tech = compute_technicals(df_daily)
            df_weekly = resample_ohlcv(df_daily, "W-FRI")
            df_monthly = resample_ohlcv(df_daily, "ME")
            d_low_sw, d_high_sw = find_major_swings(df_daily, 180)
            w_low_sw, w_high_sw = find_major_swings(df_weekly, 104)
            m_low_sw, m_high_sw = find_major_swings(df_monthly, 36)
            daily_low = analyze_swing(df_daily, d_low_sw, "low", ltp, today_dt)
            daily_high = analyze_swing(df_daily, d_high_sw, "high", ltp, today_dt)
            weekly_low = analyze_swing(df_weekly, w_low_sw, "low", ltp, today_dt)
            weekly_high = analyze_swing(df_weekly, w_high_sw, "high", ltp, today_dt)
            monthly_low = analyze_swing(df_monthly, m_low_sw, "low", ltp, today_dt)
            monthly_high = analyze_swing(df_monthly, m_high_sw, "high", ltp, today_dt)
            d_active = daily_low["active_cycle_trigger"] or daily_high["active_cycle_trigger"] or daily_low["is_squared"] or daily_high["is_squared"]
            w_active = weekly_low["active_cycle_trigger"] or weekly_high["active_cycle_trigger"] or weekly_low["is_squared"] or weekly_high["is_squared"]
            m_active = monthly_low["active_cycle_trigger"] or monthly_high["active_cycle_trigger"] or monthly_low["is_squared"] or monthly_high["is_squared"]
            tf_hits = [k for k, v in [("D", d_active), ("W", w_active), ("M", m_active)] if v]
            confluence = "+".join(tf_hits) if tf_hits else "NONE"
            confluence_count = len(tf_hits)
            if daily_low["trend_flip"]: primary_bias = "BEARISH"
            elif daily_high["trend_flip"]: primary_bias = "BULLISH"
            elif daily_low["next_diff"] <= daily_high["next_diff"]: primary_bias = daily_low["bias"]
            else: primary_bias = daily_high["bias"]
            stars = 0
            if d_active or daily_low["trend_flip"] or daily_high["trend_flip"]: stars += 1
            if daily_low["has_144_or_seasonal"] or daily_high["has_144_or_seasonal"]: stars += 1
            if tech["rvol"] >= 1.5: stars += 1
            if sector_trend == primary_bias: stars += 1
            if confluence_count >= 2: stars += 1
            stars = max(1, min(5, stars)) if (d_active or w_active or m_active) else max(1, min(3, stars))
            candles_60 = [
                {"d": pd.Timestamp(i).strftime("%Y-%m-%d"), "o": clean_float(r["Open"], 2), "h": clean_float(r["High"], 2), "l": clean_float(r["Low"], 2), "c": clean_float(r["Close"], 2), "v": int(clean_float(r.get("Volume", 0), 0))}
                for i, r in df_daily.tail(60).iterrows()
            ]
            all_stocks_output.append({
                "symbol": sym, "sector": sector_name, "sector_trend": sector_trend, "ltp": ltp, "chg_pct": chg_pct,
                "rsi": tech["rsi"], "atr": tech["atr"], "rvol": tech["rvol"], "stars": int(stars),
                "confluence": confluence, "confluence_count": int(confluence_count), "primary_bias": primary_bias,
                "daily": {"low": daily_low, "high": daily_high}, "weekly": {"low": weekly_low, "high": weekly_high},
                "monthly": {"low": monthly_low, "high": monthly_high}, "candles": candles_60,
            })
    payload = {
        "title": "W.D. GANN CYCLE", "updated_at": today_dt.strftime("%Y-%m-%d %H:%M:%S"),
        "loaded_count": len(all_stocks_output), "expected_count": total_expected,
        "skipped": skipped_tickers, "sectors": sector_data, "stocks": all_stocks_output,
    }
    with open("gann_data.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, allow_nan=False, indent=None)
    logger.info(f"Done in {round(time.time() - start_time, 1)}s.")
    send_telegram_alert(payload)

if __name__ == "__main__":
    main()
