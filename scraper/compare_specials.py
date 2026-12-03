import json
import os
from bs4 import BeautifulSoup
import requests


def fetch_live_specials():
  """Scrapes the live website and returns a normalized dictionary of specials."""
  url = "https://waltspub.com/specials"
  headers = {
      "User-Agent": (
          "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
          "AppleWebKit/537.36 (KHTML, like Gecko) "
          "Chrome/120.0.0.0 Safari/537.36"
      )
  }

  try:
    response = requests.get(url, headers=headers, timeout=10)
    response.raise_for_status()
  except requests.exceptions.RequestException as e:
    print(f"❌ Error fetching live website: {e}")
    return None

  soup = BeautifulSoup(response.text, "html.parser")
  elements = soup.find_all(["p", "div", "li", "span", "h3", "h4"])
  raw_text_blocks = [el.get_text(" ", strip=True) for el in elements]

  # Map live specials using the same structure as your JSON file
  live_specials = {}

  for text in raw_text_blocks:
    lower_text = text.lower()

    if "kids eat free" in lower_text or (
        "tuesday" in lower_text and "kids" in lower_text
    ):
      live_specials["Kids Eat Free"] = {
          "days": ["Tuesday"],
          "fullDescription": text,
      }
    elif "wing" in lower_text or (
        "wednesday" in lower_text and "buy one" in lower_text
    ):
      live_specials["Wing Wednesday BOGO"] = {
          "days": ["Wednesday"],
          "fullDescription": text,
      }
    elif "dinner specials" in lower_text and (
        "friday" in lower_text or "saturday" in lower_text
    ):
      days_list = []
      if "friday" in lower_text:
        days_list.append("Friday")
      if "saturday" in lower_text:
        days_list.append("Saturday")
      live_specials["Weekend Dinner Specials"] = {
          "days": days_list or ["Friday", "Saturday"],
          "fullDescription": text,
      }
    elif "brunch" in lower_text and "sunday" in lower_text:
      live_specials["Sunday Brunch"] = {
          "days": ["Sunday"],
          "fullDescription": text,
      }

  return live_specials, raw_text_blocks


def compare_with_json(json_filename="walts_pub_data.json"):
  """Compares the local JSON file against the live website data."""
  if not os.path.exists(json_filename):
    print(
        f"❌ Local file '{json_filename}' not found. Run your scraper first!"
    )
    return

  # 1. Load local JSON data
  with open(json_filename, "r", encoding="utf-8") as f:
    local_data = json.load(f)

  local_specials = {
      item["title"]: item for item in local_data.get("specials", [])
  }

  # 2. Fetch live website data
  print("Checking live website for changes...\n")
  result = fetch_live_specials()
  if not result:
    return

  live_specials, raw_blocks = result
  changes_found = False

  # 3. Compare Local vs. Live
  print("--- Comparison Report ---")

  # Check for removed or modified specials
  for title, local_item in local_specials.items():
    if title not in live_specials:
      print(
          f"⚠️  REMOVED/MISSING ON SITE: '{title}' (was on"
          f" {', '.join(local_item['days'])})"
      )
      changes_found = True
    else:
      live_item = live_specials[title]
      # Compare days
      if sorted(local_item["days"]) != sorted(live_item["days"]):
        print(
            f"🔄 DAYS CHANGED for '{title}': Local={local_item['days']} vs"
            f" Live={live_item['days']}"
        )
        changes_found = True

      # Check if the live description text differs significantly from saved fullDescription
      if (
          local_item["fullDescription"].strip()
          != live_item["fullDescription"].strip()
      ):
        print(f"📝 TEXT UPDATED for '{title}':")
        print(f"   Saved: {local_item['fullDescription']}")
        print(f"   Live:  {live_item['fullDescription']}\n")
        changes_found = True

  # Check for brand new specials added to the website
  for title, live_item in live_specials.items():
    if title not in local_specials:
      print(
          f"🆕 NEW SPECIAL FOUND: '{title}' on {', '.join(live_item['days'])}"
      )
      print(f"   Details: {live_item['fullDescription']}\n")
      changes_found = True

  # Check if any completely unknown day-of-week specials appeared on the site
  days_of_week = [
      "monday",
      "tuesday",
      "wednesday",
      "thursday",
      "friday",
      "saturday",
      "sunday",
  ]
  known_keywords = ["kids", "wing", "dinner specials", "brunch"]

  for block in set(raw_blocks):
    lower = block.lower()
    if 15 < len(block) < 300 and any(day in lower for day in days_of_week):
      if not any(kw in lower for kw in known_keywords):
        print(f"🔎 UNRECOGNIZED DAY MENTION ON SITE (Review manually):")
        print(f"   \"{block}\"\n")
        changes_found = True

  if not changes_found:
    print("✅ Everything matches! Your JSON file is completely up to date.")


if __name__ == "__main__":
  compare_with_json()