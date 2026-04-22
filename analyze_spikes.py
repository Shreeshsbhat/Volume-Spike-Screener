import pandas as pd
import os
import requests
import matplotlib
matplotlib.use('Agg') # Use headless backend for GitHub Actions
import matplotlib.pyplot as plt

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

def main():
    file_path = "nifty_total_market_last_5min_data.csv"
    
    if not os.path.exists(file_path):
        print(f"❌ Error: {file_path} not found. Please run the downloader script first.")
        return
        
    print(f"📊 Loading data from {file_path}...\n")
    df = pd.read_csv(file_path)
    
    # Criteria 1: Last candle volume is at least 4x the daily average volume
    cond_vol_day = df['Volume'] >= (4 * df['Avg_Vol_Day'])
    
    # Criteria 2: Last candle volume is at least 1.5x the average volume of the last 15 mins
    cond_vol_15m = df['Volume'] >= (1.5 * df['Avg_Vol_15m'])
    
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
        
        # Calculate numeric multiplier for sorting
        hits['Vol_vs_DayAvg_Num'] = hits['Volume'] / hits['Avg_Vol_Day']
        hits['Vol_vs_15mAvg_Num'] = hits['Volume'] / hits['Avg_Vol_15m']
        hits['%_Move_Num'] = ((hits['Close'] - hits['Open']) / hits['Open']) * 100
        
        # sort by multiple columns: first by percentage move, volume multiplier, then 15m volume multiplier
        hits.sort_values(by=['%_Move_Num', 'Vol_vs_DayAvg_Num', 'Vol_vs_15mAvg_Num'], ascending=False, inplace=True)

        # Calculate string metrics for better readability
        hits['Vol_vs_DayAvg'] = hits['Vol_vs_DayAvg_Num'].round(1).astype(str) + 'x'
        hits['Vol_vs_15mAvg'] = hits['Vol_vs_15mAvg_Num'].round(1).astype(str) + 'x'
        hits['%_Move'] = hits['%_Move_Num'].round(2).astype(str) + '%'

        display_cols = ['Symbol', 'Open', 'Close', '%_Move', 'Volume', 'Vol_vs_DayAvg', 'Vol_vs_15mAvg']
        print(hits[display_cols].to_string(index=False))
        
        # Save table as a styled image
        save_table_image(hits[display_cols], "breakout_table.png")
        
        final_message = f"🚀 <b>Found {len(hits)} stocks matching the breakout criteria!</b>"

    # Check for telegram credentials in environment variables
    telegram_token = os.getenv("TELEGRAM_BOT_TOKEN")
    telegram_chat_id = os.getenv("TELEGRAM_CHAT_ID")

    if telegram_token and telegram_chat_id:
        if hits.empty:
            send_telegram_message(telegram_token, telegram_chat_id, final_message)
        else:
            send_telegram_photo(telegram_token, telegram_chat_id, "breakout_table.png", caption=final_message)
    else:
        print("\n⚠️ Telegram credentials not found. Skipping Telegram alert.")
        

if __name__ == "__main__":
    main()
