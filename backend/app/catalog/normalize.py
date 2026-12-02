import difflib
import re
import unicodedata


def norm_text(s):
    """Lowercase, strip accents/punctuation, collapse spaces. Falls back to casefold for non-Latin scripts."""
    folded = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower().replace("&", " and ")
    out = re.sub(r"[^a-z0-9]+", " ", folded).strip()
    return out or re.sub(r"\s+", " ", s.casefold()).strip()


def norm_institution(s):
    return re.sub(r"^the ", "", norm_text(s))


def norm_course_code(s):
    """'cs 301', 'CS-301' and 'CS301' are the same course."""
    return re.sub(r"[\s\-]+", "", s).upper()


def like_escape(s):
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def similarity(a, b):
    return difflib.SequenceMatcher(None, a, b).ratio()
