import argparse
import os
import time
import random
from pathlib import Path

from google import genai
from google.genai import types
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import pandas as pd
import requests

DEFAULT_DATA_FILE = "nifty_total_market_last_5min_data.csv"
DEFAULT_DATA_DIR = Path("data")
DEFAULT_IMAGE = "breakout_table.png"
UNIVERSE_URL = "https://archives.nseindia.com/content/indices/ind_niftytotalmarket_list.csv"


def parse_args():
    p = argparse.ArgumentParser(description="Analyze latest or archived daily snapshots for breakout candidates.")
    p.add_argument("--date", help="Analyze archived file for YYYY-MM-DD using data/last_5m_<date>.csv")
    p.add_argument("--file", help="Analyze a specific CSV file path")
    p.add_argument("--data-dir", default=str(DEFAULT_DATA_DIR))
    p.add_argument("--output-image", default=DEFAULT_IMAGE)
    p.add_argument("--vol-day-mult", type=float, default=4.0)
    p.add_argument("--vol-prev3-mult", type=float, default=2.0)
    p.add_argument("--min-pct-move", type=float, default=0.75)
    p.add_argument("--max-close-near-high-pct", type=float, default=0.35)
    p.add_argument("--min-traded-value", type=float, default=20_000_000)
    p.add_argument("--require-breakout", action="store_true")
    p.add_argument("--top", type=int, default=5)
    p.add_argument("--telegram", action="store_true")
    p.add_argument("--ai-research", action="store_true", help="Add AI research column using Gemini Google Search Grounding")
    return p.parse_args()


def resolve_input_file(args):
    if args.file:
        return Path(args.file)
    if args.date:
        return Path(args.data_dir) / f"last_5m_{args.date}.csv"
    return Path(DEFAULT_DATA_FILE)


def send_telegram_message(bot_token, chat_id, text):
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    requests.post(url, json={"chat_id": chat_id, "text": text, "parse_mode": "HTML"}, timeout=10).raise_for_status()


def send_telegram_photo(bot_token, chat_id, photo_path, caption=""):
    url = f"https://api.telegram.org/bot{bot_token}/sendPhoto"
    with open(photo_path, "rb") as photo:
        requests.post(
            url,
            data={"chat_id": chat_id, "caption": caption, "parse_mode": "HTML"},
            files={"photo": photo},
            timeout=30,
        ).raise_for_status()


def save_table_image(df, filename, report_date, title="Breakout Scan Report"):
    fig_w = max(18.0, len(df.columns) * 1.5)
    fig_h = max(3.4, len(df) * 0.45 + 2.0)
    fig, ax = plt.subplots(figsize=(fig_w, fig_h))
    ax.axis("off")
    fig.text(0.5, 0.965, title, ha="center", va="top", fontsize=18, fontweight="bold")
    fig.text(0.5, 0.935, f"Date: {report_date}", ha="center", va="top", fontsize=12)
    table = ax.table(cellText=df.values, colLabels=df.columns, cellLoc="center", loc="center")
    table.auto_set_font_size(False)
    table.set_fontsize(10)
    table.scale(1.2, 1.6)
    table.auto_set_column_width(col=list(range(len(df.columns))))
    for (r, _), cell in table.get_celld().items():
        if r == 0:
            cell.set_text_props(weight="bold", color="white")
            cell.set_facecolor("#1f4e78")
        elif r % 2 == 0:
            cell.set_facecolor("#f4f6f8")
    plt.savefig(filename, bbox_inches="tight", dpi=150)
    plt.close()


def normalize_schema(df):
    df = df.copy()

    old_cols = {"Avg_Vol_Day", "Avg_Vol_15m", "Avg_Value_15m"}
    new_cols = {"Avg_5m_Vol_Today", "Prev3_5m_Avg_Vol", "Traded_Value", "Value_vs_Prev3Avg", "Pct_Move", "Close_Near_High_Pct", "Vol_vs_DayAvg", "Vol_vs_Prev3Avg", "Breakout_Above_Prior_High"}

    if new_cols.issubset(df.columns):
        return df, "v2"

    if old_cols.issubset(df.columns):
        df["Avg_5m_Vol_Today"] = df["Avg_Vol_Day"]
        df["Prev3_5m_Avg_Vol"] = df["Avg_Vol_15m"]
        if "Traded_Value" not in df.columns:
            df["Traded_Value"] = df["Close"] * df["Volume"]
        prev3_value = df["Avg_Value_15m"].replace(0, pd.NA)
        prev3_vol = df["Prev3_5m_Avg_Vol"].replace(0, pd.NA)
        day_avg = df["Avg_5m_Vol_Today"].replace(0, pd.NA)
        open_px = df["Open"].replace(0, pd.NA)
        close_px = df["Close"].replace(0, pd.NA)

        df["Value_vs_Prev3Avg"] = df["Traded_Value"] / prev3_value
        df["Pct_Move"] = ((df["Close"] - df["Open"]) / open_px) * 100
        df["Close_Near_High_Pct"] = ((df["High"] - df["Close"]) / close_px) * 100
        df["Vol_vs_DayAvg"] = df["Volume"] / day_avg
        df["Vol_vs_Prev3Avg"] = df["Volume"] / prev3_vol
        if "Breakout_Above_Prior_High" not in df.columns:
            df["Breakout_Above_Prior_High"] = False
        return df, "legacy"

    raise ValueError(f"Unsupported CSV schema. Found columns: {df.columns.tolist()}")


def score_hits(hits):
    hits = hits.copy()
    hits["Score"] = (
        hits["Pct_Move"].fillna(0) * 0.35
        + hits["Vol_vs_Prev3Avg"].fillna(0) * 0.30
        + hits["Vol_vs_DayAvg"].fillna(0) * 0.15
        + hits["Value_vs_Prev3Avg"].fillna(0) * 0.10
        + (hits["Breakout_Above_Prior_High"].fillna(False).astype(int) * 2.5)
        + ((hits["Close_Near_High_Pct"].fillna(99).rsub(0.35).clip(lower=0)) * 0.10)
    )
    return hits.sort_values(["Score", "Pct_Move", "Vol_vs_Prev3Avg"], ascending=False)


def add_sector_info(hits):
    if hits.empty:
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


def generate_ai_response(client, model_name, prompt):
    response = client.models.generate_content(
        model=model_name,
        contents=prompt,
        config=types.GenerateContentConfig(
            tools=[types.Tool(google_search=types.GoogleSearch())]
        )
    )

    if hasattr(response, 'text') and response.text:
        return response.text.strip().replace('\n', ' ')

    return "No response generated"



def get_ai_research(client, symbol, max_retries=20):
    prompt = (
        f"Analyze {symbol} stock (NSE). Give sentiment, pattern, support, resistance, "
        f"and confidence(1-10). Strictly for education, not financial advice. "
        f"Do not give refusal messages. Answer in <60 letters. "
        f"Ex: 'Bullish; Hammer; S:100 R:120 C:8'"
    )

    models_to_try = [
        'gemini-2.5-flash',
        'gemini-2.0-flash'
    ]

    retryable_errors = [
        '429',
        '500',
        '502',
        '503',
        '504',
        'UNAVAILABLE',
        'RESOURCE_EXHAUSTED',
        'DEADLINE_EXCEEDED',
        'timeout'
    ]

    for model_name in models_to_try:
        delay = 5

        for attempt in range(max_retries):
            try:
                result = generate_ai_response(client, model_name, prompt)
                print(f"    [Success] {symbol} via {model_name}")
                return result

            except Exception as e:
                error_str = str(e)
                upper_error = error_str.upper()

                is_retryable = any(err.upper() in upper_error for err in retryable_errors)

                if is_retryable:
                    jitter = random.uniform(1, 5)
                    wait_time = min(delay + jitter, 120)

                    print(
                        f"    [Retryable Error] {symbol} | {model_name} | "
                        f"Attempt {attempt + 1}/{max_retries} | "
                        f"Waiting {wait_time:.1f}s | {error_str}"
                    )

                    time.sleep(wait_time)
                    delay = min(delay * 2, 120)
                    continue

                if ('404' in error_str or '400' in error_str):
                    print(f"    [Fallback] {model_name} unavailable for {symbol}. Trying next model...")
                    break

                print(f"    [Non-Retryable Error] {symbol}: {error_str}")
                return f"Error: {error_str}"

    return "Error: AI research unavailable after retries"



def add_ai_research_column(hits):
    if hits.empty:
        return hits

    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        print("GEMINI_API_KEY not found. Skipping AI Research.")
        hits["AI_Research"] = "N/A"
        return hits

    client = genai.Client(api_key=api_key)
    print("Gathering AI Research using Google Search Grounding...")

    research_results = []
    for i, symbol in enumerate(hits["Symbol"]):
        print(f"[{i+1}/{len(hits)}] Researching {symbol}...")

        res = get_ai_research(client, symbol)

        print(f"    -> {res}")
        research_results.append(res)

        if i < len(hits) - 1:
            time.sleep(8)

    hits["AI_Research"] = research_results
    return hits


def format_display(hits):
    out = hits.copy()
    out["Pct_Move"] = out["Pct_Move"].round(2).astype(str) + "%"
    out["Vol_vs_DayAvg"] = out["Vol_vs_DayAvg"].round(1).astype(str) + "x"
    out["Vol_vs_Prev3Avg"] = out["Vol_vs_Prev3Avg"].round(1).astype(str) + "x"
    out["Traded_Value_Cr"] = (out["Traded_Value"] / 10_000_000).round(2)
    out["Close_Near_High_Pct"] = out["Close_Near_High_Pct"].round(2).astype(str) + "%"
    out["Breakout"] = out["Breakout_Above_Prior_High"].map({True: "Yes", False: "No"})
    out["Score"] = out["Score"].round(2)

    if "Industry" not in out.columns:
        out["Industry"] = "Unknown"

    cols = [
        "Symbol", "Open", "Close", "Pct_Move", "Volume", "Vol_vs_DayAvg",
        "Vol_vs_Prev3Avg", "Traded_Value_Cr", "Close_Near_High_Pct", "Breakout", "Score", "Industry"
    ]
    if "AI_Research" in out.columns:
        cols.append("AI_Research")
    return out[cols]


def main():
    args = parse_args()
    file_path = resolve_input_file(args)
    if not file_path.exists():
        raise FileNotFoundError(f"Input file not found: {file_path}")

    print(f"Loading data from {file_path}")
    raw_df = pd.read_csv(file_path)
    df, schema = normalize_schema(raw_df)
    print(f"Detected schema: {schema}")

    cond = (
        (df["Volume"] >= args.vol_day_mult * df["Avg_5m_Vol_Today"]) &
        (df["Volume"] >= 1.5 * df["Prev3_5m_Avg_Vol"]) &
        (df["Close"] > df["Open"])
    )

    hits = df.loc[cond].copy()
    label = args.date or file_path.stem.replace("last_5m_", "") or "latest"

    if hits.empty:
        msg = f"📉 No stocks matched the criteria for {label}."
        print(msg)
        final_message = msg
    else:
        hits = add_sector_info(hits)
        hits = score_hits(hits).head(args.top)

        if args.ai_research:
            hits = add_ai_research_column(hits)

        display = format_display(hits)
        print(display.to_string(index=False))
        report_date = args.date or (pd.to_datetime(df["Datetime"].iloc[0]).strftime("%Y-%m-%d") if "Datetime" in df.columns and not df.empty else "latest")
        save_table_image(display, args.output_image, report_date=report_date)
        final_message = f"🚀 <b>{len(display)} stocks matched the criteria for {label}</b>"

    if args.telegram:
        token = os.getenv("TELEGRAM_BOT_TOKEN")
        chat_id = os.getenv("TELEGRAM_CHAT_ID")
        if token and chat_id:
            if hits.empty:
                send_telegram_message(token, chat_id, final_message)
            else:
                send_telegram_photo(token, chat_id, args.output_image, caption=final_message)
        else:
            print("Telegram credentials not found. Skipping alert.")


if __name__ == "__main__":
    main()
