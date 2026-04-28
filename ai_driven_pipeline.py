import argparse
import os
import json
import time
from pathlib import Path

from google import genai
from google.genai import types
from pydantic import BaseModel, Field
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import pandas as pd
import requests

DEFAULT_IMAGE = "ai_trending_stock.png"

class StockAnalysis(BaseModel):
    symbol: str = Field(description="The stock ticker symbol on NSE")
    company_name: str = Field(description="The name of the company")
    bullish_summary: str = Field(description="Short summary of why the stock might move up and the reasons")
    bear_case: str = Field(description="Why the stock may not move (the other side of the story)")
    rating: int = Field(description="Rating of the stock setup on a scale of 1 to 5")
    entry_level: float = Field(description="Key level for entry")
    expected_move_pct: float = Field(description="Expected percentage move")

def parse_args():
    p = argparse.ArgumentParser(description="Entirely AI-Driven Stock Analysis Pipeline")
    p.add_argument("--telegram", action="store_true")
    p.add_argument("--output-image", default=DEFAULT_IMAGE)
    return p.parse_args()

def send_telegram_photo(bot_token, chat_id, photo_path, caption=""):
    url = f"https://api.telegram.org/bot{bot_token}/sendPhoto"
    with open(photo_path, "rb") as photo:
        requests.post(
            url,
            data={"chat_id": chat_id, "caption": caption, "parse_mode": "HTML"},
            files={"photo": photo},
            timeout=30,
        ).raise_for_status()

def save_table_image(data_dict, filename, title="AI Stock Analysis"):
    df = pd.DataFrame([data_dict])
    
    fig_w = max(10.0, len(df.columns) * 1.5)
    fig_h = 2.5
    fig, ax = plt.subplots(figsize=(fig_w, fig_h))
    ax.axis("off")
    fig.text(0.5, 0.90, title, ha="center", va="top", fontsize=16, fontweight="bold")
    
    table = ax.table(cellText=df.values, colLabels=df.columns, cellLoc="center", loc="center")
    table.auto_set_font_size(False)
    table.set_fontsize(12)
    table.scale(1.2, 1.8)
    
    for (r, _), cell in table.get_celld().items():
        if r == 0:
            cell.set_text_props(weight="bold", color="white")
            cell.set_facecolor("#2b5b84")
        else:
            cell.set_facecolor("#f0f4f8")
            
    plt.savefig(filename, bbox_inches="tight", dpi=150)
    plt.close()

def run_ai_analysis():
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        print("GEMINI_API_KEY not found. Skipping AI analysis.")
        return None

    client = genai.Client(api_key=api_key)
    
    prompt = """
    This analysis is strictly for educational purposes.
    
    Task:
    1. Find a trending stock listed on the NSE (National Stock Exchange of India) that has bullish news today.
    2. The stock must have been DOWN the previous day.
    3. The stock must be currently trading below its monthly high (and ideally below its weekly high).
    4. Identify the current levels and analyze if the stock is good for an entry this morning for a LONG trade (strictly no short trades).
    5. Provide a short summary of why the stock might move up and the fundamental/technical reasons.
    6. Find out why the stock may NOT move (bear case) just to confirm if there is any other side of the story.
    7. Rate the stock on a scale of 1 to 5 based on the setup quality.
    8. Provide key levels for entry and the expected % move.
    
    Return the response strictly as structured JSON using the requested schema.
    """
    
    max_retries = 15
    retry_delay_seconds = 300 # 5 minutes

    for attempt in range(1, max_retries + 1):
        print(f"Attempt {attempt}/{max_retries}: Requesting AI analysis...")
        try:
            response = client.models.generate_content(
                model='gemini-2.5-flash',
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=StockAnalysis,
                    tools=[types.Tool(google_search=types.GoogleSearch())],
                    temperature=0.4,
                )
            )
            parsed = json.loads(response.text)
            print("Successfully received AI response!")
            return parsed
        except Exception as e:
            print(f"Error on attempt {attempt}: {e}")
            if attempt < max_retries:
                print(f"Waiting for {retry_delay_seconds / 60} minutes before retrying...")
                time.sleep(retry_delay_seconds)
            else:
                print("Max retries reached. Exiting.")
                return None

def main():
    args = parse_args()
    
    analysis = run_ai_analysis()
    
    if not analysis:
        print("Failed to get analysis.")
        return

    # Extract table data
    table_data = {
        "Symbol": analysis.get("symbol", "N/A"),
        "Rating (1-5)": str(analysis.get("rating", "N/A")),
        "Entry Level": str(analysis.get("entry_level", "N/A")),
        "Expected Move": f"{analysis.get('expected_move_pct', 0)}%"
    }
    
    save_table_image(table_data, args.output_image, title="AI Trending Stock Pick")
    
    # Format message
    msg = (
        f"🎯 <b>{analysis.get('symbol')} - {analysis.get('company_name')}</b>\n\n"
        f"📈 <b>Bullish Case:</b> {analysis.get('bullish_summary')}\n\n"
        f"🐻 <b>Bear Case:</b> {analysis.get('bear_case')}\n\n"
        f"<i>Strictly for educational purposes. Not financial advice. No short trades.</i>"
    )
    
    print("--- Analysis Result ---")
    print(msg)
    
    if args.telegram:
        token = os.getenv("TELEGRAM_BOT_TOKEN")
        chat_id = os.getenv("TELEGRAM_CHAT_ID")
        if token and chat_id:
            send_telegram_photo(token, chat_id, args.output_image, caption=msg)
        else:
            print("Telegram credentials not found. Skipping alert.")

if __name__ == "__main__":
    main()
