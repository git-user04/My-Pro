from datetime import datetime, timedelta, timezone

from flask import current_app
from sqlalchemy.exc import IntegrityError

from ..extensions import db
from ..listings import services as listing_services
from ..listings.services import _money
from ..notifications.service import flush_emails, notify
from ..utils.db import one, rows, run
from ..utils.errors import ApiError
from ..utils.timeutil import utcnow
from ..utils.validators import clean_str

OPEN = ("pending", "queued")
LIVE_REQ = ("pending", "queued", "accepted")
SHARE = ("email", "phone")
SAFETY_TIPS = [
    "Meet in a public, busy place such as your campus, a library or a cafe.",
    "Tell a friend where you are going and when.",
    "Check the edition, ISBN and condition before you pay.",
    "Never share your home address, and avoid meeting after dark.",
]


def _first(name):
    return (name or "Student").split()[0]


def _share(value, user, who):
    value = value or "email"
    if value not in SHARE:
        raise ApiError("validation_error", "Choose email or phone to share.")
    if value == "phone" and not user.contact_phone:
        raise ApiError("phone_missing", f"Add a phone number in Settings before you share it ({who}).")
    return value


def _lock(request_id):
    """Lock order is always listing first, then request, so two actions on one listing can never deadlock."""
    base = one("SELECT listing_id FROM exchange_requests WHERE id = :i", i=request_id)
    if not base:
        raise ApiError("not_found", "Request not found.", 404)
    listing = one("""SELECT l.id, l.seller_id, l.status, l.expires_at, b.title
                     FROM listings l JOIN books b ON b.id = l.book_id WHERE l.id = :i FOR UPDATE""", i=base["listing_id"])
    req = one("SELECT * FROM exchange_requests WHERE id = :i FOR UPDATE", i=request_id)
    return req, listing


def _done(msg=None):
    db.session.commit()
    flush_emails()


# ------------------------------------------------------------------ create
def create_request(listing_id, data, user):
    message = clean_str(data.get("message"), "Message", 1, 500, required=False)
    offered = _money(data["offered_price"], "Offer") if data.get("offered_price") not in (None, "") else None
    share = _share(data.get("share_contact"), user, "you")
    listing = one("""SELECT l.id, l.seller_id, l.status, l.expires_at, b.title FROM listings l
                     JOIN books b ON b.id = l.book_id WHERE l.id = :i FOR UPDATE""", i=listing_id)
    if not listing or listing["status"] in ("withdrawn", "removed"):
        raise ApiError("not_found", "Listing not found.", 404)
    if listing["seller_id"] == user.id:
        raise ApiError("own_listing", "You cannot request your own listing.", 403)
    if listing["status"] != "active" or listing["expires_at"] < utcnow():
        raise ApiError("not_available", "This book is not available right now.", 409)
    dupe = one("SELECT id FROM exchange_requests WHERE listing_id = :l AND buyer_id = :b AND status IN ('pending','queued','accepted')",
               l=listing_id, b=user.id)
    if dupe:
        raise ApiError("already_requested", "You already have a request on this listing.", 409, {"request_id": dupe["id"]})
    try:
        rid = run("""INSERT INTO exchange_requests (listing_id, buyer_id, message, offered_price, buyer_share)
                     VALUES (:l, :b, :m, :o, :s)""", l=listing_id, b=user.id, m=message, o=offered, s=share).lastrowid
    except IntegrityError:  # the unique index caught a double submit
        db.session.rollback()
        raise ApiError("already_requested", "You already have a request on this listing.", 409)
    notify(listing["seller_id"], "request_received", f"{_first(user.name)} requested \"{listing['title']}\".",
           f"/request.html?id={rid}", {"request_id": rid, "listing_id": listing_id}, email=True)
    _done()
    return rid


# ------------------------------------------------------------------ respond
def accept(request_id, data, user):
    req, listing = _lock(request_id)
    if listing["seller_id"] != user.id:
        raise ApiError("forbidden", "Only the seller can accept a request.", 403)
    if req["status"] not in OPEN:
        raise ApiError("invalid_status", f"A {req['status']} request cannot be accepted.", 409)
    if listing["status"] != "active":
        raise ApiError("listing_not_available",
                       "This listing is already reserved or closed. Reopen it first if the earlier buyer fell through.", 409)
    share = _share(data.get("share_contact"), user, "you")
    run("UPDATE exchange_requests SET status = 'accepted', seller_share = :s, responded_at = :n WHERE id = :i",
        s=share, n=utcnow(), i=request_id)
    run("UPDATE listings SET status = 'reserved' WHERE id = :i", i=listing["id"])
    queue = current_app.config["QUEUE_PENDING_ON_ACCEPT"]
    for other in rows("SELECT id, buyer_id FROM exchange_requests WHERE listing_id = :l AND id <> :r AND status = 'pending'",
                      l=listing["id"], r=request_id):
        run("UPDATE exchange_requests SET status = :s, responded_at = :n WHERE id = :i",
            s="queued" if queue else "declined", n=utcnow(), i=other["id"])
        notify(other["buyer_id"], "request_queued" if queue else "request_declined",
               (f"Another buyer was accepted for \"{listing['title']}\". You are in the queue in case it falls through."
                if queue else f"Another buyer was accepted for \"{listing['title']}\"."),
               f"/request.html?id={other['id']}", {"request_id": other["id"]})
    notify(req["buyer_id"], "request_accepted", f"Your request for \"{listing['title']}\" was accepted. Arrange a meetup.",
           f"/request.html?id={request_id}", {"request_id": request_id}, email=True)
    _done()


def decline(request_id, user):
    req, listing = _lock(request_id)
    if listing["seller_id"] != user.id:
        raise ApiError("forbidden", "Only the seller can decline a request.", 403)
    if req["status"] not in OPEN:
        raise ApiError("invalid_status", f"A {req['status']} request cannot be declined.", 409)
    run("UPDATE exchange_requests SET status = 'declined', responded_at = :n WHERE id = :i", n=utcnow(), i=request_id)
    notify(req["buyer_id"], "request_declined", f"Your request for \"{listing['title']}\" was declined.",
           f"/request.html?id={request_id}", {"request_id": request_id}, email=True)
    _done()


def _release(listing, request_id, new_status):
    """The accepted buyer is out: free the listing, cancel the meetup, and put the queue back in front of the seller."""
    run("UPDATE exchange_requests SET status = :s, responded_at = :n WHERE id = :i", s=new_status, n=utcnow(), i=request_id)
    run("UPDATE meetups SET status = 'cancelled' WHERE request_id = :i", i=request_id)
    run("UPDATE listings SET status = 'active' WHERE id = :i AND status = 'reserved'", i=listing["id"])
    run("UPDATE exchange_requests SET status = 'pending' WHERE listing_id = :l AND status = 'queued'", l=listing["id"])


def cancel(request_id, user):
    req, listing = _lock(request_id)
    if req["buyer_id"] != user.id:
        raise ApiError("forbidden", "Only the buyer can cancel a request.", 403)
    if req["status"] not in LIVE_REQ:
        raise ApiError("invalid_status", f"A {req['status']} request cannot be cancelled.", 409)
    if req["status"] == "accepted":
        _release(listing, request_id, "cancelled")
        text = f"The buyer cancelled for \"{listing['title']}\". Your listing is active again."
    else:
        run("UPDATE exchange_requests SET status = 'cancelled', responded_at = :n WHERE id = :i", n=utcnow(), i=request_id)
        text = f"A buyer cancelled their request for \"{listing['title']}\"."
    notify(listing["seller_id"], "request_cancelled", text, f"/request.html?id={request_id}", {"request_id": request_id})
    _done()


def reopen(request_id, user):
    """Seller: the meetup fell through (FR-R6)."""
    req, listing = _lock(request_id)
    if listing["seller_id"] != user.id:
        raise ApiError("forbidden", "Only the seller can reopen a listing.", 403)
    if req["status"] != "accepted":
        raise ApiError("invalid_status", "Only an accepted request can be reopened.", 409)
    _release(listing, request_id, "cancelled")
    notify(req["buyer_id"], "request_cancelled", f"The seller reopened \"{listing['title']}\", so your reservation was released.",
           f"/request.html?id={request_id}", {"request_id": request_id})
    _done()


def complete(request_id, user):
    """Seller: the exchange happened. Closes the listing and settles every other open request."""
    req, listing = _lock(request_id)
    if listing["seller_id"] != user.id:
        raise ApiError("forbidden", "Only the seller can mark it as sold.", 403)
    if req["status"] != "accepted":
        raise ApiError("invalid_status", "Only an accepted request can be completed.", 409)
    listing_services.mark_sold(listing["id"], user)  # same transaction; it settles the other requests and notifies buyers


# ------------------------------------------------------------------ meetups
def _parse_when(value):
    if not isinstance(value, str):
        raise ApiError("validation_error", "Choose a date and time.")
    try:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        raise ApiError("validation_error", "That date and time is not valid.")
    dt = dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt
    now = utcnow()
    if dt <= now:
        raise ApiError("validation_error", "Pick a time in the future.")
    if dt > now + timedelta(days=120):
        raise ApiError("validation_error", "That is too far ahead. Pick a date within four months.")
    return dt


def _party(req, listing, user):
    if user.id == req["buyer_id"]:
        return "buyer", listing["seller_id"]
    if user.id == listing["seller_id"]:
        return "seller", req["buyer_id"]
    raise ApiError("not_found", "Request not found.", 404)


def propose_meetup(request_id, data, user):
    req, listing = _lock(request_id)
    _, other = _party(req, listing, user)
    if req["status"] != "accepted":
        raise ApiError("invalid_status", "You can arrange a meetup once the request is accepted.", 409)
    place = clean_str(data.get("place"), "Meetup place", 3, 200)
    when = _parse_when(data.get("scheduled_at"))
    ex = one("SELECT id FROM meetups WHERE request_id = :r FOR UPDATE", r=request_id)
    if ex:  # a counter-proposal (or a reschedule) replaces the old one and needs confirming again
        run("UPDATE meetups SET place=:p, scheduled_at=:w, proposed_by=:u, status='proposed' WHERE id=:i", p=place, w=when, u=user.id, i=ex["id"])
        mid = ex["id"]
    else:
        mid = run("INSERT INTO meetups (request_id, place, scheduled_at, proposed_by) VALUES (:r, :p, :w, :u)",
                  r=request_id, p=place, w=when, u=user.id).lastrowid
    notify(other, "meetup_proposed", f"{_first(user.name)} proposed a meetup for \"{listing['title']}\". Please confirm or suggest another time.",
           f"/request.html?id={request_id}", {"request_id": request_id}, email=True)
    _done()
    return mid


def confirm_meetup(meetup_id, user):
    m = one("SELECT * FROM meetups WHERE id = :i", i=meetup_id)
    if not m:
        raise ApiError("not_found", "Meetup not found.", 404)
    req, listing = _lock(m["request_id"])
    _party(req, listing, user)
    m = one("SELECT * FROM meetups WHERE id = :i FOR UPDATE", i=meetup_id)
    if m["status"] != "proposed" or req["status"] != "accepted":
        raise ApiError("invalid_status", "There is nothing to confirm.", 409)
    if m["proposed_by"] == user.id:
        raise ApiError("own_proposal", "The other person needs to confirm your proposal.", 403)
    run("UPDATE meetups SET status = 'confirmed' WHERE id = :i", i=meetup_id)
    notify(m["proposed_by"], "meetup_confirmed", f"{_first(user.name)} confirmed the meetup for \"{listing['title']}\".",
           f"/request.html?id={m['request_id']}", {"request_id": m["request_id"]})
    _done()


# ------------------------------------------------------------------ ratings
def rate(request_id, data, user):
    req, listing = _lock(request_id)
    _, other = _party(req, listing, user)
    if req["status"] != "completed":
        raise ApiError("invalid_status", "You can rate once the exchange is complete.", 409)
    score = data.get("score")
    if not isinstance(score, int) or isinstance(score, bool) or not 1 <= score <= 5:
        raise ApiError("validation_error", "Score must be a whole number from 1 to 5.")
    comment = clean_str(data.get("comment"), "Comment", 1, 300, required=False)
    try:
        run("INSERT INTO ratings (request_id, rater_id, ratee_id, score, comment) VALUES (:r, :a, :b, :s, :c)",
            r=request_id, a=user.id, b=other, s=score, c=comment)
    except IntegrityError:
        db.session.rollback()
        raise ApiError("already_rated", "You already rated this exchange.", 409)
    run("""UPDATE users SET rating_avg = (SELECT COALESCE(AVG(score), 0) FROM ratings WHERE ratee_id = :u),
                            rating_count = (SELECT COUNT(*) FROM ratings WHERE ratee_id = :u) WHERE id = :u""", u=other)
    notify(other, "rating_received", f"{_first(user.name)} rated your exchange for \"{listing['title']}\".",
           f"/request.html?id={request_id}", {"request_id": request_id})
    _done()


# ------------------------------------------------------------------ read
def _iso(dt):
    return dt.isoformat() + "Z" if dt else None


def _actions(role, req, meetup, rated):
    a, st = [], req["status"]
    if role == "seller" and st in OPEN:
        a += ["accept", "decline"]
    if role == "seller" and st == "accepted":
        a += ["propose_meetup", "complete", "reopen"]
    if role == "buyer" and st in OPEN:
        a.append("cancel")
    if role == "buyer" and st == "accepted":
        a += ["propose_meetup", "cancel"]
    if meetup and meetup["status"] == "proposed" and meetup["proposed_by"] != req["_me"] and st == "accepted":
        a.append("confirm_meetup")
    if st == "completed" and not rated:
        a.append("rate")
    return a


def get_request(request_id, user):
    r = one("""SELECT r.*, l.seller_id, l.price, l.currency, l.status AS listing_status, l.id AS lid, b.title, b.author,
                      (SELECT file_path FROM listing_photos p WHERE p.listing_id = l.id ORDER BY p.position, p.id LIMIT 1) AS photo,
                      bu.name AS buyer_name, bu.email AS buyer_email, bu.contact_phone AS buyer_phone,
                      bu.rating_avg AS buyer_avg, bu.rating_count AS buyer_cnt,
                      su.name AS seller_name, su.email AS seller_email, su.contact_phone AS seller_phone,
                      su.rating_avg AS seller_avg, su.rating_count AS seller_cnt
               FROM exchange_requests r JOIN listings l ON l.id = r.listing_id JOIN books b ON b.id = l.book_id
               JOIN users bu ON bu.id = r.buyer_id JOIN users su ON su.id = l.seller_id WHERE r.id = :i""", i=request_id)
    admin = user.role == "admin"
    if not r or not (user.id in (r["buyer_id"], r["seller_id"]) or admin):
        raise ApiError("not_found", "Request not found.", 404)  # same answer whether it exists or not
    role = "buyer" if user.id == r["buyer_id"] else "seller" if user.id == r["seller_id"] else "admin"
    other = "seller" if role == "buyer" else "buyer"
    meetup = one("SELECT id, place, scheduled_at, status, proposed_by FROM meetups WHERE request_id = :r", r=request_id)
    rated = bool(one("SELECT id FROM ratings WHERE request_id = :r AND rater_id = :u", r=request_id, u=user.id))
    r["_me"] = user.id

    def contact(side):
        share = (r["buyer_share"] if side == "buyer" else r["seller_share"]) or "email"
        value = r[f"{side}_email"] if share == "email" else r[f"{side}_phone"]
        return {"name": _first(r[f"{side}_name"]), "method": share, "value": value}

    out = {
        "id": r["id"], "role": role, "status": r["status"], "message": r["message"],
        "offered_price": float(r["offered_price"]) if r["offered_price"] is not None else None,
        "created_at": _iso(r["created_at"]),
        "listing": {"id": r["lid"], "title": r["title"], "author": r["author"], "price": float(r["price"]),
                    "currency": r["currency"], "status": r["listing_status"], "photo": r["photo"]},
        "other_party": ({"first_name": _first(r[f"{other}_name"]), "rating_avg": float(r[f"{other}_avg"]), "rating_count": r[f"{other}_cnt"]}
                        if role != "admin" else None),
        "meetup": ({"id": meetup["id"], "place": meetup["place"], "scheduled_at": _iso(meetup["scheduled_at"]),
                    "status": meetup["status"], "proposed_by_me": meetup["proposed_by"] == user.id} if meetup else None),
        "actions": _actions(role, r, meetup, rated) if role != "admin" else [],
        "safety_tips": SAFETY_TIPS, "contact": None,
    }
    # G4: contact details only ever appear for an ACCEPTED request, and only to its two parties.
    if r["status"] == "accepted" and role in ("buyer", "seller"):
        out["contact"] = contact(other)
    if admin and role == "admin":
        out["contacts"] = {"buyer": contact("buyer"), "seller": contact("seller")}  # admins may see both (section 3)
    return out


def list_mine(user):
    base = """SELECT r.id, r.status, r.offered_price, r.created_at, l.id AS listing_id, l.price, l.currency, b.title, b.author,
                     (SELECT file_path FROM listing_photos p WHERE p.listing_id = l.id ORDER BY p.position, p.id LIMIT 1) AS photo,
                     {who}.name AS other_name
              FROM exchange_requests r JOIN listings l ON l.id = r.listing_id JOIN books b ON b.id = l.book_id
              JOIN users {who} ON {who}.id = {col} WHERE {where} ORDER BY r.id DESC LIMIT 100"""

    def shape(items):
        return [{"id": i["id"], "status": i["status"], "created_at": _iso(i["created_at"]),
                 "offered_price": float(i["offered_price"]) if i["offered_price"] is not None else None,
                 "other_first_name": _first(i["other_name"]), "photo": i["photo"],
                 "listing": {"id": i["listing_id"], "title": i["title"], "author": i["author"],
                             "price": float(i["price"]), "currency": i["currency"]}} for i in items]
    sent = rows(base.format(who="su", col="l.seller_id", where="r.buyer_id = :u"), u=user.id)
    received = rows(base.format(who="bu", col="r.buyer_id", where="l.seller_id = :u"), u=user.id)
    return {"sent": shape(sent), "received": shape(received)}
