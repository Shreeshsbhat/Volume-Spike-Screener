import os
from google import genai
from google.genai import types

def test_api():
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        print("No API key, testing with a fake one to check structure.")
        api_key = "fake_key"
    
    try:
        client = genai.Client(api_key=api_key)
        print("Client created successfully.")
        
        prompt = "For INFY stock (NSE India), briefly summarize sentiment."
        
        print("Attempting to configure tools...")
        config = types.GenerateContentConfig(
            tools=[types.Tool(google_search=types.GoogleSearch())]
        )
        print("Config created successfully.")
        
    except Exception as e:
        print("Error:", repr(e))

if __name__ == "__main__":
    test_api()
