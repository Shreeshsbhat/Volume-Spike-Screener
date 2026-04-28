import os
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

class A(BaseModel):
    symbol: str = Field(description="The stock ticker symbol")

client = genai.Client(api_key=os.environ.get("GEMINI_API_KEY"))
res = client.models.generate_content(
    model='gemini-2.5-flash',
    contents='Find a trending NSE stock today with bullish news. Return JSON.',
    config=types.GenerateContentConfig(
        response_mime_type='application/json',
        response_schema=A,
        tools=[types.Tool(google_search=types.GoogleSearch())]
    )
)
print(res.text)
