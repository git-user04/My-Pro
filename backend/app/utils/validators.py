import re

from .errors import ApiError

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
PHONE_RE = re.compile(r"^\+?[0-9 \-]{7,15}$")
COMMON_PASSWORDS = {
    "password", "password1", "12345678", "123456789", "qwerty123", "iloveyou",
    "admin123", "welcome1", "letmein1", "abc12345", "password123", "qwertyuiop",
}


def clean_str(value, field, min_len=1, max_len=255, required=True):
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            raise ApiError("validation_error", f"{field} is required.")
        return None
    if not isinstance(value, str):
        raise ApiError("validation_error", f"{field} must be text.")
    value = " ".join(value.split())
    if len(value) < min_len or len(value) > max_len:
        raise ApiError("validation_error", f"{field} must be {min_len}-{max_len} characters.")
    return value


def validate_email(value):
    email = clean_str(value, "Email", max_len=255).lower()
    if not EMAIL_RE.match(email):
        raise ApiError("validation_error", "Enter a valid email address.")
    return email


def validate_password(value):
    """Min 8 chars, at most 72 bytes (bcrypt limit), a letter and a digit, not a common password."""
    if not isinstance(value, str):
        raise ApiError("validation_error", "Password is required.")
    if len(value) < 8:
        raise ApiError("weak_password", "Password must be at least 8 characters.")
    if len(value.encode("utf-8")) > 72:
        raise ApiError("weak_password", "Password must be 72 bytes or fewer.")
    if not re.search(r"[A-Za-z]", value) or not re.search(r"\d", value):
        raise ApiError("weak_password", "Password needs at least one letter and one number.")
    if value.lower() in COMMON_PASSWORDS:
        raise ApiError("weak_password", "That password is too common. Choose another.")
    return value


def validate_phone(value):
    value = clean_str(value, "Phone", max_len=20, required=False)
    if value and not PHONE_RE.match(value):
        raise ApiError("validation_error", "Enter a valid phone number.")
    return value


def json_body():
    from flask import request

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ApiError("invalid_json", "Send a JSON object in the request body.")
    return data


def _isbn13_check(body12):
    return str((10 - sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(body12)) % 10) % 10)


def normalize_isbn(value):
    """Accepts ISBN-10 or ISBN-13 (hyphens/spaces ok), validates the checksum, returns ISBN-13."""
    bad = ApiError("invalid_isbn", "That ISBN is not valid. Check the digits and try again.")
    if not isinstance(value, str):
        raise bad
    s = re.sub(r"[\s\-]", "", value).upper()
    if re.fullmatch(r"\d{9}[\dX]", s):
        total = sum((10 - i) * (10 if ch == "X" else int(ch)) for i, ch in enumerate(s))
        if total % 11:
            raise bad
        body = "978" + s[:9]
        return body + _isbn13_check(body)
    if re.fullmatch(r"\d{13}", s) and s[:3] in ("978", "979") and _isbn13_check(s[:12]) == s[12]:
        return s
    raise bad
