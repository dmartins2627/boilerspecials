import json
import os
import time
from typing import Any
import requests
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "restaurant_config.json"
OUTPUT_PATH = BASE_DIR / "restaurants_with_hours.json"

API_KEY = "AIzaSyDndIp2_gYGrU9SbVCeFDTW_6yOhddVZAU"
SEARCH_URL = "https://places.googleapis.com/v1/places:searchText"

# Request only the fields needed to avoid paying for higher-tier SKUs
FIELD_MASK = ",".join([
    "places.displayName",
    "places.formattedAddress",
    "places.currentOpeningHours.weekdayDescriptions",
    "places.currentOpeningHours.openNow",
    "places.regularOpeningHours.weekdayDescriptions",
    "places.regularOpeningHours.periods",
])


def fetch_opening_hours(name: str, address: str) -> dict[str, Any] | None:
    headers = {
        "Content-Type": "application/json",
        "X-Goog-Api-Key": API_KEY,
        "X-Goog-FieldMask": FIELD_MASK,
    }
    payload = {
        "textQuery": f"{name}, {address}",
        "includedType": "restaurant",
        "maxResultCount": 1,
    }

    response = requests.post(SEARCH_URL, headers=headers, json=payload, timeout=15)
    response.raise_for_status()
    places = response.json().get("places", [])
    if not places:
        return None

    place = places[0]
    current_hours = place.get("currentOpeningHours") or {}
    regular_hours = place.get("regularOpeningHours") or {}

    weekday_hours = (
        current_hours.get("weekdayDescriptions")
        or regular_hours.get("weekdayDescriptions")
        or []
    )

    return {
        "matched_name": (place.get("displayName") or {}).get("text"),
        "matched_address": place.get("formattedAddress"),
        "weekday_hours": weekday_hours,
        "periods": regular_hours.get("periods", []),
    }


def enrich_restaurants(restaurants: list[dict[str, Any]]) -> list[dict[str, Any]]:
    enriched = []
    for item in restaurants:
        updated = dict(item)
        hours_data = fetch_opening_hours(item["name"], item["address"])
        updated["hours"] = hours_data["weekday_hours"] if hours_data else None
        updated["hours_periods"] = hours_data["periods"] if hours_data else None
        enriched.append(updated)
        time.sleep(0.1)
    return enriched


if __name__ == "__main__":
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)

    result = enrich_restaurants(data)

    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2)