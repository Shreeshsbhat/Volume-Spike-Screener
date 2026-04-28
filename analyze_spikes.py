import argparse
import os
import time
from pathlib import Path

from google import genai
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
import requests

DEFAULT_DATA_FILE = "nifty_total_market_last_5min_data.csv"
DEFAULT_DATA_DIR = Path("data")
DEFAULT_IMAGE = "breakout_table.png"

UNIVERSE_URL = "https://archives.nseindia.com/content/indices/ind_niftytotalmarket_list.csv"


# -------------------- ARGUMENTS --------------------
def parse_args():
    p = argparse.ArgumentParser(description="Breakout Scanner")
    p.add_argument("--date")
    p.add_argument("--file")
    p.add_argument("--data-dir", default=str(DEFAULT_DATA_DIR))
    p.add_argument("--output-image", default=DEFAULT_IMAGE)
    p.add_argument("--vol-day-mult", type=float, default=4.0)
    p.add_argument("--top", type=int, default=20)
    p.add_argument("--telegram", action="store_true")
    p.add_argument("--ai-research", action="store_true")
    return p.parse_args()


# -------------------- FILE RESOLUTION --------------------
def resolve_input_file(args):
    if args.file:
        return Path(args.file)
    if args.date:
        return Path(args.data_dir) / f"last_5m_{args.date}.csv"
    return Path(DEFAULT_DATA_FILE)


# -------------------- TELEGRAM --------------------
def send_telegram_message(token, chat_id, text):
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    requests.post(url, json={"chat_id": chat_id, "text": text}, timeout=10)


def send_telegram_photo(token, chat_id, photo_path, caption=""):
    url = f"https://api.telegram.org/bot{token}/sendPhoto"
    with open(photo_path, "rb") as photo:
        requests.post(
            url,
            data={"chat_id": chat_id, "caption": caption},
            files={"photo": photo},
            timeout=30,
        )


# -------------------- IMAGE --------------------
def save_table_image(df, filename, report_date):
    fig, ax = plt.subplots(figsize=(16, max(3, len(df) * 0.4)))
    ax.axis("off")

    table = ax.table(
        cellText=df.values,
        colLabels=df.columns,
        loc="center",
        cellLoc="center",
    )

    table.auto_set_font_size(False)
    table.set_fontsize(9)

    plt.title(f"Breakout Scan ({report_date})")
    plt.savefig(filename, bbox_inches="tight", dpi=300)
    plt.close()


# -------------------- SCHEMA --------------------
def normalize_schema(df):
    df = df.copy()

    df["Traded_Value"] = df["Close"] * df["Volume"]
    df["Pct_Move"] = ((df["Close"] - df["Open"]) / df["Open"]) * 100
    df["Vol_vs_DayAvg"] = df["Volume"] / df["Avg_5m_Vol_Today"]
    df["Vol_vs_Prev3Avg"] = df["Volume"] / df["Prev3_5m_Avg_Vol"]
    df["Close_Near_High_Pct"] = ((df["High"] - df["Close"]) / df["Close"]) * 100

    return df


# -------------------- SCORING --------------------
def score_hits(df):
    df["Score"] = (
        df["Pct_Move"] * 0.4
        + df["Vol_vs_Prev3Avg"] * 0.3
        + df["Vol_vs_DayAvg"] * 0.2
    )
    return df.sort_values("Score", ascending=False)


# -------------------- AI --------------------
def get_ai_research(client, symbol, max_retries=3):
    prompt = (
        f"For {symbol} (NSE India), give sentiment, pattern, entry, SL, target, confidence in ONE line."
    )

    for attempt in range(max_retries):
        try:
            response = client.models.generate_content(
                model="gemini-2.0-flash",
                contents=prompt,
                config={
                    "tools": [{"google_search": {}}]
                },
            )

            return response.text.strip().replace("\n", " ")

        except Exception as e:
            err = str(e)

            if "429" in err:
                time.sleep(60)
            else:
                return f"Error: {err}"

    return "Error: retries exceeded"


def add_ai_research(df):
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        df["AI"] = "N/A"
        return df

    client = genai.Client(api_key=api_key)

    results = []
    for i, sym in enumerate(df["Symbol"]):
        print(f"[{i+1}/{len(df)}] {sym}")
        res = get_ai_research(client, sym)
        results.append(res)

        # free tier safe pacing
        time.sleep(4.2)

    df["AI"] = results
    return df


# -------------------- FORMAT --------------------
def format_display(df):
    out = df.copy()

    out["Pct_Move"] = out["Pct_Move"].round(2).astype(str) + "%"
    out["Vol_vs_DayAvg"] = out["Vol_vs_DayAvg"].round(1).astype(str) + "x"

    return out[
        ["Symbol", "Close", "Pct_Move", "Vol_vs_DayAvg", "Score", "AI"]
        if "AI" in out.columns
        else ["Symbol", "Close", "Pct_Move", "Vol_vs_DayAvg", "Score"]
    ]


# -------------------- MAIN --------------------
def main():
    args = parse_args()

    file_path = resolve_input_file(args)
    if not file_path.exists():
        raise FileNotFoundError(file_path)

    df = pd.read_csv(file_path)
    df = normalize_schema(df)

    cond = (
        (df["Volume"] > args.vol_day_mult * df["Avg_5m_Vol_Today"])
        & (df["Close"] > df["Open"])
    )

    hits = df.loc[cond].copy()

    if hits.empty:
        print("No results")
        return

    hits = score_hits(hits).head(args.top)

    if args.ai_research:
        # ⚠️ recommended limit for free tier
        hits = hits.head(10)
        hits = add_ai_research(hits)

    display = format_display(hits)

    print(display.to_string(index=False))

    save_table_image(display, args.output_image, "latest")

    if args.telegram:
        token = os.getenv("TELEGRAM_BOT_TOKEN")
        chat_id = os.getenv("TELEGRAM_CHAT_ID")

        if token and chat_id:
            send_telegram_photo(token, chat_id, args.output_image, "Breakout Results")


if __name__ == "__main__":
    main()
