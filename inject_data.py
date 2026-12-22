from pathlib import Path
import json
import re

BASE_DIR = Path(__file__).resolve().parent
json_path = BASE_DIR / "scraper" / "all_restaurants_data.json"
html_path = BASE_DIR / "index.html"

# Validate JSON before touching index.html
data = json.loads(json_path.read_text(encoding="utf-8"))
pretty_json = json.dumps(data, indent=2, ensure_ascii=False)

# Prevent </script> inside any text field from closing the HTML tag early
safe_json = pretty_json.replace("</script>", "<\\/script>")

replacement_block = (
    "//BEGIN_RESTAURANT_DATA\n"
    f"{safe_json}\n"
    "    //END_RESTAURANT_DATA"
)

html = html_path.read_text(encoding="utf-8")
pattern = re.compile(
    r"//\s*BEGIN_RESTAURANT_DATA.*?//\s*END_RESTAURANT_DATA",
    flags=re.DOTALL,
)

if not pattern.search(html):
    raise RuntimeError("Missing //BEGIN_RESTAURANT_DATA or //END_RESTAURANT_DATA markers in index.html")

updated_html = pattern.sub(lambda _: replacement_block, html, count=1)
html_path.write_text(updated_html, encoding="utf-8")
print(f"Updated {html_path} with {len(data)} restaurants.")