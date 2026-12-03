from datetime import datetime
import json
from bs4 import BeautifulSoup
import requests


def scrape_walts_to_clean_json(output_filename="walts_pub_data.json"):
  url = "https://waltspub.com/specials"

  headers = {
      "User-Agent": (
          "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
          "AppleWebKit/537.36 (KHTML, like Gecko) "
          "Chrome/120.0.0.0 Safari/537.36"
      )
  }

  try:
    print(f"Fetching data from {url}...")
    response = requests.get(url, headers=headers)
    response.raise_for_status()
  except requests.exceptions.RequestException as e:
    print(f"Error fetching the webpage: {e}")
    return

  soup = BeautifulSoup(response.text, "html.parser")
  elements = soup.find_all(["p", "div", "li", "span", "h3", "h4"])
  raw_text_blocks = [el.get_text(" ", strip=True) for el in elements]

  specials_list = []
  found_days = set()
  special_id_counter = 1

  # Scan scraped blocks and map them to clean titles and descriptions
  for text in raw_text_blocks:
    lower_text = text.lower()

    # 1. Kids Eat Free (Tuesday)
    if "kids eat free" in lower_text or ("tuesday" in lower_text and "kids" in lower_text):
      if "Tuesday" not in found_days:
        found_days.add("Tuesday")
        specials_list.append({
            "id": f"walts-{special_id_counter}",
            "days": ["Tuesday"],
            "title": "Kids Eat Free",
            "shortDescription": "Kids eat free with the purchase of an adult entrée.",
            "fullDescription": text if len(text) > 20 else "Join us every Tuesday for free kids meals with the purchase of an adult entrée."
        })
        special_id_counter += 1

    # 2. Wing Wednesday BOGO
    elif "wing" in lower_text or ("wednesday" in lower_text and "buy one" in lower_text):
      if "Wednesday" not in found_days:
        found_days.add("Wednesday")
        specials_list.append({
            "id": f"walts-{special_id_counter}",
            "days": ["Wednesday"],
            "title": "Wing Wednesday BOGO",
            "shortDescription": "Buy one regular order of wings, get one on us!",
            "fullDescription": text if len(text) > 20 else "In-house special: buy one regular order of wings, get one free every Wednesday."
        })
        special_id_counter += 1

    # 3. Weekend Dinner Specials (Friday / Saturday)
    elif "dinner specials" in lower_text and ("friday" in lower_text or "saturday" in lower_text):
      days_list = []
      if "friday" in lower_text: days_list.append("Friday")
      if "saturday" in lower_text: days_list.append("Saturday")
      if not days_list: days_list = ["Friday", "Saturday"]
      
      key_combo = tuple(sorted(days_list))
      if key_combo not in found_days:
        found_days.add(key_combo)
        specials_list.append({
            "id": f"walts-{special_id_counter}",
            "days": days_list,
            "title": "Weekend Dinner Specials",
            "shortDescription": "Special dinner menu starting at 5 PM.",
            "fullDescription": text if len(text) > 20 else "Enjoy our chef-curated dinner specials every Friday and Saturday starting at 5 PM."
        })
        special_id_counter += 1

    # 4. Sunday Brunch
    elif "brunch" in lower_text and "sunday" in lower_text:
      if "Sunday" not in found_days:
        found_days.add("Sunday")
        specials_list.append({
            "id": f"walts-{special_id_counter}",
            "days": ["Sunday"],
            "title": "Sunday Brunch",
            "shortDescription": "Serving brunch every Sunday.",
            "fullDescription": text if len(text) > 20 else "Relax and enjoy our dedicated Sunday brunch menu featuring classic morning favorites."
        })
        special_id_counter += 1

  # Construct the full restaurant dictionary matching your HTML template
  restaurant_data = {
      "id": 9,
      "name": "Walt's Pub & Grill",
      "logo": "../logos/walts.png",
      "isFeatured": False,
      "address": "1012 Kalberer Rd, West Lafayette, IN 47906",
      "phone": "(765) 464-2811",
      "hours": "11 AM - 10 PM Daily",
      "specials": specials_list,
  }

  # Save as formatted JSON
  with open(output_filename, "w", encoding="utf-8") as f:
    json.dump(restaurant_data, f, indent=2)

  print(f"Success! Saved clean, schema-matching data to '{output_filename}'.")

if __name__ == "__main__":
  scrape_walts_to_clean_json()