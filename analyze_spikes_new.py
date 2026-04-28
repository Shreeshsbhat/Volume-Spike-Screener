import argparse
import os
import requests
from pathlib import Path
import matplotlib
matplotlib.use('Agg') # Use headless backend for GitHub Actions
import matplotlib.pyplot as plt
import pandas as pd

DEFAULT_DATA_FILE = "nifty_total_market_last_5min_data.csv"
DEFAULT_DATA_DIR = Path("data")
UNIVERSE_URL = "https://archives.nseindia.com/content/indices/ind_niftytotalmarket_list.csv"

def parse_args():
    p = argparse.ArgumentParser(description="Analyze daily snapshots for breakout candidates.")
    p.add_argument("--date", help="Analyze archived file for YYYY-MM-DD")
    p.add_argument("--file", help="Analyze a specific CSV file path")
    p.add_argument("--data-dir", default=str(DEFAULT_DATA_DIR))
    p.add_argument("--telegram", action="store_true")
    return p.parse_args()

def send_telegram_message(bot_token, chat_id, text):
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML"
    }
    try:
        response = requests.post(url, json=payload, timeout=10)
        response.raise_for_status()
        print("✅ Telegram message sent successfully.")
    except Exception as e:
        print(f"❌ Failed to send Telegram message: {e}")

def send_telegram_photo(bot_token, chat_id, photo_path, caption=""):
    url = f"https://api.telegram.org/bot{bot_token}/sendPhoto"
    try:
        with open(photo_path, 'rb') as photo:
            payload = {"chat_id": chat_id, "caption": caption, "parse_mode": "HTML"}
            files = {"photo": photo}
            response = requests.post(url, data=payload, files=files, timeout=30)
            response.raise_for_status()
        print("✅ Telegram photo message sent successfully.")
    except Exception as e:
        print(f"❌ Failed to send Telegram photo: {e}")

def save_table_image(df, filename="breakout_table.png"):
    if df.empty:
        return
    # Dynamically scale image height based on the number of rows
    fig, ax = plt.subplots(figsize=(10, len(df) * 0.4 + 1))
    ax.axis('tight')
    ax.axis('off')
    
    table = ax.table(cellText=df.values, colLabels=df.columns, cellLoc='center', loc='center')
    table.auto_set_font_size(False)
    table.set_fontsize(10)
    table.scale(1.2, 1.5)
    
    # Style the table header and alternating rows
    for (row, col), cell in table.get_celld().items():
        if row == 0:
            cell.set_text_props(weight='bold', color='white')
            cell.set_facecolor('#4c72b0') # Nice blue header
        elif row % 2 == 0:
            cell.set_facecolor('#f2f2f2') # Zebra striping
            
    plt.savefig(filename, bbox_inches='tight', dpi=300)
    plt.close()

def add_sector_info(hits):
    if hits.empty:
        hits['Industry'] = []
        return hits
    try:
        sectors = pd.read_csv(UNIVERSE_URL)
        sectors["Symbol"] = sectors["Symbol"].astype(str).str.strip()
        sectors = sectors[["Symbol", "Industry"]]
        hits = hits.merge(sectors, on="Symbol", how="left")
        hits["Industry"] = hits["Industry"].fillna("Unknown")
    except Exception as e:
        print(f"Warning: Could not fetch sector data: {e}")
        hits["Industry"] = "Unknown"
    return hits

def resolve_input_file(args):
    if args.file:
        return Path(args.file)
    if args.date:
        return Path(args.data_dir) / f"last_5m_{args.date}.csv"
    return Path(DEFAULT_DATA_FILE)

def main():
    args = parse_args()
    file_path = resolve_input_file(args)
    
    if not file_path.exists():
        print(f"❌ Error: {file_path} not found. Please run the downloader script first.")
        return
        
    print(f"📊 Loading data from {file_path}...\n")
    df = pd.read_csv(file_path)

    # Normalize schema
    if "Avg_Vol_Day" in df.columns:
        day_vol_col = "Avg_Vol_Day"
        prev_vol_col = "Avg_Vol_15m"
    else:
        day_vol_col = "Avg_5m_Vol_Today"
        prev_vol_col = "Prev3_5m_Avg_Vol"
    
    # Criteria 1: Last candle volume is at least 4x the daily average volume
    cond_vol_day = df['Volume'] >= (4 * df[day_vol_col])
    
    # Criteria 2: Last candle volume is at least 1.5x the average volume of the last 15 mins
    cond_vol_15m = df['Volume'] >= (1.5 * df[prev_vol_col])
    
    # Criteria 3: Last candle closed positive (Close > Open)
    cond_positive_close = df['Close'] > df['Open']
    
    # Apply all conditions
    hits = df[cond_vol_day & cond_vol_15m & cond_positive_close].copy()
    
    if hits.empty:
        msg = "📉 No stocks matched the criteria today."
        print(msg)
        final_message = msg
    else:
        print(f"🚀 Found {len(hits)} stocks matching the breakout criteria:\n")
        
        # Add sector information
        hits = add_sector_info(hits)

        # Calculate numeric multiplier for sorting
        hits['Vol_vs_DayAvg_Num'] = hits['Volume'] / hits[day_vol_col]
        hits['Vol_vs_15mAvg_Num'] = hits['Volume'] / hits[prev_vol_col]
        hits['%_Move_Num'] = ((hits['Close'] - hits['Open']) / hits['Open']) * 100
        
        # sort by multiple columns: first by percentage move, volume multiplier, then 15m volume multiplier
        hits.sort_values(by=['%_Move_Num', 'Vol_vs_DayAvg_Num', 'Vol_vs_15mAvg_Num'], ascending=False, inplace=True)

        # Calculate string metrics for better readability
        hits['Vol_vs_DayAvg'] = hits['Vol_vs_DayAvg_Num'].round(1).astype(str) + 'x'
        hits['Vol_vs_15mAvg'] = hits['Vol_vs_15mAvg_Num'].round(1).astype(str) + 'x'
        hits['%_Move'] = hits['%_Move_Num'].round(2).astype(str) + '%'

        display_cols = ['Symbol', 'Industry', 'Open', 'Close', '%_Move', 'Volume', 'Vol_vs_DayAvg', 'Vol_vs_15mAvg']
        print(hits[display_cols].to_string(index=False))
        
        # Save table as a styled image
        save_table_image(hits[display_cols], "breakout_table.png")
        
        final_message = f"🚀 <b>Found {len(hits)} stocks matching the breakout criteria!</b>"

    # Check for telegram credentials in environment variables
    # Add support for --telegram flag to bypass or enforce
    telegram_token = os.getenv("TELEGRAM_BOT_TOKEN")
    telegram_chat_id = os.getenv("TELEGRAM_CHAT_ID")

    if args.telegram or (telegram_token and telegram_chat_id):
        if telegram_token and telegram_chat_id:
            if hits.empty:
                send_telegram_message(telegram_token, telegram_chat_id, final_message)
            else:
                send_telegram_photo(telegram_token, telegram_chat_id, "breakout_table.png", caption=final_message)
        else:
            print("\n⚠️ Telegram credentials not found. Skipping Telegram alert.")

if __name__ == "__main__":
    main()
