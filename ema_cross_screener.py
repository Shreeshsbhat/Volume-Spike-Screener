import argparse
import os
import pandas as pd
import yfinance as yf
import requests
import warnings

warnings.filterwarnings("ignore", category=FutureWarning)

UNIVERSE_URL = "https://archives.nseindia.com/content/indices/ind_niftytotalmarket_list.csv"

def parse_args():
    p = argparse.ArgumentParser(description="End of Day EMA Cross Screener")
    p.add_argument("--fast-ema", type=int, default=9, help="Fast EMA period (default: 9)")
    p.add_argument("--slow-ema", type=int, default=21, help="Slow EMA period (default: 21)")
    p.add_argument("--telegram", action="store_true", help="Send alert to Telegram")
    args, _ = p.parse_known_args()
    return args

def get_symbols():
    try:
        df = pd.read_csv(UNIVERSE_URL)
        return df["Symbol"].astype(str).str.strip().tolist()
    except Exception as e:
        print(f"Error fetching symbols: {e}")
        return []

def send_telegram_message(bot_token, chat_id, text):
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    requests.post(
        url, 
        json={"chat_id": chat_id, "text": text, "parse_mode": "HTML"}, 
        timeout=10
    ).raise_for_status()

def main():
    args = parse_args()
    symbols = get_symbols()
    if not symbols:
        return

    print(f"Fetched {len(symbols)} symbols. Downloading daily data (this may take a minute)...")
    
    # Download 6 months of daily data to ensure enough history for EMAs
    tickers = [f"{s}.NS" for s in symbols]
    raw_data = yf.download(tickers, period="6mo", interval="1d", progress=True, group_by="column", threads=True, auto_adjust=False)
    
    if raw_data.empty:
        print("Failed to download data.")
        return

    # Normalize the multi-index dataframe structure returned by yfinance
    if isinstance(raw_data.columns, pd.MultiIndex):
        ticker_level = raw_data.columns.names.index("Ticker") if "Ticker" in raw_data.columns.names else 1
        try:
            stacked = raw_data.stack(level=ticker_level, future_stack=True)
        except TypeError:
            stacked = raw_data.stack(level=ticker_level)
    else:
        raw_data["Symbol"] = symbols[0]
        stacked = raw_data

    stacked = stacked.reset_index()

    # Ensure Date and Symbol columns are standardized
    stacked.rename(columns={"Ticker": "Symbol", "level_1": "Symbol"}, inplace=True)
    if "Symbol" not in stacked.columns:
        for c in stacked.columns:
            s = stacked[c].astype(str)
            if s.str.contains(".NS", regex=False).any():
                stacked.rename(columns={c: "Symbol"}, inplace=True)
                break

    stacked["Symbol"] = stacked["Symbol"].astype(str).str.replace(".NS", "", regex=False)
    stacked.dropna(subset=["Close"], inplace=True)
    
    # Sort primarily by symbol and then temporally
    stacked.sort_values(by=["Symbol", "Date"], inplace=True)

    bullish_crosses = []
    bearish_crosses = []

    print(f"Calculating {args.fast_ema} EMA and {args.slow_ema} EMA crosses...")
    
    g = stacked.groupby("Symbol", group_keys=False)
    stacked["Fast_EMA"] = g["Close"].transform(lambda x: x.ewm(span=args.fast_ema, adjust=False).mean())
    stacked["Slow_EMA"] = g["Close"].transform(lambda x: x.ewm(span=args.slow_ema, adjust=False).mean())
    stacked["Prev_Fast_EMA"] = g["Fast_EMA"].shift(1)
    stacked["Prev_Slow_EMA"] = g["Slow_EMA"].shift(1)

    # Grab the final bar of the day for evaluating crossovers
    latest_data = g.tail(1).copy()
    
    for _, row in latest_data.iterrows():
        # Bullish: Fast EMA crossed ABOVE Slow EMA
        if row["Fast_EMA"] > row["Slow_EMA"] and row["Prev_Fast_EMA"] <= row["Prev_Slow_EMA"]:
            bullish_crosses.append(row["Symbol"])
        # Bearish: Fast EMA crossed BELOW Slow EMA
        elif row["Fast_EMA"] < row["Slow_EMA"] and row["Prev_Fast_EMA"] >= row["Prev_Slow_EMA"]:
            bearish_crosses.append(row["Symbol"])

    # Build Output
    msg = f"📊 <b>EOD EMA Cross Screener ({args.fast_ema} / {args.slow_ema})</b>\n\n"
    msg += f"🟢 <b>Bullish Crosses ({len(bullish_crosses)}):</b>\n{', '.join(bullish_crosses) if bullish_crosses else 'None'}\n\n"
    msg += f"🔴 <b>Bearish Crosses ({len(bearish_crosses)}):</b>\n{', '.join(bearish_crosses) if bearish_crosses else 'None'}"
    
    print("\n--- Results ---\n" + msg.replace("<b>", "").replace("</b>", ""))

    if args.telegram and os.getenv("TELEGRAM_BOT_TOKEN") and os.getenv("TELEGRAM_CHAT_ID"):
        send_telegram_message(os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID"), msg)
        print("\nAlert sent to Telegram.")

if __name__ == "__main__":
    main()