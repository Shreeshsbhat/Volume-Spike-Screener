import yfinance as yf
import pandas as pd
import os
import re
from datetime import datetime, timedelta
from concurrent.futures import ThreadPoolExecutor

def scan_single_stock(symbol, start_date, end_date):
    # CRITICAL: Ensure the .NS suffix is there
    ticker = symbol if symbol.endswith(".NS") else f"{symbol}.NS"
    try:
        data = yf.download(ticker, start=start_date, end=end_date, interval="1m", progress=False)
        
        if data is None or data.empty or len(data) < 10:
            return None

        # Flatten columns if MultiIndex (common in new yfinance versions)
        if isinstance(data.columns, pd.MultiIndex):
            data.columns = data.columns.get_level_values(0)

        # Get the 3:29 PM candle (last minute)
        last_candle = data.iloc[-1]
        # Average volume of the previous 30 minutes
        avg_vol = data['Volume'].iloc[-31:-1].mean()

        if last_candle['Volume'] > (avg_vol * 3):
            change = ((last_candle['Close'] - last_candle['Open']) / last_candle['Open']) * 100
            if change > 0: # Only Green Candles
                return f"| {symbol} | {int(last_candle['Volume'])} | {int(avg_vol)} | {change:.2f}% |"
    except:
        pass
    return None

def main():
    # 1. Determine Date
    input_date = os.getenv("INPUT_DATE")
    if not input_date:
        # If it's before 3:40 PM IST, yfinance might not have today's 3:29 candle yet.
        # This logic helps pick the most recent valid day.
        target_dt = datetime.now()
        input_date = target_dt.strftime("%Y-%m-%d")

    start_date = input_date
    end_date = (datetime.strptime(input_date, "%Y-%m-%d") + timedelta(days=1)).strftime("%Y-%m-%d")

    print(f"--- Starting Scan for {start_date} ---")

    # 2. Get Nifty 500 Symbols
    try:
        url = "https://archives.nseindia.com/content/indices/ind_nifty500list.csv"
        df = pd.read_csv(url)
        symbols = df['Symbol'].tolist()
    except Exception as e:
        print(f"Could not fetch Nifty 500 list: {e}")
        return

    # 3. Parallel Execution
    hits = []
    with ThreadPoolExecutor(max_workers=15) as executor:
        results = list(executor.map(lambda s: scan_single_stock(s, start_date, end_date), symbols))
        hits = [r for r in results if r is not None]

    # 4. Write to README
    with open("README.md", "r") as f:
        content = f.read()

    table_header = f"\n### Results for {start_date}\n| Ticker | 3:29 Vol | Avg Vol (30m) | 1m Move |\n|---|---|---|---|\n"
    table_body = "\n".join(hits) if hits else "No volume spikes detected."
    
    new_block = f"{table_header}{table_body}\n\n*Last updated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} IST*\n"
    
    updated_content = re.sub(r".*?", new_block, content, flags=re.DOTALL)

    with open("README.md", "w") as f:
        f.write(updated_content)
    
    print(f"Scan Complete. Found {len(hits)} matches.")

if __name__ == "__main__":
    main()
