import yfinance as yf
import pandas as pd
import os
import re
import sys
from datetime import datetime, timedelta
from concurrent.futures import ThreadPoolExecutor

def scan_single_stock(symbol, start_date, end_date):
    ticker = f"{symbol}.NS"
    try:
        # We download '1d' period with '1m' interval to get the full session
        data = yf.download(ticker, start=start_date, end=end_date, interval="1m", progress=False)
        
        if data is None or data.empty or len(data) < 10:
            return None

        if isinstance(data.columns, pd.MultiIndex):
            data.columns = data.columns.get_level_values(0)

        # Get the 3:29 PM candle
        # Note: Depending on the API, the last candle might be 15:28 or 15:29
        last_candle = data.iloc[-1]
        avg_vol = data['Volume'].iloc[-31:-1].mean()

        # Check if the candle time is actually near market close (15:29)
        # This prevents false positives if scanning in the middle of the day
        last_time = data.index[-1]
        if last_time.hour < 15:
            return None

        if last_candle['Volume'] > (avg_vol * 3):
            change = ((last_candle['Close'] - last_candle['Open']) / last_candle['Open']) * 100
            if change > 0:
                print(f"✅ Found Spike: {symbol}")
                return f"| {symbol} | {int(last_candle['Volume'])} | {int(avg_vol)} | {change:.2f}% |"
    except Exception as e:
        pass
    return None

def main():
    input_date = os.getenv("INPUT_DATE")
    if not input_date:
        input_date = datetime.now().strftime("%Y-%m-%d")

    start_date = input_date
    # End date must be the next day for yfinance to include the full start_date
    end_date = (datetime.strptime(input_date, "%Y-%m-%d") + timedelta(days=1)).strftime("%Y-%m-%d")

    print(f"🚀 Starting Scan for {start_date} (NSE India Time)")
    sys.stdout.flush() # Forces logs to show up in GitHub Actions immediately

    try:
        url = "https://archives.nseindia.com/content/indices/ind_nifty500list.csv"
        symbols = pd.read_csv(url)['Symbol'].tolist()
        print(f"📋 Loaded {len(symbols)} symbols from Nifty 500.")
    except Exception as e:
        print(f"❌ Error loading Nifty 500 list: {e}")
        return

    hits = []
    print("🔍 Scanning stocks (this takes ~2 mins)...")
    with ThreadPoolExecutor(max_workers=20) as executor:
        results = list(executor.map(lambda s: scan_single_stock(s, start_date, end_date), symbols))
        hits = [r for r in results if r is not None]

    # --- README UPDATE LOGIC ---
    try:
        with open("README.md", "r") as f:
            content = f.read()
    except FileNotFoundError:
        content = "# NSE Volume Spike Screener\n\n\n"

    table_header = f"### Results for {start_date}\n| Ticker | 3:29 Vol | Avg Vol (30m) | 1m Move |\n|---|---|---|---|\n"
    table_body = "\n".join(hits) if hits else "No volume spikes detected yet. (Wait for 3:35 PM IST)"
    
    new_block = f"\n{table_header}{table_body}\n\n*Last updated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} IST*\n"
    
    # This regex replaces everything between the markers so it doesn't double-append
    updated_content = re.sub(r".*?", new_block, content, flags=re.DOTALL)

    with open("README.md", "w") as f:
        f.write(updated_content)
    
    print(f"🏁 Scan Complete. Found {len(hits)} matches.")

if __name__ == "__main__":
    main()
