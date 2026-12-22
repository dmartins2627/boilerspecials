import io
import json
import logging
from pathlib import Path
import time
from urllib.parse import urljoin

from dotenv import load_dotenv
from google import genai
from google.genai import errors, types
import pdfplumber
from playwright.sync_api import sync_playwright
from pydantic import BaseModel
import requests
import trafilatura

BASE_DIR = Path(r"C:\Boiler Specials")
VERSION_DIR = BASE_DIR / "Version 1.0"
SCRAPER_DIR = VERSION_DIR / "scraper"
LOG_FILE = SCRAPER_DIR / "scraper.log"
CONFIG_FILE = SCRAPER_DIR / "restaurant_config.json"
OUTPUT_FILE = SCRAPER_DIR / "all_restaurants_data.json"
ENV_FILE = BASE_DIR / ".env"

BASE_DIR.mkdir(parents=True, exist_ok=True)
VERSION_DIR.mkdir(parents=True, exist_ok=True)

load_dotenv(dotenv_path=ENV_FILE)
client = genai.Client()

# Configure logging to write to scraper.log and stdout
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(LOG_FILE, encoding="utf-8"),
        logging.StreamHandler(),
    ],
)
logger = logging.getLogger(__name__)

TEXT_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-3.8-flash",
    "gemini-3.6-flash",
    "gemini-4-hydrogen",
]

IMAGE_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-3.5-flash",
    "gemini-3.6-flash",
    "gemini-3.8-flash",
    "gemini-4-hydrogen",
]

TRANSIENT_STATUS_CODES = {408, 429, 500, 502, 503, 504}
TRANSIENT_PHRASES = (
    "overloaded",
    "high demand",
    "unavailable",
    "resource exhausted",
    "quota",
    "rate limit",
    "temporarily",
)


# 1. Define your exact HTML template schema using Pydantic
class SpecialItem(BaseModel):
  id: str
  days: list[str]  # e.g., ["Tuesday"], ["Friday", "Saturday"], or ["Monthly"]
  title: str
  Description: str


class RestaurantSpecialsOutput(BaseModel):
  specials: list[SpecialItem]


def is_transient_error(exc: Exception) -> bool:
  if isinstance(exc, errors.APIError):
    if exc.code in TRANSIENT_STATUS_CODES:
      return True
    msg = (exc.message or "").lower()
    return any(phrase in msg for phrase in TRANSIENT_PHRASES)

  msg = str(exc).lower()
  if any(str(code) in msg for code in TRANSIENT_STATUS_CODES):
    return True
  return any(phrase in msg for phrase in TRANSIENT_PHRASES)


def generate_with_fallback(
    contents,
    models: list[str],
    context_label: str,
    config: dict | None = None,
    retry_delay_sec: float = 1.0,
) -> tuple[str, str]:
  """Tries models in order on transient errors and returns (response_text, model_used)."""
  last_error = None

  for idx, model_name in enumerate(models):
    logger.info(
        "[%s] Trying model '%s' (attempt %d/%d)",
        context_label,
        model_name,
        idx + 1,
        len(models),
    )
    try:
      response = client.models.generate_content(
          model=model_name,
          contents=contents,
          config=config,
      )
      text = response.text or ""
      logger.info("[%s] Succeeded using model '%s'", context_label, model_name)
      return text, model_name
    except Exception as exc:
      last_error = exc
      if is_transient_error(exc):
        logger.warning(
            "[%s] Model '%s' hit transient/overload error: %s",
            context_label,
            model_name,
            exc,
        )
        if idx < len(models) - 1:
          time.sleep(retry_delay_sec)
        continue

      logger.error(
          "[%s] Model '%s' failed with non-transient error: %s",
          context_label,
          model_name,
          exc,
      )
      raise

  logger.error(
      "[%s] All %d models failed. Last error: %s",
      context_label,
      len(models),
      last_error,
  )
  raise RuntimeError(
      f"[{context_label}] All fallback models failed: {last_error}"
  ) from last_error


# 2. Universal Text Fetcher: Converts text/pdf sources into plain text
def extract_raw_text(url: str, source_type: str) -> str:
  headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}

  if source_type == "static_html":
    downloaded = trafilatura.fetch_url(url)
    return trafilatura.extract(downloaded) or ""

  elif source_type == "dynamic_js":
    with sync_playwright() as p:
      browser = p.chromium.launch(headless=True)
      page = browser.new_page()
      page.goto(url, wait_until="networkidle", timeout=25000)

      # Scroll down to trigger any lazy-loaded promo cards or location specials
      page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
      page.wait_for_timeout(
          2000
      )  # Give dynamic blocks 2 seconds to finish rendering

      text = page.inner_text("body")
      browser.close()
      return text

  elif source_type == "menu_tab_js":
    with sync_playwright() as p:
      browser = p.chromium.launch(headless=True)
      page = browser.new_page()
      page.goto(url, wait_until="domcontentloaded", timeout=250000)
      page.wait_for_timeout(1500)

      menu_link = page.locator("#MenuPageNavigationLink").first
      if menu_link.count():
        menu_link.click()
        page.wait_for_selector("#menuPage.show", timeout=10000)
        page.wait_for_timeout(1000)

      page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
      page.wait_for_timeout(1500)

      if page.locator("#menuPage").count():
        cards = page.locator("#menuPage .specials_card").all_inner_texts()
        text = "\n---\n".join(c.strip() for c in cards if c.strip())
        if not text:
          text = page.locator("#menuPage").inner_text()
      else:
        text = page.inner_text("body")

      browser.close()
      return text

  elif source_type == "square_specials_js":
    with sync_playwright() as p:
      browser = p.chromium.launch(headless=True)
      page = browser.new_page()
      page.goto(url, wait_until="domcontentloaded", timeout=25000)
      page.wait_for_timeout(3000)

      # Grab links that look like specials categories
      links = page.locator("a").all()
      special_urls = []
      for link in links:
        text = (link.inner_text() or "").strip()
        href = link.get_attribute("href")
        if href and any(k in text.lower() for k in ("special", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "family meal")):
          full_url = urljoin(url, href)
          if full_url not in special_urls and full_url != url:
            special_urls.append(full_url)

      logger.info("Found %d Square specials links on %s", len(special_urls), url)

      sections = [f"=== MAIN PAGE ===\n{page.inner_text('body')}"]
      for s_url in special_urls[:10]:  # cap to avoid crawling the whole store
        try:
          page.goto(s_url, wait_until="domcontentloaded", timeout=25000)
          page.wait_for_timeout(2500)
          sections.append(f"=== {s_url} ===\n{page.inner_text('body')}")
        except Exception as e:
          logger.warning("Failed to load Square sub-page %s: %s", s_url, e)

      browser.close()
      return "\n\n".join(sections)

  elif source_type == "pdf":
    resp = requests.get(url, headers=headers, timeout=15)
    resp.raise_for_status()
    with pdfplumber.open(io.BytesIO(resp.content)) as pdf:
      return "\n".join(page.extract_text() or "" for page in pdf.pages)


  return ""


# 2b. Image Fetcher: Downloads flyer bytes (.png / .jpg)
def extract_image_bytes(url: str) -> bytes:
  headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
  resp = requests.get(url, headers=headers, timeout=15)
  resp.raise_for_status()
  return resp.content


def extract_page_images(
    url: str, min_width: int = 400, min_height: int = 400
) -> list[tuple[bytes, str]]:
  """Renders a page and downloads large embedded images (e.g., menu/specials graphics)."""
  headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
  image_urls = []

  with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page()
    page.goto(url, wait_until="networkidle", timeout=25000)
    page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    page.wait_for_timeout(2000)

    imgs = page.locator("img").all()
    for img in imgs:
      box = img.bounding_box()
      src = img.get_attribute("src") or img.get_attribute("data-src")
      if not src or not box:
        continue
      if box["width"] >= min_width and box["height"] >= min_height:
        full_url = urljoin(url, src)
        if full_url not in image_urls:
          image_urls.append(full_url)

    browser.close()

  logger.info("Found %d large embedded images on %s", len(image_urls), url)

  downloaded = []
  for img_url in image_urls:
    resp = requests.get(img_url, headers=headers, timeout=15)
    resp.raise_for_status()
    content_type = resp.headers.get("Content-Type", "image/png").split(";")[0]
    if not content_type.startswith("image/"):
      content_type = "image/png"
    downloaded.append((resp.content, content_type))

  return downloaded


# 3a. Text Normalizer: Maps text into your exact JSON structure via Gemini
def parse_specials_with_ai(
    raw_text: str, restaurant_slug: str
) -> tuple[list[dict], str | None]:
  if not raw_text.strip():
    logger.warning(
        "[%s] Empty raw text; skipping AI extraction", restaurant_slug
    )
    return [], None

  prompt = f"""
    Extract all daily, weekly, or monthly food and drink specials from the following restaurant text.
- Map days strictly to: "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday", or "Monthly".
- If a special runs every day, list all 7 days.
- Format IDs sequentially as "{restaurant_slug}-1", "{restaurant_slug}-2", etc.
- Provide a clean title and description.
- If no specials are found, return an empty list.

    Restaurant Text:
    {raw_text[:12000]}
    """

  response_text, model_used = generate_with_fallback(
      contents=prompt,
      models=TEXT_MODELS,
      context_label=f"{restaurant_slug}:text",
      config={
          "response_mime_type": "application/json",
          "response_schema": RestaurantSpecialsOutput,
      },
  )

  parsed = json.loads(response_text)
  return parsed.get("specials", []), model_used


# 3b. Vision Normalizer: Reads flyer images and maps them into your JSON structure
def parse_specials_from_images(
    images: list[tuple[bytes, str]], restaurant_slug: str
) -> tuple[list[dict], str | None]:
  if not images:
    logger.warning("[%s] No large images found on page", restaurant_slug)
    return [], None

  prompt = f"""
    Analyze these restaurant menu/specials flyer images. Extract all daily, weekly, or monthly food and drink specials.
- Map days strictly to: "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday", or "Monthly".
- If a special runs every day, list all 7 days.
- Format IDs sequentially as "{restaurant_slug}-1", "{restaurant_slug}-2", etc.
- Provide a clean title and description.
- Ignore regular menu items that do not have a specific day or monthly special.
- If no specials are found, return an empty list.
    """

  contents = [prompt] + [
      types.Part.from_bytes(data=img_bytes, mime_type=mime_type)
      for img_bytes, mime_type in images
  ]

  response_text, model_used = generate_with_fallback(
      contents=contents,
      models=IMAGE_MODELS,
      context_label=f"{restaurant_slug}:image",
      config={
          "response_mime_type": "application/json",
          "response_schema": RestaurantSpecialsOutput,
      },
  )

  parsed = json.loads(response_text)
  return parsed.get("specials", []), model_used


# 4. Main Pipeline Runner
def run_all_scrapers(
    config_file: Path = CONFIG_FILE,
    output_file: Path = OUTPUT_FILE,
):
  with open(config_file, "r", encoding="utf-8") as f:
    restaurants = json.load(f)

  logger.info("Starting scraper run for %d restaurants", len(restaurants))
  final_output = []

  for r in restaurants:
    name = r["name"]
    source_type = r["source_type"]
    slug = name.lower().replace(" ", "").replace("'", "")[:10]
    logger.info(
        "Processing '%s' (slug=%s, source_type=%s)", name, slug, source_type
    )

    try:
      if source_type in ["static_html", "dynamic_js", "menu_tab_js", "square_specials_js", "pdf"]:
        raw_text = extract_raw_text(r["url"], source_type)
        specials, model_used = parse_specials_with_ai(raw_text, slug)
      elif source_type == "image":
        img_bytes = extract_image_bytes(r["url"])
        specials, model_used = parse_specials_from_images(
            [(img_bytes, "image/png")], slug
        )
      elif source_type == "webpage_images":
        page_images = extract_page_images(r["url"])
        specials, model_used = parse_specials_from_images(page_images, slug)
      else:
        logger.warning(
            "[%s] Unknown source_type '%s'; skipping", slug, source_type
        )
        continue

      r_entry = {
          "id": r["id"],
          "name": name,
          "logo": r["logo"],
          "isFeatured": r.get("isFeatured", False),
          "address": r["address"],
          "phone": r.get("phone", ""),
          "specials": specials,
      }
      final_output.append(r_entry)
      logger.info(
          "[%s] Extracted %d specials using model '%s'",
          slug,
          len(specials),
          model_used or "none",
      )
    except Exception as e:
      logger.error("[%s] Failed for '%s': %s", slug, name, e)

  with open(output_file, "w", encoding="utf-8") as f:
    json.dump(final_output, f, indent=2)

  logger.info(
      "Scraper run finished. Wrote %d restaurants to %s",
      len(final_output),
      output_file,
  )


if __name__ == "__main__":
  run_all_scrapers()