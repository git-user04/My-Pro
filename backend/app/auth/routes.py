from flask import Blueprint, g, jsonify, session
from sqlalchemy import text

from ..extensions import db, limiter
from ..security import get_csrf_token
from ..utils.errors import ApiError
from ..utils.validators import clean_str, json_body, validate_email, validate_password
from . import services
from .decorators import login_required

bp = Blueprint("auth", __name__, url_prefix="/api/auth")

GENERIC_FORGOT = {"message": "If that email has an account, a reset link is on its way."}


def _start_session(user):
    csrf = session.get("csrf")
    session.clear()  # prevents session fixation
    session.permanent = True
    session["user_id"] = user.id
    if csrf:
        session["csrf"] = csrf


@bp.get("/csrf")
def csrf():
    return jsonify({"csrf_token": get_csrf_token()})


@bp.post("/register")
@limiter.limit("10 per hour")
def register():
    data = json_body()
    name = clean_str(data.get("name"), "Name", 2, 100)
    email = validate_email(data.get("email"))
    password = validate_password(data.get("password"))
    city = clean_str(data.get("city"), "City", 2, 100)
    if data.get("accept_terms") is not True:
        raise ApiError("terms_required", "You must accept the Terms of Use and confirm you are 16 or older.")
    user = services.create_user(name, email, password, city)
    services.send_verification_email(user)
    _start_session(user)
    return jsonify({"user": services.public_user(user),
                    "message": "Account created. Check your email to verify it."}), 201


@bp.post("/login")
@limiter.limit("10 per minute")
def login():
    data = json_body()
    email = validate_email(data.get("email"))
    password = data.get("password")
    if not isinstance(password, str) or not password:
        raise ApiError("validation_error", "Password is required.")
    user = services.authenticate(email, password)
    _start_session(user)
    return jsonify({"user": services.public_user(user)})


@bp.post("/logout")
def logout():
    csrf = session.get("csrf")
    session.clear()
    if csrf:
        session["csrf"] = csrf
    return jsonify({"message": "Logged out."})


@bp.get("/verify/<token>")
def verify(token):
    user_id = services.consume_token(token, "verify_email")
    db.session.execute(text("UPDATE users SET email_verified = 1 WHERE id = :i"), {"i": user_id})
    db.session.commit()
    return jsonify({"message": "Email verified. You can now list and request books."})


@bp.post("/resend-verification")
@login_required
@limiter.limit("5 per hour")
def resend_verification():
    if g.user.email_verified:
        return jsonify({"message": "Your email is already verified."})
    services.send_verification_email(g.user)
    return jsonify({"message": "Verification email sent."})


@bp.post("/forgot")
@limiter.limit("5 per hour")
def forgot():
    email = validate_email(json_body().get("email"))
    user = services.get_user_by_email(email)
    if user and user.status == "active":
        services.send_reset_email(user)
    return jsonify(GENERIC_FORGOT)  # identical response whether or not the account exists


@bp.post("/reset")
@limiter.limit("10 per hour")
def reset():
    data = json_body()
    token = data.get("token")
    if not isinstance(token, str) or not token:
        raise ApiError("invalid_token", "This link is invalid or has expired. Request a new one.")
    password = validate_password(data.get("password"))
    user_id = services.consume_token(token, "reset_password")
    db.session.execute(
        text("UPDATE users SET password_hash = :p, failed_logins = 0, locked_until = NULL WHERE id = :i"),
        {"p": services.hash_password(password), "i": user_id},
    )
    db.session.commit()
    return jsonify({"message": "Password updated. You can log in now."})
