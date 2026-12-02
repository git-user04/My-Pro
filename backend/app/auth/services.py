import hashlib
import secrets
from datetime import timedelta

import bcrypt
from flask import current_app
from sqlalchemy import text

from ..extensions import db
from ..utils.errors import ApiError
from ..utils.mailer import send_email
from ..utils.timeutil import utcnow

# A real bcrypt hash of a random string, used to equalise timing when an email is unknown.
_DUMMY_HASH = bcrypt.hashpw(secrets.token_bytes(16).hex().encode(), bcrypt.gensalt(4)).decode()


def hash_password(password):
    rounds = current_app.config["BCRYPT_ROUNDS"]
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds)).decode()


def check_password(password, password_hash):
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode())
    except ValueError:
        return False


def public_user(row):
    return {
        "id": row.id, "name": row.name, "email": row.email, "city": row.city,
        "role": row.role, "email_verified": bool(row.email_verified),
        "contact_phone": row.contact_phone, "notify_email": bool(row.notify_email),
    }


def get_user_by_id(user_id):
    return db.session.execute(text("SELECT * FROM users WHERE id = :id"), {"id": user_id}).first()


def get_user_by_email(email):
    return db.session.execute(text("SELECT * FROM users WHERE email = :e"), {"e": email}).first()


def create_user(name, email, password, city):
    if get_user_by_email(email):
        raise ApiError("email_taken", "An account with this email already exists.", 409)
    now = utcnow()
    res = db.session.execute(
        text("""INSERT INTO users (name, email, password_hash, city, terms_accepted_at)
                VALUES (:n, :e, :p, :c, :t)"""),
        {"n": name, "e": email, "p": hash_password(password), "c": city, "t": now},
    )
    db.session.commit()
    return get_user_by_id(res.lastrowid)


def _hash_token(raw):
    return hashlib.sha256(raw.encode()).hexdigest()


def issue_token(user_id, purpose, ttl):
    """Create a single-use token; older unused tokens for the same purpose stop working."""
    raw = secrets.token_urlsafe(32)
    db.session.execute(
        text("UPDATE auth_tokens SET used_at = :n WHERE user_id = :u AND purpose = :p AND used_at IS NULL"),
        {"n": utcnow(), "u": user_id, "p": purpose},
    )
    db.session.execute(
        text("""INSERT INTO auth_tokens (user_id, purpose, token_hash, expires_at)
                VALUES (:u, :p, :h, :x)"""),
        {"u": user_id, "p": purpose, "h": _hash_token(raw), "x": utcnow() + ttl},
    )
    db.session.commit()
    return raw


def consume_token(raw, purpose):
    row = db.session.execute(
        text("SELECT id, user_id, expires_at, used_at FROM auth_tokens WHERE token_hash = :h AND purpose = :p"),
        {"h": _hash_token(raw), "p": purpose},
    ).first()
    if not row or row.used_at is not None or row.expires_at < utcnow():
        raise ApiError("invalid_token", "This link is invalid or has expired. Request a new one.", 400)
    db.session.execute(text("UPDATE auth_tokens SET used_at = :n WHERE id = :i"), {"n": utcnow(), "i": row.id})
    return row.user_id


def send_verification_email(user):
    raw = issue_token(user.id, "verify_email", timedelta(hours=current_app.config["VERIFY_TOKEN_HOURS"]))
    link = f"{current_app.config['BASE_URL']}/verify.html?token={raw}"
    send_email(user.email, "Verify your TextSwap email",
               f"Hi {user.name},\n\nConfirm your email to start listing and requesting books:\n{link}\n\n"
               f"This link works for {current_app.config['VERIFY_TOKEN_HOURS']} hours.")


def send_reset_email(user):
    raw = issue_token(user.id, "reset_password", timedelta(minutes=current_app.config["RESET_TOKEN_MINUTES"]))
    link = f"{current_app.config['BASE_URL']}/reset.html?token={raw}"
    send_email(user.email, "Reset your TextSwap password",
               f"Hi {user.name},\n\nChoose a new password here:\n{link}\n\n"
               f"This link works for {current_app.config['RESET_TOKEN_MINUTES']} minutes. "
               "If you did not ask for this, ignore this email.")


def authenticate(email, password):
    """Returns the user row or raises ApiError. Generic message so emails cannot be enumerated."""
    bad = ApiError("invalid_credentials", "Email or password is incorrect.", 401)
    user = get_user_by_email(email)
    if not user:
        check_password(password, _DUMMY_HASH)
        raise bad
    now = utcnow()
    if user.locked_until and user.locked_until > now:
        mins = max(1, int((user.locked_until - now).total_seconds() // 60) + 1)
        raise ApiError("account_locked", f"Too many failed attempts. Try again in about {mins} minutes.", 429)
    if not check_password(password, user.password_hash):
        fails = user.failed_logins + 1
        if fails >= current_app.config["MAX_FAILED_LOGINS"]:
            db.session.execute(
                text("UPDATE users SET failed_logins = 0, locked_until = :l WHERE id = :i"),
                {"l": now + timedelta(minutes=current_app.config["LOCKOUT_MINUTES"]), "i": user.id},
            )
        else:
            db.session.execute(text("UPDATE users SET failed_logins = :f WHERE id = :i"), {"f": fails, "i": user.id})
        db.session.commit()
        raise bad
    if user.status != "active":
        raise ApiError("account_unavailable", "This account is not available. Contact support.", 403)
    db.session.execute(text("UPDATE users SET failed_logins = 0, locked_until = NULL WHERE id = :i"), {"i": user.id})
    db.session.commit()
    return user
