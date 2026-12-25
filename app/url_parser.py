import re
import urllib.parse


def extract_shop_from_maps_url(url: str) -> tuple[str | None, str]:
    """
    Extracts (shop_name, suggested_tone) directly from a Google Maps URL.
    Supports:
      - https://www.google.com/maps/place/Shop+Name+Here/@lat,lng...
      - https://maps.google.com/?q=Shop+Name+Here
    """
    url = (url or "").strip()
    if not url:
        return None, "Warm, polite, and solution-oriented"

    name = None
    # Pattern 1: /maps/place/<NAME>/
    m = re.search(r"/maps/place/([^/]+)", url)
    if m:
        raw = m.group(1)
        name = urllib.parse.unquote_plus(raw).strip()
    else:
        # Pattern 2: ?q=<NAME>
        parsed = urllib.parse.urlparse(url)
        qs = urllib.parse.parse_qs(parsed.query)
        if qs.get("q"):
            name = urllib.parse.unquote_plus(qs["q"][0]).strip()

    # Auto-detect best Reply Style from shop name keywords
    low = (name or "").lower()
    if any(k in low for k in ["cake", "baker", "bakery", "icecream", "ice cream", "cafe", "coffee", "dessert", "sweet", "pizza", "burger"]):
        tone = "Friendly & energetic"
    elif any(k in low for k in ["clinic", "hospital", "dental", "doctor", "diagnostic", "law", "legal", "bank", "finance", "consult"]):
        tone = "Professional & formal"
    else:
        tone = "Warm, polite, and solution-oriented"

    return name, tone