from sqlalchemy import text

from app.extensions import db
from conftest import USER, Client


def q(app, sql, **p):
    with app.app_context():
        return db.session.execute(text(sql), p).first()


# ---------- registration ----------
def test_register_ok_hashes_password_and_sends_email(app, client):
    r = client.post("/api/auth/register", USER)
    assert r.status_code == 201
    body = r.get_json()
    assert body["user"]["email"] == "sana@example.com" and "password" not in str(body)
    row = q(app, "SELECT password_hash, email_verified FROM users WHERE email='sana@example.com'")
    assert row.password_hash.startswith("$2") and row.email_verified == 0
    assert len(app.extensions["outbox"]) == 1


def test_register_requires_terms(client):
    r = client.post("/api/auth/register", {**USER, "accept_terms": False})
    assert r.status_code == 400 and r.get_json()["error"]["code"] == "terms_required"


def test_register_duplicate_email_case_insensitive(registered):
    r = registered.post("/api/auth/register", {**USER, "email": "SANA@example.com"})
    assert r.status_code == 409


def test_register_validation(client):
    for bad in [{"email": "nope"}, {"name": "A"}, {"city": ""}]:
        assert client.post("/api/auth/register", {**USER, **bad}).status_code == 400


def test_password_rules(client):
    for pw in ["short1", "allletters", "12345678", "password123", "x" * 80 + "1"]:
        r = client.post("/api/auth/register", {**USER, "password": pw})
        assert r.status_code == 400 and r.get_json()["error"]["code"] == "weak_password", pw


# ---------- email verification ----------
def test_verify_flow_and_single_use(app, registered):
    tok = registered.last_token()
    assert registered.get(f"/api/auth/verify/{tok}").status_code == 200
    assert q(app, "SELECT email_verified v FROM users").v == 1
    assert registered.get(f"/api/auth/verify/{tok}").status_code == 400  # already used


def test_verify_bad_and_expired_token(app, registered):
    assert registered.get("/api/auth/verify/garbage").status_code == 400
    with app.app_context():
        db.session.execute(text("UPDATE auth_tokens SET expires_at = '2000-01-01'"))
        db.session.commit()
    assert registered.get(f"/api/auth/verify/{registered.last_token()}").status_code == 400


def test_unverified_user_blocked_by_decorator(registered):
    assert registered.post("/api/_probe").status_code == 403
    registered.get(f"/api/auth/verify/{registered.last_token()}")
    assert registered.post("/api/_probe").status_code == 200


# ---------- login / logout / session ----------
def test_login_logout_me(app, registered):
    registered.post("/api/auth/logout")
    assert registered.get("/api/me").status_code == 401
    assert registered.post("/api/auth/login", {"email": USER["email"], "password": USER["password"]}).status_code == 200
    assert registered.get("/api/me").get_json()["user"]["name"] == "Sana Rao"
    registered.post("/api/auth/logout")
    assert registered.get("/api/me").status_code == 401


def test_login_generic_error_for_unknown_email_and_wrong_password(registered):
    a = registered.post("/api/auth/login", {"email": "ghost@example.com", "password": "Whatever1"})
    b = registered.post("/api/auth/login", {"email": USER["email"], "password": "Wrong12345"})
    assert a.status_code == b.status_code == 401
    assert a.get_json() == b.get_json()


def test_lockout_after_repeated_failures(app, registered):
    for _ in range(app.config.get("MAX_FAILED_LOGINS", 5)):
        registered.post("/api/auth/login", {"email": USER["email"], "password": "Wrong12345"})
    r = registered.post("/api/auth/login", {"email": USER["email"], "password": USER["password"]})
    assert r.status_code == 429 and r.get_json()["error"]["code"] == "account_locked"


def test_suspended_user_cannot_login_or_keep_session(app, registered):
    with app.app_context():
        db.session.execute(text("UPDATE users SET status='suspended'"))
        db.session.commit()
    assert registered.get("/api/me").status_code == 401  # existing session dropped
    r = registered.post("/api/auth/login", {"email": USER["email"], "password": USER["password"]})
    assert r.status_code == 403


# ---------- password reset ----------
def test_forgot_is_identical_for_unknown_email_and_reset_works(app, registered):
    a = registered.post("/api/auth/forgot", {"email": "ghost@example.com"})
    n_before = len(app.extensions["outbox"])
    b = registered.post("/api/auth/forgot", {"email": USER["email"]})
    assert a.get_json() == b.get_json() and len(app.extensions["outbox"]) == n_before + 1
    tok = registered.last_token()
    assert registered.post("/api/auth/reset", {"token": tok, "password": "weak"}).status_code == 400
    # a failed validation must not burn the token
    assert registered.post("/api/auth/reset", {"token": tok, "password": "NewBooks99"}).status_code == 200
    assert registered.post("/api/auth/reset", {"token": tok, "password": "Another123"}).status_code == 400
    assert registered.post("/api/auth/login", {"email": USER["email"], "password": "NewBooks99"}).status_code == 200


# ---------- CSRF / headers ----------
def test_csrf_required_on_writes(app, registered):
    raw = app.test_client()
    r = raw.post("/api/auth/login", json={"email": "a@b.co", "password": "x"})
    assert r.status_code == 403 and r.get_json()["error"]["code"] == "csrf_failed"
    r = raw.post("/api/auth/login", json={}, headers={"X-CSRF-Token": "forged"})
    assert r.status_code == 403


def test_security_headers_and_error_format(client):
    r = client.get("/api/health")
    for h in ["Content-Security-Policy", "X-Content-Type-Options", "X-Frame-Options", "Referrer-Policy"]:
        assert h in r.headers
    e = client.get("/api/nope")
    assert e.status_code == 404 and set(e.get_json()["error"]) == {"code", "message"}


# ---------- profile ----------
def test_profile_update_and_password_change(registered):
    r = registered.put("/api/me", {"city": "Mysuru", "contact_phone": "+91 98765 43210", "notify_email": False})
    u = r.get_json()["user"]
    assert u["city"] == "Mysuru" and u["notify_email"] is False
    assert registered.put("/api/me", {"contact_phone": "abc"}).status_code == 400
    assert registered.post("/api/me/password", {"current_password": "bad", "new_password": "Fresh1234"}).status_code == 403
    assert registered.post("/api/me/password", {"current_password": USER["password"], "new_password": "Fresh1234"}).status_code == 200


def test_delete_account_anonymises(app, registered):
    assert registered.delete("/api/me", {"password": "nope"}).status_code == 403
    assert registered.delete("/api/me", {"password": USER["password"]}).status_code == 200
    row = q(app, "SELECT status, name, email FROM users")
    assert row.status == "deleted" and row.name == "Deleted user" and "example.com" not in row.email
    assert registered.get("/api/me").status_code == 401


# ---------- schema integrity (Phase 4 relies on this) ----------
def test_one_active_request_per_buyer_per_listing(app):
    import pytest
    from sqlalchemy.exc import IntegrityError
    with app.app_context():
        ex = lambda s, **p: db.session.execute(text(s), p)
        for i in (1, 2):
            ex("INSERT INTO users (name,email,password_hash,city,terms_accepted_at) VALUES (:n,:e,'x','c',NOW())",
               n=f"u{i}", e=f"u{i}@x.com")
        ex("INSERT INTO books (title,author,title_norm) VALUES ('T','A','t')")
        ex("INSERT INTO listings (seller_id,book_id,price,book_condition,meetup_area,expires_at) VALUES (1,1,100,'good','Campus',NOW())")
        ex("INSERT INTO exchange_requests (listing_id,buyer_id) VALUES (1,2)")
        db.session.commit()
        with pytest.raises(IntegrityError):
            ex("INSERT INTO exchange_requests (listing_id,buyer_id) VALUES (1,2)")
        db.session.rollback()
        # once the first request is finished, the same buyer may request again
        ex("UPDATE exchange_requests SET status='cancelled' WHERE id=1")
        ex("INSERT INTO exchange_requests (listing_id,buyer_id) VALUES (1,2)")
        db.session.commit()
