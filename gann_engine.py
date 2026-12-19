import os
import json
import math
import time
import requests
import numpy as np
import pandas as pd
import yfinance as yf
from datetime import datetime, timedelta
import pytz

IST = pytz.timezone('Asia/Kolkata')
NOW = datetime.now(IST)

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")

UNIVERSE = {
    "Banking & Finance": [
        "HDFCBANK", "ICICIBANK", "SBIN", "AXISBANK", "KOTAKBANK",
        "INDUSINDBK", "BANKBARODA", "PNB", "CANBK", "IDFCFIRSTB",
        "FEDERALBNK", "AUBANK", "BANDHANBNK", "RBLBANK", "BAJFINANCE",
        "BAJAJFINSV", "CHOLAFIN", "SHRIRAMFIN", "SBILIFE", "HDFCLIFE"
    ],
    "IT & Tech": [
        "TCS", "INFY", "WIPRO", "HCLTECH", "TECHM", "LTIM",
        "PERSISTENT", "COFORGE", "MPHASIS", "OFSS", "TATAELXSI", "KPITTECH"
    ],
    "Energy & Power": [
        "RELIANCE", "ONGC", "BPCL", "IOC", "GAIL", "NTPC",
        "POWERGRID", "COALINDIA", "TATAPOWER", "ADANIGREEN", "ADANIPORTS", "PETRONET"
    ],
    "Auto & Mobility": [
        "TMPV", "M&M", "MARUTI", "BAJAJ-AUTO", "EICHERMOT", "HEROMOTOCO",
        "TVSMOTOR", "ASHOKLEY", "MOTHERSON", "BALKRISIND", "BHARATFORG", "EXIDEIND"
    ],
    "Pharma & Healthcare": [
        "SUNPHARMA", "CIPLA", "DRREDDY", "DIVISLAB", "LUPIN", "AUROPHARMA",
        "TORNTPHARM", "ALKEM", "BIOCON", "LAURUSLABS", "APOLLOHOSP", "MAXHEALTH"
    ],
    "Metals & Mining": [
        "TATASTEEL", "HINDALCO", "JSWSTEEL", "VEDL", "JINDALSTEL",
        "NMDC", "SAIL", "NATIONALUM", "HINDCOPPER", "APLAPOLLO"
    ],
    "FMCG & Consumer": [
        "ITC", "HINDUNILVR", "NESTLEIND", "BRITANNIA", "DABUR", "MARICO",
        "GODREJCP", "COLPAL", "TATACONSUM", "ETERNAL", "TITAN", "TRENT"
    ],
    "Telecom & Infra": [
        "BHARTIARTL", "LT", "ULTRACEMCO", "GRASIM", "AMBUJACEM",
        "ACC", "SIEMENS", "ABB", "HAVELLS", "INDUSTOWER"
    ]
}

SECTOR_INDICES = {
    "Banking & Finance": "^NSEBANK",
    "IT & Tech": "^CNXIT",
    "Energy & Power": "^CNXENERGY",
    "Auto & Mobility": "^CNXAUTO",
    "Pharma & Healthcare": "^CNXPHARMA",
    "Metals & Mining": "^CNXMETAL",
    "FMCG & Consumer": "^CNXFMCG",
    "Telecom & Infra": "^CNXINFRA"
}

CYCLES = [45, 60, 89, 90, 120, 144, 180, 270, 360]
SOLSTICE_DATES = [(3, 21), (6, 21), (9, 23), (12, 22)]

def safe_num(val, default=0.0):
    try:
        v = float(val)
        if math.isnan(v) or math.isinf(v):
            return default
        return v
    except Exception:
        return default

def next_trading_day(dt):
    while dt.weekday() >= 5:
        dt += timedelta(days=1)
    return dt

def is_universal_gann_date(dt):
    for m, d in SOLSTICE_DATES:
        sd = next_trading_day(datetime(dt.year, m, d))
        if abs((dt.date() - sd.date()).days) <= 1:
            return True
    if dt.day in:
        return True
    return False

def gann_sq9(price):
    p = max(1.0, safe_num(price, 100.0))
    r = math.sqrt(p)
    degs = [45, 90, 135, 180, 270, 360]
    res = {
        "buy_above": round((r + 0.25) ** 2, 2),
        "sell_below": round(max(0.05, (r - 0.25) ** 2), 2)
    }
    for d in degs:
        step = d / 180.0
        res[f"up_{d}"] = round((r + step) ** 2, 2)
        res[f"dn_{d}"] = round(max(0.05, (r - step) ** 2), 2)
    return res

def calc_tech(df):
    c = df['Close'].ffill()
    h = df['High'].ffill()
    l = df['Low'].ffill()
    v = df['Volume'].fillna(0)

    delta = c.diff()
    gain = delta.clip(lower=0).rolling(14).mean()
    loss = (-delta.clip(upper=0)).rolling(14).mean()

    lg = safe_num(gain.iloc[-1], 0.0)
    ll = safe_num(loss.iloc[-1], 0.0)
    if ll == 0:
        rsi = 100.0 if lg > 0 else 50.0
    else:
        rsi = 100.0 - (100.0 / (1.0 + (lg / ll)))

    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    atr = safe_num(tr.rolling(14).mean().iloc[-1], 0.0)

    avg_v = safe_num(v.iloc[-11:-1].mean(), 0.0)
    last_v = safe_num(v.iloc[-1], 0.0)
    rvol = (last_v / avg_v) if avg_v > 0 else 1.0

    return round(safe_num(rvol, 1.0), 2), round(safe_num(rsi, 50.0), 1), round(safe_num(atr, 0.0), 2)

def fetch_stock_data(sym):
    ticker_str = f"{sym}.NS"
    for attempt in range(3):
        try:
            tk = yf.Ticker(ticker_str)
            df = tk.history(period="4y", interval="1d", auto_adjust=False)
            if df is not None and len(df) >= 15:
                df.index = pd.to_datetime(df.index).tz_localize(None)
                try:
                    fi = tk.fast_info
                    lp = safe_num(fi.get('lastPrice') or fi.get('last_price'), 0.0)
                    if lp > 0:
                        df.iloc[-1, df.columns.get_loc('Close')] = lp
                        if lp > df.iloc[-1]['High']:
                            df.iloc[-1, df.columns.get_loc('High')] = lp
                        if lp < df.iloc[-1]['Low']:
                            df.iloc[-1, df.columns.get_loc('Low')] = lp
                except Exception:
                    pass
                return df
        except Exception:
            time.sleep(0.6)
    return None

def build_swing_side(df, lookback, side_type, ltp, chg_pct, sec_trend):
    sub = df.tail(lookback)
    if side_type == "LOW":
        idx = sub['Low'].idxmin()
        base_price = round(safe_num(sub.loc[idx, 'Low'], ltp), 2)
    else:
        idx = sub['High'].idxmax()
        base_price = round(safe_num(sub.loc[idx, 'High'], ltp), 2)

    base_dt = pd.Timestamp(idx).to_pydatetime().replace(tzinfo=None)
    today_naive = NOW.replace(tzinfo=None)
    levels = gann_sq9(base_price)

    cycle_details = {}
    next_cycle = "360d+"
    next_date = "-"
    next_date_iso = "2099-12-31"
    days_left = 999
    is_144_due = False
    is_seasonal_due = False
    flip_signal = None

    for c in CYCLES:
        tdt = next_trading_day(base_dt + timedelta(days=c))
        diff = (tdt.date() - today_naive.date()).days
        label = "89d Fibo" if c == 89 else ("144d MASTER" if c == 144 else f"{c}d")

        if diff < 0:
            near_idx = df.index.get_indexer([pd.Timestamp(tdt)], method='nearest')[0]
            if 0 <= near_idx < len(df):
                row = df.iloc[near_idx]
                c_close = round(safe_num(row['Close'], ltp), 2)
                c_open = round(safe_num(row['Open'], c_close), 2)
                pts = round(c_close - base_price, 2)
                pct = round((pts / base_price) * 100, 2) if base_price > 0 else 0.0
                cycle_details[str(c)] = {
                    "date": tdt.strftime("%d-%b-%y"),
                    "done": True,
                    "close": c_close,
                    "candle": "Green" if c_close >= c_open else "Red",
                    "pts": pts,
                    "pct": pct
                }
                if -2 <= diff <= -1:
                    if side_type == "LOW" and ltp < levels["sell_below"]:
                        flip_signal = "FLIPPED TO BEARISH -> TAKE PUT SIDE"
                    elif side_type == "HIGH" and ltp > levels["buy_above"]:
                        flip_signal = "FLIPPED TO BULLISH -> TAKE CALL SIDE"
            else:
                cycle_details[str(c)] = {"date": tdt.strftime("%d-%b-%y"), "done": False}
        else:
            cycle_details[str(c)] = {"date": tdt.strftime("%d-%b-%y"), "done": False}
            if diff == 0:
                if side_type == "LOW" and ltp < levels["sell_below"]:
                    flip_signal = "T+0 BEARISH FLIP -> TAKE PUT SIDE"
                elif side_type == "HIGH" and ltp > levels["buy_above"]:
                    flip_signal = "T+0 BULLISH FLIP -> TAKE CALL SIDE"
            if diff < days_left:
                days_left = diff
                next_cycle = label
                next_date = tdt.strftime("%d-%b-%y")
                next_date_iso = tdt.strftime("%Y-%m-%d")
                is_144_due = (c == 144)
                is_seasonal_due = is_universal_gann_date(tdt)

    bars = max(1, len(df.loc[idx:]) - 1)
    pts_move = abs(ltp - base_price)
    pct_move = (pts_move / base_price) * 100 if base_price > 0 else 0.0
    gann_deg_moved = abs(math.sqrt(max(1.0, ltp)) - math.sqrt(max(1.0, base_price))) * 180.0
    is_squared = (bars >= 8) and (
        abs(pct_move - bars) <= 1.2 or
        abs(gann_deg_moved - bars) <= 3.0 or
        abs(pts_move - bars) <= max(2.0, bars * 0.03)
    )

    if side_type == "LOW":
        next_bias = "BEARISH" if (flip_signal or ltp < levels["sell_below"]) else "BULLISH"
    else:
        next_bias = "BULLISH" if (flip_signal or ltp > levels["buy_above"]) else "BEARISH"

    return {
        "swing_type": side_type,
        "base_date": base_dt.strftime("%Y-%m-%d"),
        "base_price": base_price,
        "ltp": ltp,
        "chg_pct": chg_pct,
        "next_cycle": next_cycle,
        "next_date": next_date,
        "next_date_iso": next_date_iso,
        "days_left": days_left,
        "next_bias": next_bias,
        "is_144_due": is_144_due,
        "is_seasonal_due": is_seasonal_due,
        "is_squared": is_squared,
        "flip_signal": flip_signal,
        "cycles": cycle_details,
        "levels": levels
    }

def send_telegram(msg):
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        return
    url = f"https://telegram.org{TELEGRAM_BOT_TOKEN}/sendMessage"
    try:
        requests.post(url, json={"chat_id": TELEGRAM_CHAT_ID, "text": msg, "parse_mode": "HTML"}, timeout=15)
    except Exception:
        pass

def main():
    sectors_data = {}
    for sec, idx in SECTOR_INDICES.items():
        try:
            sdf = yf.Ticker(idx).history(period="3mo", interval="1d", auto_adjust=False)
            if len(sdf) >= 20:
                sma20 = safe_num(sdf['Close'].rolling(20).mean().iloc[-1], 0.0)
                ltp = safe_num(sdf['Close'].iloc[-1], 0.0)
                prev = safe_num(sdf['Close'].iloc[-2], ltp)
