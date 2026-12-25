import re
import urllib.parse
import requests


def _expand_short_url(url: str) -> str:
    """Expands shortened Google Maps links (maps.app.goo.gl / goo.gl/maps)."""
    if "goo.gl" not in url.lower():
        return url
    try:
        resp = requests.head(url, allow_redirects=True, timeout=8)
        if resp.url and "goo.gl" not in resp.url.lower():
            return resp.url
        resp = requests.get(url, allow_redirects=True, timeout=8)
        return resp.url or url
    except Exception:
        return url


def extract_shop_from_maps_url(url: str) -> tuple[str | None, str]:
    """
    Extracts (shop_name, suggested_tone) directly from a Google Maps URL
    (supports full /maps/place/... links, ?q=... links, and short maps.app.goo.gl links).
    """
    url = (url or "").strip()
    if not url:
        return None, "Warm, polite, and solution-oriented"

    expanded = _expand_short_url(url)

    name = None
    m = re.search(r"/maps/place/([^/]+)", expanded)
    if m:
        name = urllib.parse.unquote_plus(m.group(1)).strip()
    else:
        parsed = urllib.parse.urlparse(expanded)
        qs = urllib.parse.parse_qs(parsed.query)
        if qs.get("q"):
            name = urllib.parse.unquote_plus(qs["q"][0]).strip()

    low = (name or "").lower()
    if any(k in low for k in ["cake", "baker", "bakery", "icecream", "ice cream", "cafe", "coffee", "dessert", "sweet", "pizza", "burger"]):
        tone = "Friendly & energetic"
    elif any(k in low for k in ["clinic", "hospital", "dental", "doctor", "diagnostic", "law", "legal", "bank", "finance", "consult"]):
        tone = "Professional & formal"
    else:
        tone = "Warm, polite, and solution-oriented"

    return name, tone