import yfinance as yf
import pandas as pd
import os
from datetime import datetime, timedelta

def get_spikes():
    # 1. Handle the Date Input
    input_date_str = os.getenv("INPUT_DATE")
    
    if input_date_str:
        start_dt = datetime.strptime(input_date_str, "%Y-%m-%d")
        end_dt = start_dt + timedelta(days=1)
        # Convert back to string for yfinance
        start_date = start_dt.strftime("%Y-%m-%d")
        end_date = end_dt.strftime("%Y-%m-%d")
        print(f"Scanning specific date: {start_date}")
    else:
        # Default to last 2 days to catch today's market close
        start_date = (datetime.now() - timedelta(days=2)).strftime("%Y-%m-%d")
        end_date = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
        print("Running standard daily scan...")

    # 2. Get Nifty 500 List
    URL = "https://archives.nseindia.com/content/indices/ind_nifty500list.csv"
    df_500 = pd.read_csv(URL)
    symbols = [s + ".NS" for s in df_500['Symbol'].tolist()]
    print(symbols)
    
    hits = []
    for symbol in symbols:
        try:
            # Fetch 1m data for the specific range
            data = yf.download(symbol, start=start_date, end=end_date, interval="1m", progress=False)
            print(data)
            if data.empty or len(data) < 10: continue
            
            # The 3:29 PM candle (last candle of the trading session)
            last_vol = data['Volume'].iloc[-1]
            avg_vol = data['Volume'].iloc[-30:-1].mean() # Avg of preceding 29 mins
            
            if last_vol > (avg_vol * 5):
                price_change = ((data['Close'].iloc[-1] - data['Open'].iloc[-1]) / data['Open'].iloc[-1]) * 100
                hits.append(f"| {symbol} | {last_vol:,.0f} | {avg_vol:,.0f} | {price_change:.2f}% |")
        except:
            continue
    return hits, input_date_str or datetime.now().strftime('%Y-%m-%d')

# ... (Include the same update_readme function from previous step)
