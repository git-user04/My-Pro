import secrets

from flask import Blueprint, g, jsonify, session
from sqlalchemy import text

from ..extensions import db
from ..utils.errors import ApiError
from ..utils.validators import clean_str, json_body, validate_password, validate_phone
from . import services
from .decorators import login_required

bp = Blueprint("profile", __name__, url_prefix="/api/me")


@bp.get("")
@login_required
def get_me():
    return jsonify({"user": services.public_user(g.user)})


@bp.put("")
@login_required
def update_me():
    data = json_body()
    name = clean_str(data.get("name", g.user.name), "Name", 2, 100)
    city = clean_str(data.get("city", g.user.city), "City", 2, 100)
    phone = validate_phone(data["contact_phone"]) if "contact_phone" in data else g.user.contact_phone
    notify = data.get("notify_email", bool(g.user.notify_email))
    if not isinstance(notify, bool):
        raise ApiError("validation_error", "notify_email must be true or false.")
    db.session.execute(
        text("UPDATE users SET name=:n, city=:c, contact_phone=:p, notify_email=:e WHERE id=:i"),
        {"n": name, "c": city, "p": phone, "e": int(notify), "i": g.user.id},
    )
    db.session.commit()
    return jsonify({"user": services.public_user(services.get_user_by_id(g.user.id))})


@bp.post("/password")
@login_required
def change_password():
    data = json_body()
    if not services.check_password(data.get("current_password") or "", g.user.password_hash):
        raise ApiError("invalid_credentials", "Current password is incorrect.", 403)
    new = validate_password(data.get("new_password"))
    db.session.execute(text("UPDATE users SET password_hash=:p WHERE id=:i"),
                       {"p": services.hash_password(new), "i": g.user.id})
    db.session.commit()
    return jsonify({"message": "Password changed."})


@bp.delete("")
@login_required
def delete_account():
    """FR-A7: withdraw listings, close open requests, anonymise the row (rows others reference are kept)."""
    data = json_body()
    if not services.check_password(data.get("password") or "", g.user.password_hash):
        raise ApiError("invalid_credentials", "Password is incorrect.", 403)
    uid = g.user.id
    ex = db.session.execute
    ex(text("UPDATE listings SET status='withdrawn' WHERE seller_id=:u AND status IN ('active','reserved')"), {"u": uid})
    ex(text("""UPDATE exchange_requests r JOIN listings l ON l.id = r.listing_id
               SET r.status='declined' WHERE l.seller_id=:u AND r.status IN ('pending','queued','accepted')"""), {"u": uid})
    ex(text("UPDATE exchange_requests SET status='cancelled' WHERE buyer_id=:u AND status IN ('pending','queued','accepted')"), {"u": uid})
    ex(text("UPDATE wanted_posts SET active=0 WHERE buyer_id=:u"), {"u": uid})
    ex(text("""UPDATE users SET status='deleted', name='Deleted user', email=:e, contact_phone=NULL,
               password_hash=:p, email_verified=0 WHERE id=:u"""),
       {"e": f"deleted-{uid}@deleted.invalid", "p": services.hash_password(secrets.token_hex(16)), "u": uid})
    db.session.commit()
    session.clear()
    return jsonify({"message": "Your account has been deleted."})
