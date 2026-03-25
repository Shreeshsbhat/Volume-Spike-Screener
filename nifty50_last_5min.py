import yfinance as yf
import pandas as pd
import warnings

# Suppress generic yfinance/pandas deprecation warnings
warnings.filterwarnings("ignore", category=FutureWarning)

def main():
    print("Fetching Nifty Total Market list...")
    try:
        url = "https://archives.nseindia.com/content/indices/ind_niftytotalmarket_list.csv"
        symbols = pd.read_csv(url)['Symbol'].astype(str).str.strip().tolist()
        print(f"Loaded {len(symbols)} symbols from Nifty Total Market.")
    except Exception as e:
        print(f"Error loading Nifty Total Market list: {e}")
        return

    tickers = [f"{s}.NS" for s in symbols]
    
    print("Downloading 5m chart data (using bulk download to avoid thread mixing)...")
    try:
        # yfinance bulk download safely handles concurrency internally
        data = yf.download(tickers, period="1d", interval="5m", progress=True)
    except Exception as e:
        print(f"Error fetching data: {e}")
        return
        
    if data is None or data.empty:
        print("❌ No data collected.")
        return
        
    print("Processing and extracting the last 5 mins of each day...")
    
    # Handle the MultiIndex columns returned by bulk download
    if isinstance(data.columns, pd.MultiIndex):
        ticker_level = data.columns.names.index('Ticker') if 'Ticker' in data.columns.names else 1
        try:
            stacked = data.stack(level=ticker_level, future_stack=True)
        except TypeError:
            stacked = data.stack(level=ticker_level)
    else:
        data['Symbol'] = symbols[0]
        stacked = data
        
    stacked = stacked.reset_index()
    
    # Ensure Datetime column exists (yfinance sometimes names it 'Date' or 'index')
    if 'Datetime' not in stacked.columns:
        for possible_time_col in ['Date', 'index', 'level_0']:
            if possible_time_col in stacked.columns:
                stacked.rename(columns={possible_time_col: 'Datetime'}, inplace=True)
                break

    # Dynamically find the Symbol column
    stacked.rename(columns={'Ticker': 'Symbol', 'level_1': 'Symbol'}, inplace=True)
    if 'Symbol' not in stacked.columns:
        for col in stacked.columns:
            if stacked[col].astype(str).str.contains('.NS').any():
                stacked.rename(columns={col: 'Symbol'}, inplace=True)
                break
                
    if 'Symbol' in stacked.columns:
        stacked['Symbol'] = stacked['Symbol'].astype(str).str.replace('.NS', '', regex=False)
        
    req_cols = ['Datetime', 'Symbol', 'Open', 'High', 'Low', 'Close', 'Volume']
    available_cols = [c for c in req_cols if c in stacked.columns]
    stacked = stacked[available_cols]
    
    if 'Close' in stacked.columns:
        stacked = stacked.dropna(subset=['Close'])
        
    # Safety check in case Datetime is still somehow missing
    if 'Datetime' not in stacked.columns:
        print(f"❌ Error: Could not locate time column. Available columns are: {stacked.columns.tolist()}")
        return

    # Convert Datetime to IST (Indian Standard Time) for readability
    stacked['Datetime'] = pd.to_datetime(stacked['Datetime'], utc=True).dt.tz_convert('Asia/Kolkata')
    stacked['Date_Only'] = stacked['Datetime'].dt.date
    
    stacked.sort_values(by=['Symbol', 'Datetime'], inplace=True)
    
    # 1. Calculate average volume of the day
    daily_vol = stacked.groupby(['Symbol', 'Date_Only'])['Volume'].mean().round(2).reset_index(name='Avg_Vol_Day')
    
    # 2. Calculate average volume and traded value of the last 15 mins (last 3 candles of 5 mins)
    stacked['Traded_Value'] = stacked['Close'] * stacked['Volume']
    last_15m = stacked.groupby(['Symbol', 'Date_Only']).tail(3).groupby(['Symbol', 'Date_Only']).agg(
        Avg_Vol_15m=('Volume', 'mean'),
        Avg_Value_15m=('Traded_Value', 'mean')
    ).round(2).reset_index()
    
    final_df = stacked.drop_duplicates(subset=['Symbol', 'Date_Only'], keep='last').copy()
    final_df.drop(columns=['Traded_Value'], inplace=True, errors='ignore')
    
    # Merge the calculated averages back into our final snapshot
    final_df = final_df.merge(daily_vol, on=['Symbol', 'Date_Only'], how='left')
    final_df = final_df.merge(last_15m, on=['Symbol', 'Date_Only'], how='left')
    
    # Round price columns to 2 decimal places
    price_cols = ['Open', 'High', 'Low', 'Close']
    for col in price_cols:
        if col in final_df.columns:
            final_df[col] = final_df[col].round(2)
            
    final_df.drop(columns=['Date_Only'], inplace=True)
    final_df.sort_values(by=['Datetime', 'Symbol'], inplace=True)
    
    output_file = "nifty_total_market_last_5min_data.csv"
    final_df.to_csv(output_file, index=False)
    print(f"✅ Successfully saved data to {output_file}")

if __name__ == "__main__":
    main()
