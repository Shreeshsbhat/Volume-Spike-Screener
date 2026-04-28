import argparse
from datetime import datetime
from pathlib import Path
import warnings

import pandas as pd
import yfinance as yf

warnings.filterwarnings("ignore", category=FutureWarning)

UNIVERSE_URL = "https://archives.nseindia.com/content/indices/ind_niftytotalmarket_list.csv"
OUTPUT_DIR = Path("data")
LATEST_FILE = Path("nifty_total_market_last_5min_data.csv")


def parse_args():
    p = argparse.ArgumentParser(description="Download Nifty Total Market 5m data and save the final candle snapshot.")
    p.add_argument("--date", help="Logical market date in YYYY-MM-DD for archive filename. Default: today in IST.")
    p.add_argument("--output-dir", default=str(OUTPUT_DIR), help="Directory for archived daily CSV files.")
    p.add_argument("--latest-file", default=str(LATEST_FILE), help="Path for latest snapshot CSV.")
    return p.parse_args()


def get_symbols():
    df = pd.read_csv(UNIVERSE_URL)
    return df["Symbol"].astype(str).str.strip().tolist()


def download_intraday(symbols):
    tickers = [f"{s}.NS" for s in symbols]
    return yf.download(tickers, period="1d", interval="5m", progress=True, group_by="column", threads=True, auto_adjust=False)


def normalize_download(data, fallback_symbol):
    if isinstance(data.columns, pd.MultiIndex):
        ticker_level = data.columns.names.index("Ticker") if "Ticker" in data.columns.names else 1
        try:
            stacked = data.stack(level=ticker_level, future_stack=True)
        except TypeError:
            stacked = data.stack(level=ticker_level)
    else:
        data["Symbol"] = fallback_symbol
        stacked = data

    stacked = stacked.reset_index()

    if "Datetime" not in stacked.columns:
        for c in ["Date", "index", "level_0"]:
            if c in stacked.columns:
                stacked.rename(columns={c: "Datetime"}, inplace=True)
                break

    stacked.rename(columns={"Ticker": "Symbol", "level_1": "Symbol"}, inplace=True)
    if "Symbol" not in stacked.columns:
        for c in stacked.columns:
            s = stacked[c].astype(str)
            if s.str.contains(".NS", regex=False).any():
                stacked.rename(columns={c: "Symbol"}, inplace=True)
                break

    req_cols = ["Datetime", "Symbol", "Open", "High", "Low", "Close", "Volume"]
    stacked = stacked[[c for c in req_cols if c in stacked.columns]].copy()

    if "Datetime" not in stacked.columns or "Symbol" not in stacked.columns:
        raise ValueError(f"Missing required columns after normalization: {stacked.columns.tolist()}")

    stacked["Symbol"] = stacked["Symbol"].astype(str).str.replace(".NS", "", regex=False)
    stacked["Datetime"] = pd.to_datetime(stacked["Datetime"], utc=True).dt.tz_convert("Asia/Kolkata")
    stacked = stacked.dropna(subset=["Close"]).sort_values(["Symbol", "Datetime"]).reset_index(drop=True)
    return stacked


def build_snapshot(stacked):
    stacked = stacked.copy()
    stacked["Date_Only"] = stacked["Datetime"].dt.date
    stacked["Traded_Value"] = stacked["Close"] * stacked["Volume"]

    g = stacked.groupby(["Symbol", "Date_Only"], group_keys=False)
    stacked["Avg_5m_Vol_Today"] = g["Volume"].transform("mean")
    stacked["Prev3_5m_Avg_Vol"] = g["Volume"].transform(lambda s: s.shift(1).rolling(3, min_periods=3).mean())
    stacked["Prev3_5m_Avg_Value"] = g["Traded_Value"].transform(lambda s: s.shift(1).rolling(3, min_periods=3).mean())
    stacked["Day_High_Before_Last"] = g["High"].transform(lambda s: s.shift(1).cummax())
    stacked["Bars_In_Day"] = g["Volume"].transform("size")

    final_df = g.tail(1).copy()
    final_df["Pct_Move"] = ((final_df["Close"] - final_df["Open"]) / final_df["Open"]) * 100
    final_df["Close_Near_High_Pct"] = ((final_df["High"] - final_df["Close"]) / final_df["Close"]) * 100
    final_df["Vol_vs_DayAvg"] = final_df["Volume"] / final_df["Avg_5m_Vol_Today"]
    final_df["Vol_vs_Prev3Avg"] = final_df["Volume"] / final_df["Prev3_5m_Avg_Vol"]
    final_df["Value_vs_Prev3Avg"] = final_df["Traded_Value"] / final_df["Prev3_5m_Avg_Value"]
    final_df["Breakout_Above_Prior_High"] = final_df["Close"] > final_df["Day_High_Before_Last"]

    for c in ["Open", "High", "Low", "Close", "Avg_5m_Vol_Today", "Prev3_5m_Avg_Vol", "Traded_Value", "Prev3_5m_Avg_Value", "Pct_Move", "Close_Near_High_Pct", "Vol_vs_DayAvg", "Vol_vs_Prev3Avg", "Value_vs_Prev3Avg", "Day_High_Before_Last"]:
        if c in final_df.columns:
            final_df[c] = final_df[c].round(2)

    cols = [
        "Datetime", "Symbol", "Open", "High", "Low", "Close", "Volume", "Bars_In_Day",
        "Avg_5m_Vol_Today", "Prev3_5m_Avg_Vol", "Traded_Value", "Prev3_5m_Avg_Value",
        "Pct_Move", "Close_Near_High_Pct", "Vol_vs_DayAvg", "Vol_vs_Prev3Avg", "Value_vs_Prev3Avg",
        "Day_High_Before_Last", "Breakout_Above_Prior_High"
    ]
    return final_df[cols].sort_values(["Datetime", "Symbol"]).reset_index(drop=True)


def main():
    args = parse_args()
    output_dir = Path(args.output_dir)
    latest_file = Path(args.latest_file)
    output_dir.mkdir(parents=True, exist_ok=True)

    print("Fetching Nifty Total Market list...")
    symbols = get_symbols()
    print(f"Loaded {len(symbols)} symbols from Nifty Total Market.")

    print("Downloading 5m chart data...")
    raw = download_intraday(symbols)
    if raw is None or raw.empty:
        raise RuntimeError("No intraday data collected.")

    stacked = normalize_download(raw, symbols[0])
    snapshot = build_snapshot(stacked)

    logical_date = args.date or datetime.now().astimezone().strftime("%Y-%m-%d")
    archive_file = output_dir / f"last_5m_{logical_date}.csv"
    snapshot.to_csv(latest_file, index=False)
    snapshot.to_csv(archive_file, index=False)

    print(f"Saved latest snapshot to {latest_file}")
    print(f"Saved archived snapshot to {archive_file}")
    print(f"Rows: {len(snapshot)}")


if __name__ == "__main__":
    main()
