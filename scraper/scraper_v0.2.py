import io
import json
from google import genai
import pdfplumber
from playwright.sync_api import sync_playwright
from pydantic import BaseModel
import requests
import trafilatura
from dotenv import load_dotenv

load_dotenv()
client = genai.Client()


# 1. Define your exact HTML template schema using Pydantic
class SpecialItem(BaseModel):
  id: str
  days: list[str]  # e.g., ["Tuesday"], ["Friday", "Saturday"], or ["Monthly"]
  title: str
  Description: str


class RestaurantSpecialsOutput(BaseModel):
  specials: list[SpecialItem]


# 2. Universal Fetcher: Converts any source type into clean plain text
def extract_raw_text(url: str, source_type: str) -> str:
  headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}

  if source_type == "static_html":
    downloaded = trafilatura.fetch_url(url)
    return trafilatura.extract(downloaded) or ""

  elif source_type == "dynamic_js":
    with sync_playwright() as p:
      browser = p.chromium.launch(headless=True)
      page = browser.new_page()
      page.goto(url, wait_until="networkidle", timeout=20000)
      text = page.inner_text("body")
      browser.close()
      return text

  elif source_type == "pdf":
    resp = requests.get(url, headers=headers, timeout=15)
    resp.raise_for_status()
    with pdfplumber.open(io.BytesIO(resp.content)) as pdf:
      return "\n".join(page.extract_text() or "" for page in pdf.pages)

  return ""


# 3. Universal Normalizer: Maps messy text into your exact JSON structure
def parse_specials_with_ai(
    raw_text: str, restaurant_slug: str
) -> list[dict]:
  client = genai.Client()  # Uses GEMINI_API_KEY environment variable

  prompt = f"""
    Extract all daily, weekly, or monthly food and drink specials from the following restaurant text.
    - Map days strictly to: "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday", or "Monthly".
    - If a special runs every day, list all 7 days.
    - Format IDs sequentially as "{restaurant_slug}-1", "{restaurant_slug}-2", etc.
    - Keep shortDescription under 90 characters for UI cards.
    - If no specials are found, return an empty list.

    Restaurant Text:
    {raw_text[:12000]}
    """

  response = client.models.generate_content(
      model="gemini-3.5-flash-lite",
      contents=prompt,
      config={
          "response_mime_type": "application/json",
          "response_schema": RestaurantSpecialsOutput,
      },
  )

  parsed = json.loads(response.text)
  return parsed.get("specials", [])


# 4. Main Pipeline Runner
def run_all_scrapers(config_file="restaurant_config.json"):
  with open(config_file, "r", encoding="utf-8") as f:
    restaurants = json.load(f)

  final_output = []

  for r in restaurants:
    print(f"Processing {r['name']} ({r['source_type']})...")
    try:
      raw_text = extract_raw_text(r["url"], r["source_type"])
      slug = r["name"].lower().replace(" ", "").replace("'", "")[:10]
      specials = parse_specials_with_ai(raw_text, slug)

      r_entry = {
          "id": r["id"],
          "name": r["name"],
          "logo": r["logo"],
          "isFeatured": r.get("isFeatured", False),
          "address": r["address"],
          "phone": r.get("phone", ""),
          "hours": r.get("hours", ""),
          "specials": specials,
      }
      final_output.append(r_entry)
      print(f"  -> Extracted {len(specials)} specials.")
    except Exception as e:
      print(f"  -> Failed for {r['name']}: {e}")

  with open("all_restaurants_data.json", "w", encoding="utf-8") as f:
    json.dump(final_output, f, indent=2)


if __name__ == "__main__":
  run_all_scrapers()