import os
import json
import math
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

TICKER_ALIASES = {
    "TMPV": ["TMPV.NS", "TATAMOTORS.NS"],
    "ETERNAL": ["ETERNAL.NS", "ZOMATO.NS"],
    "BAJAJ-AUTO": ["BAJAJ-AUTO.NS"]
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

def safe_num(val, default=0.0):
    try:
        if isinstance(val, pd.Series):
            val = val.iloc[-1]
        v = float(val)
        return default if (math.isnan(v) or math.isinf(v)) else v
    except Exception:
        return default

def next_trading_day(dt):
    while dt.weekday() >= 5:
        dt += timedelta(days=1)
    return dt

def gann_sq9(price):
    r = math.sqrt(max(0.05, price))
    degs = [45, 90, 135, 180, 270, 360]
    res = {
        "buy_above": round((r + 0.25) ** 2, 2),
        "sell_below": round((r - 0.25) ** 2, 2)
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

    last_gain = safe_num(gain.iloc[-1], 0.0)
    last_loss = safe_num(loss.iloc[-1], 0.0)

    if last_loss == 0:
        rsi = 100.0 if last_gain > 0 else 50.0
    else:
        rs = last_gain / last_loss
        rsi = 100.0 - (100.0 / (1.0 + rs))

    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    atr = safe_num(tr.rolling(14).mean().iloc[-1], 0.0)

    avg_v = safe_num(v.iloc[-11:-1].mean(), 0.0)
    last_v = safe_num(v.iloc[-1], 0.0)
    rvol = (last_v / avg_v) if avg_v > 0 else 1.0

    return round(safe_num(rvol, 1.0), 2), round(safe_num(rsi, 50.0), 1), round(safe_num(atr, 0.0), 2)

def fetch_df(sym):
    for t in TICKER_ALIASES.get(sym, [f"{sym}.NS"]):
        try:
            df = yf.download(t, period="4y", interval="1d", progress=False, auto_adjust=True)
            if isinstance(df.columns, pd.MultiIndex):
                df.columns = df.columns.get_level_values(0)
            if df is not None and len(df) > 60:
                df = df.dropna(subset=['Close', 'High', 'Low'])
                if len(df) > 60:
                    return df
        except Exception:
            pass
    return None

def analyze_tf(df, lookback):
    sub = df.tail(lookback)
    low_idx = sub['Low'].idxmin()
    high_idx = sub['High'].idxmax()

    if low_idx >= high_idx:
        swing_type = "LOW"
        base_dt = pd.Timestamp(low_idx).to_pydatetime().replace(tzinfo=None)
        base_price = round(safe_num(sub.loc[low_idx, 'Low'], 1.0), 2)
    else:
        swing_type = "HIGH"
        base_dt = pd.Timestamp(high_idx).to_pydatetime().replace(tzinfo=None)
        base_price = round(safe_num(sub.loc[high_idx, 'High'], 1.0), 2)

    ltp = round(safe_num(df['Close'].iloc[-1], base_price), 2)
    prev = round(safe_num(df['Close'].iloc[-2], ltp), 2)
    chg_pct = round(((ltp - prev) / prev) * 100, 2) if prev > 0 else 0.0
    today_naive = NOW.replace(tzinfo=None)

    cycle_dates = {}
    next_cycle = "360d+"
    next_date = "-"
    days_left = 999
    completed = []

    for c in CYCLES:
        tdt = next_trading_day(base_dt + timedelta(days=c))
        diff = (tdt.date() - today_naive.date()).days
        label = "89d Fibo" if c == 89 else ("144d MASTER" if c == 144 else f"{c}d")
        cycle_dates[str(c)] = tdt.strftime("%d-%b-%y")

        if diff < 0:
            idx = df.index.get_indexer([pd.Timestamp(tdt)], method='nearest')[0]
            if 0 <= idx < len(df):
                row = df.iloc[idx]
                c_close = round(safe_num(row['Close'], base_price), 2)
                c_open = round(safe_num(row['Open'], c_close), 2)
                pts = round(c_close - base_price, 2)
                pct = round((pts / base_price) * 100, 2) if base_price > 0 else 0.0
                completed.append({
                    "cycle": label,
                    "date": tdt.strftime("%d-%b-%y"),
                    "close": c_close,
                    "candle": "Green" if c_close >= c_open else "Red",
                    "pts": pts,
                    "pct": pct
                })
        elif diff < days_left:
            days_left = diff
            next_cycle = label
            next_date = tdt.strftime("%d-%b-%y")

    bars = max(0, len(df.loc[base_dt:]) - 1)
    pts_move = abs(ltp - base_price)
    pct_move = (pts_move / base_price) * 100 if base_price > 0 else 0.0
    is_squared = (bars > 10) and (abs(pts_move - bars) <= max(2.0, bars * 0.03) or abs(pct_move - bars) <= 1.0)

    levels = gann_sq9(base_price)
    t1_signal = None
    if completed:
        last_c = datetime.strptime(completed[-1]["date"], "%d-%b-%y").date()
        if 1 <= (today_naive.date() - last_c).days <= 2:
            if ltp > levels["buy_above"]:
                t1_signal = "BULLISH ACTIVATED"
            elif ltp < levels["sell_below"]:
                t1_signal = "BEARISH ACTIVATED"

    return {
        "swing_type": swing_type,
        "base_date": base_dt.strftime("%Y-%m-%d"),
        "base_price": base_price,
        "ltp": ltp,
        "chg_pct": chg_pct,
        "next_cycle": next_cycle,
        "next_date": next_date,
        "days_left": days_left,
        "is_squared": is_squared,
        "t1_signal": t1_signal,
        "cycle_dates": cycle_dates,
        "levels": levels,
        "completed": completed[-2:]
    }

def send_telegram(msg):
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        return
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    try:
        requests.post(url, json={"chat_id": TELEGRAM_CHAT_ID, "text": msg, "parse_mode": "HTML"}, timeout=15)
    except Exception:
        pass

def main():
    sectors_data = {}
    for sec, idx in SECTOR_INDICES.items():
        try:
            sdf = yf.download(idx, period="3mo", interval="1d", progress=False, auto_adjust=True)
            if isinstance(sdf.columns, pd.MultiIndex):
                sdf.columns = sdf.columns.get_level_values(0)
            sdf = sdf.dropna(subset=['Close'])
            if len(sdf) >= 20:
                sma20 = safe_num(sdf['Close'].rolling(20).mean().iloc[-1], 0.0)
                ltp = safe_num(sdf['Close'].iloc[-1], 0.0)
                prev = safe_num(sdf['Close'].iloc[-2], ltp)
                chg = round(((ltp - prev) / prev) * 100, 2) if prev > 0 else 0.0
                sectors_data[sec] = {
                    "ltp": round(ltp, 2),
                    "chg_pct": chg,
                    "trend": "BULLISH" if ltp >= sma20 else "BEARISH"
                }
            else:
                sectors_data[sec] = {"ltp": 0.0, "chg_pct": 0.0, "trend": "NEUTRAL"}
        except Exception:
            sectors_data[sec] = {"ltp": 0.0, "chg_pct": 0.0, "trend": "NEUTRAL"}

    stocks_list = []
    for sec, syms in UNIVERSE.items():
        sec_trend = sectors_data.get(sec, {}).get("trend", "NEUTRAL")
        for sym in syms:
            df_d = fetch_df(sym)
            if df_d is None:
                continue
            rvol, rsi, atr = calc_tech(df_d)
            df_w = df_d.resample('W-FRI').agg({
                'Open': 'first', 'High': 'max', 'Low': 'min', 'Close': 'last', 'Volume': 'sum'
            }).dropna()
            df_m = df_d.resample('ME').agg({
                'Open': 'first', 'High': 'max', 'Low': 'min', 'Close': 'last', 'Volume': 'sum'
            }).dropna()

            d_res = analyze_tf(df_d, 120)
            w_res = analyze_tf(df_w, 60)
            m_res = analyze_tf(df_m, 36)

            bias = "BULLISH" if d_res["swing_type"] == "LOW" else "BEARISH"
            sec_match = (bias == sec_trend)

            score = 0
            if d_res["days_left"] <= 2:
                score += 40
            if "144" in d_res["next_cycle"]:
                score += 30
            if d_res["is_squared"]:
                score += 25
            if sec_match:
                score += 20
            if rvol >= 1.5:
                score += 15

            stocks_list.append({
                "symbol": sym,
                "sector": sec,
                "sector_trend": sec_trend,
                "sector_match": sec_match,
                "bias": bias,
                "score": score,
                "rvol": rvol,
                "rsi": rsi,
                "atr": atr,
                "daily": d_res,
                "weekly": w_res,
                "monthly": m_res
            })

    stocks_list.sort(key=lambda x: x["score"], reverse=True)
    payload = {
        "updated_at": NOW.strftime("%d %b %Y, %I:%M %p IST"),
        "count": len(stocks_list),
        "sectors": sectors_data,
        "stocks": stocks_list
    }

    with open("gann_data.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, allow_nan=False)

    top_alerts = [
        s for s in stocks_list
        if s["daily"]["days_left"] <= 2 or s["daily"]["is_squared"] or s["daily"]["t1_signal"]
    ][:10]

    if top_alerts:
        nl = chr(10)
        lines = [f"<b>W.D. GANN CYCLE LIVE ({payload['updated_at']})</b>{nl}"]
        for s in top_alerts:
            d = s["daily"]
            tag = "SQUARED" if d["is_squared"] else f"T-{d['days_left']}d ({d['next_cycle']})"
            lines.append(f"• <b>{s['symbol']}</b> ₹{d['ltp']} | {s['bias']} | {tag} | RVOL:{s['rvol']}")
        send_telegram(nl.join(lines))

if __name__ == "__main__":
    main()
