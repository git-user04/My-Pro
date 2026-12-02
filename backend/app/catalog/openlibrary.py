import json
import re
import urllib.request

URL = "https://openlibrary.org/api/books?bibkeys=ISBN:{isbn}&format=json&jscmd=data"


def lookup(isbn13):
    """Returns (data_or_None, service_available). Never raises: manual entry must always work (FR-C7)."""
    req = urllib.request.Request(URL.format(isbn=isbn13), headers={"User-Agent": "TextSwap/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:  # noqa: S310 (fixed https URL)
            payload = json.load(resp)
    except Exception:
        return None, False
    entry = payload.get(f"ISBN:{isbn13}")
    if not entry or not entry.get("title"):
        return None, True
    year = re.search(r"(1[89]\d\d|20\d\d)", entry.get("publish_date", "") or "")
    return {
        "isbn": isbn13,
        "title": entry["title"],
        "author": ", ".join(a["name"] for a in entry.get("authors", [])) or "",
        "publisher": ", ".join(p["name"] for p in entry.get("publishers", []))[:200] or None,
        "publish_year": int(year.group(1)) if year else None,
        "edition": None,
    }, True
