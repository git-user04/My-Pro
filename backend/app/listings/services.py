import re
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from flask import current_app
from sqlalchemy.exc import SQLAlchemyError

from ..catalog.normalize import like_escape, norm_course_code, norm_text
from ..extensions import db
from ..utils.db import one, rows, run
from ..utils.errors import ApiError
from ..utils.timeutil import utcnow
from ..utils.validators import clean_str, normalize_isbn
from ..notifications.service import flush_emails, notify
from . import photos

CONDITIONS = ("new", "like_new", "good", "fair", "poor")
TERMS = {"spring", "summer", "autumn", "winter", "odd", "even"}
LIVE = ("active", "reserved")

SELECT = """
SELECT l.id, l.price, l.currency, l.book_condition, l.status, l.term_season, l.term_year,
       l.created_at, l.expires_at, l.description, l.meetup_area, l.seller_id,
       b.id AS book_id, b.title, b.author, b.edition, b.isbn13,
       c.id AS course_id, c.course_code, i.id AS institution_id, i.name AS institution_name,
       u.name AS seller_name, u.city AS seller_city, u.rating_avg, u.rating_count,
       (SELECT file_path FROM listing_photos p WHERE p.listing_id = l.id ORDER BY p.position, p.id LIMIT 1) AS photo
"""
FROM = """
FROM listings l JOIN books b ON b.id = l.book_id JOIN users u ON u.id = l.seller_id
LEFT JOIN courses c ON c.id = l.course_id LEFT JOIN institutions i ON i.id = c.institution_id
"""


def _iso(dt):
    return dt.isoformat() + "Z" if dt else None


def shape(r, full=False):
    """Public listing view. Never contains the seller's email, phone or surname (G4)."""
    out = {
        "id": r["id"], "status": r["status"], "price": float(r["price"]), "currency": r["currency"],
        "condition": r["book_condition"], "created_at": _iso(r["created_at"]), "expires_at": _iso(r["expires_at"]),
        "expired": r["status"] == "active" and r["expires_at"] < utcnow(),
        "term_season": r["term_season"], "term_year": r["term_year"],
        "photo": r["photo"],
        "book": {"id": r["book_id"], "title": r["title"], "author": r["author"], "edition": r["edition"], "isbn13": r["isbn13"]},
        "course": {"id": r["course_id"], "code": r["course_code"], "institution_id": r["institution_id"],
                   "institution": r["institution_name"]} if r["course_id"] else None,
        "seller": {"first_name": (r["seller_name"].split() or ["Student"])[0], "city": r["seller_city"],
                   "rating_avg": float(r["rating_avg"]), "rating_count": r["rating_count"]},
    }
    if full:
        out["description"], out["meetup_area"] = r["description"], r["meetup_area"]
    return out


# ------------------------------------------------------------------ input parsing
def _int(value, field, required=True):
    if value in (None, ""):
        if required:
            raise ApiError("validation_error", f"{field} is required.")
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ApiError("validation_error", f"{field} must be a whole number.")


def _money(value, field="Price"):
    try:
        d = Decimal(str(value).strip()).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError, AttributeError):
        raise ApiError("validation_error", f"{field} must be a number.")
    if not d.is_finite() or d < 0 or d > Decimal("1000000"):
        raise ApiError("validation_error", f"{field} must be between 0 and 1,000,000.")
    return d


def _parse(data, partial=False):
    """Validate listing fields from form or JSON. With partial=True only supplied fields are returned."""
    out = {}

    def has(k):
        return k in data

    if has("price"):
        out["price"] = _money(data.get("price"))
    elif not partial:
        raise ApiError("validation_error", "Price is required.")
    if has("currency") or not partial:
        cur = (data.get("currency") or "INR").upper()
        if cur not in current_app.config["CURRENCIES"]:
            raise ApiError("validation_error", f"Currency must be one of {', '.join(current_app.config['CURRENCIES'])}.")
        out["currency"] = cur
    if has("condition"):
        if data.get("condition") not in CONDITIONS:
            raise ApiError("validation_error", "Choose a condition: New, Like New, Good, Fair or Poor.")
        out["book_condition"] = data["condition"]
    elif not partial:
        raise ApiError("validation_error", "Condition is required.")
    if has("meetup_area"):
        out["meetup_area"] = clean_str(data.get("meetup_area"), "Meetup area", 2, 150)
    elif not partial:
        raise ApiError("validation_error", "Meetup area is required.")
    if has("description"):
        d = data.get("description")
        out["description"] = (d.strip()[:1000] or None) if isinstance(d, str) else None
    if any(k in data for k in ("course_id", "term_season", "term_year")) or not partial:
        cid = _int(data.get("course_id"), "Course", required=False)
        season, year = data.get("term_season") or None, _int(data.get("term_year"), "Year", required=False)
        if cid is not None and not one("SELECT id FROM courses WHERE id = :i", i=cid):
            raise ApiError("validation_error", "That course does not exist.")
        if (season is None) != (year is None):
            raise ApiError("validation_error", "Choose both the semester and the year, or neither.")
        if season is not None and (season not in TERMS or not 2000 <= year <= 2100):
            raise ApiError("validation_error", "That semester or year is not valid.")
        out.update(course_id=cid, term_season=season, term_year=year)
    return out


# ------------------------------------------------------------------ create / read
def create_listing(form, files, user):
    fields = _parse(form)
    book_id = _int(form.get("book_id"), "Book")
    if not one("SELECT id FROM books WHERE id = :i", i=book_id):
        raise ApiError("validation_error", "That book does not exist. Add it first.")
    uploads = [f for f in files if f and f.filename]
    if not 1 <= len(uploads) <= current_app.config["MAX_PHOTOS"]:
        raise ApiError("validation_error", f"Add between 1 and {current_app.config['MAX_PHOTOS']} photos.")
    processed = [photos.process_upload(f) for f in uploads]  # validate everything before touching the DB

    dupe = one("SELECT id FROM listings WHERE seller_id = :u AND book_id = :b AND status IN ('active','reserved') LIMIT 1",
               u=user.id, b=book_id)
    if dupe and str(form.get("confirm_duplicate", "")).lower() != "true":
        raise ApiError("duplicate_listing", "You already have an active listing for this book. List another copy?",
                       409, {"listing_id": dupe["id"]})

    saved = [photos.save(data, ext) for data, ext in processed]
    try:
        cols = {**fields, "seller_id": user.id, "book_id": book_id,
                "expires_at": utcnow() + timedelta(days=current_app.config["LISTING_DAYS"])}
        res = run(f"INSERT INTO listings ({', '.join(cols)}) VALUES ({', '.join(':' + k for k in cols)})", **cols)
        for pos, name in enumerate(saved):
            run("INSERT INTO listing_photos (listing_id, file_path, position) VALUES (:l, :f, :p)", l=res.lastrowid, f=name, p=pos)
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        photos.delete_files(saved)
        raise
    return res.lastrowid


def _load(listing_id):
    r = one(SELECT + FROM + " WHERE l.id = :i", i=listing_id)
    if not r:
        raise ApiError("not_found", "Listing not found.", 404)
    return r


def get_detail(listing_id, user):
    r = _load(listing_id)
    owner = bool(user) and user.id == r["seller_id"]
    admin = bool(user) and user.role == "admin"
    if not (owner or admin) and r["status"] not in LIVE:
        raise ApiError("not_found", "Listing not found.", 404)
    pics = rows("SELECT id, file_path FROM listing_photos WHERE listing_id = :l ORDER BY position, id", l=listing_id)
    out = shape(r, full=bool(user))
    out["limited"] = not user  # guests get a trimmed view (section 3)
    out["is_owner"] = owner
    shown = pics if user else pics[:1]
    out["photos"] = [{"id": p["id"], "url": f"/uploads/{p['file_path']}"} for p in shown]
    out["my_request"] = None
    if user and not owner:  # the viewer's own live request, so the page can show its state instead of a form
        out["my_request"] = one("""SELECT id, status FROM exchange_requests
                                   WHERE listing_id = :l AND buyer_id = :u AND status IN ('pending','queued','accepted')
                                   ORDER BY id DESC LIMIT 1""", l=listing_id, u=user.id)
    if owner:
        out["pending_requests"] = one("SELECT COUNT(*) AS n FROM exchange_requests WHERE listing_id = :l AND status IN ('pending','queued')",
                                      l=listing_id)["n"]
    return out


def my_listings(user):
    items = rows(SELECT + ", (SELECT COUNT(*) FROM exchange_requests x WHERE x.listing_id = l.id AND x.status IN ('pending','queued')) AS pending_requests"
                 + FROM + " WHERE l.seller_id = :u AND l.status <> 'removed' ORDER BY l.created_at DESC, l.id DESC", u=user.id)
    return [shape(r, full=True) | {"pending_requests": r["pending_requests"]} for r in items]


# ------------------------------------------------------------------ change
def _own_for_update(listing_id, user, allowed, action):
    r = one("SELECT id, seller_id, status FROM listings WHERE id = :i FOR UPDATE", i=listing_id)
    if not r:
        raise ApiError("not_found", "Listing not found.", 404)
    if r["seller_id"] != user.id:
        raise ApiError("forbidden", "Only the seller can do this.", 403)
    if r["status"] not in allowed:
        raise ApiError("invalid_status", f"A {r['status']} listing cannot be {action}.", 409)
    return r


def update_listing(listing_id, data, user):
    _own_for_update(listing_id, user, ("active",), "edited")
    fields = _parse(data, partial=True)
    if fields:
        sets = ", ".join(f"{k} = :{k}" for k in fields)
        run(f"UPDATE listings SET {sets} WHERE id = :_id", _id=listing_id, **fields)
    db.session.commit()


def _open_requests(listing_id):
    return rows("""SELECT r.id, r.buyer_id, r.status, b.title FROM exchange_requests r
                   JOIN listings l ON l.id = r.listing_id JOIN books b ON b.id = l.book_id
                   WHERE r.listing_id = :i AND r.status IN ('pending','queued','accepted')""", i=listing_id)


def withdraw(listing_id, user):
    _own_for_update(listing_id, user, LIVE, "withdrawn")
    affected = _open_requests(listing_id)
    run("UPDATE listings SET status = 'withdrawn' WHERE id = :i", i=listing_id)
    run("""UPDATE exchange_requests SET status = 'declined', responded_at = :n
           WHERE listing_id = :i AND status IN ('pending','queued','accepted')""", i=listing_id, n=utcnow())
    run("""UPDATE meetups SET status = 'cancelled' WHERE request_id IN
           (SELECT id FROM exchange_requests WHERE listing_id = :i)""", i=listing_id)
    for a in affected:
        notify(a["buyer_id"], "request_declined", f"\"{a['title']}\" was withdrawn by the seller.",
               f"/request.html?id={a['id']}", {"request_id": a["id"]}, email=True)
    db.session.commit()
    flush_emails()


def mark_sold(listing_id, user):
    _own_for_update(listing_id, user, LIVE, "marked as sold")
    affected = _open_requests(listing_id)
    run("UPDATE listings SET status = 'sold' WHERE id = :i", i=listing_id)
    run("UPDATE exchange_requests SET status = 'completed', responded_at = :n WHERE listing_id = :i AND status = 'accepted'",
        i=listing_id, n=utcnow())
    run("""UPDATE exchange_requests SET status = 'declined', responded_at = :n
           WHERE listing_id = :i AND status IN ('pending','queued')""", i=listing_id, n=utcnow())
    for a in affected:
        if a["status"] == "accepted":
            notify(a["buyer_id"], "exchange_completed", f"\"{a['title']}\" is marked as sold. How did it go? Leave a rating.",
                   f"/request.html?id={a['id']}", {"request_id": a["id"]})
        else:
            notify(a["buyer_id"], "request_declined", f"\"{a['title']}\" was sold to someone else.",
                   f"/request.html?id={a['id']}", {"request_id": a["id"]}, email=True)
    db.session.commit()
    flush_emails()


def renew(listing_id, user):
    _own_for_update(listing_id, user, ("active",), "renewed")
    run("UPDATE listings SET expires_at = :e WHERE id = :i",
        e=utcnow() + timedelta(days=current_app.config["LISTING_DAYS"]), i=listing_id)
    db.session.commit()


# ------------------------------------------------------------------ photos
def add_photos(listing_id, files, user):
    _own_for_update(listing_id, user, LIVE, "changed")
    uploads = [f for f in files if f and f.filename]
    have = one("SELECT COUNT(*) AS n, COALESCE(MAX(position), -1) AS top FROM listing_photos WHERE listing_id = :l", l=listing_id)
    if not uploads or have["n"] + len(uploads) > current_app.config["MAX_PHOTOS"]:
        raise ApiError("validation_error", f"A listing can have at most {current_app.config['MAX_PHOTOS']} photos.")
    processed = [photos.process_upload(f) for f in uploads]
    saved = [photos.save(d, e) for d, e in processed]
    try:
        for i, name in enumerate(saved, start=1):
            run("INSERT INTO listing_photos (listing_id, file_path, position) VALUES (:l, :f, :p)", l=listing_id, f=name, p=have["top"] + i)
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        photos.delete_files(saved)
        raise


def delete_photo(listing_id, photo_id, user):
    _own_for_update(listing_id, user, LIVE, "changed")
    pic = one("SELECT id, file_path FROM listing_photos WHERE id = :p AND listing_id = :l", p=photo_id, l=listing_id)
    if not pic:
        raise ApiError("not_found", "Photo not found.", 404)
    if one("SELECT COUNT(*) AS n FROM listing_photos WHERE listing_id = :l", l=listing_id)["n"] <= 1:
        raise ApiError("last_photo", "A listing needs at least one photo. Add another before removing this one.", 409)
    run("DELETE FROM listing_photos WHERE id = :p", p=photo_id)
    db.session.commit()
    photos.delete_files([pic["file_path"]])


# ------------------------------------------------------------------ search
SORTS = {
    "relevance": "score DESC, l.created_at DESC, l.id DESC",
    "newest": "l.created_at DESC, l.id DESC",
    "price_asc": "l.price ASC, l.created_at DESC, l.id DESC",
    "price_desc": "l.price DESC, l.created_at DESC, l.id DESC",
}


def search(args):
    where, p = ["l.status = 'active'", "l.expires_at > :now"], {"now": utcnow()}
    score = "0"
    q = (args.get("q") or "").strip()[:100]
    if q:
        qn = norm_text(q)
        p.update(like=f"%{like_escape(qn)}%", prefix=f"{like_escape(qn)}%", qn=qn, alike=f"%{like_escape(q)}%")
        conds = ["b.title_norm LIKE :like", "b.author LIKE :alike"]
        score = "(b.title_norm = :qn) * 100 + (b.title_norm LIKE :prefix) * 50 + (b.title_norm LIKE :like) * 30 + (b.author LIKE :alike) * 10"
        if re.search(r"\d", q):  # looks like a course code or ISBN
            code = norm_course_code(q)
            p.update(code=f"%{like_escape(code)}%", codeexact=code)
            conds.append("c.course_code LIKE :code")
            score += " + (c.course_code = :codeexact) * 80"
            try:
                p["isbn"] = normalize_isbn(q)
                conds.append("b.isbn13 = :isbn")
                score += " + (b.isbn13 = :isbn) * 100"
            except ApiError:
                pass
        tokens = [t for t in (re.sub(r"[^\w]", "", w) for w in qn.split()) if len(t) >= 3]
        if tokens:  # full-text over title and author (index from schema.sql); all words must appear
            conds.append("MATCH(b.title, b.author) AGAINST (:ft IN BOOLEAN MODE)")
            p["ft"] = " ".join(f"+{t}*" for t in tokens)
        where.append("(" + " OR ".join(conds) + ")")

    for key, col in (("institution_id", "i.id"), ("course_id", "c.id")):
        v = _int(args.get(key), key, required=False)
        if v is not None:
            where.append(f"{col} = :{key}")
            p[key] = v
    if args.get("term_season"):
        if args["term_season"] not in TERMS:
            raise ApiError("validation_error", "Unknown semester.")
        where.append("l.term_season = :ts")
        p["ts"] = args["term_season"]
    ty = _int(args.get("term_year"), "term_year", required=False)
    if ty is not None:
        where.append("l.term_year = :ty")
        p["ty"] = ty
    if args.get("condition"):
        conds = [c for c in args["condition"].split(",") if c]
        if not conds or any(c not in CONDITIONS for c in conds):
            raise ApiError("validation_error", "Unknown condition.")
        where.append("l.book_condition IN (" + ", ".join(f":cond{i}" for i in range(len(conds))) + ")")
        p.update({f"cond{i}": c for i, c in enumerate(conds)})
    if args.get("min_price") not in (None, ""):
        where.append("l.price >= :minp")
        p["minp"] = _money(args["min_price"], "Minimum price")
    if args.get("max_price") not in (None, ""):
        where.append("l.price <= :maxp")
        p["maxp"] = _money(args["max_price"], "Maximum price")
    if (args.get("city") or "").strip():
        where.append("LOWER(u.city) = LOWER(:city)")
        p["city"] = args["city"].strip()

    sort = args.get("sort") or ("relevance" if q else "newest")
    if sort not in SORTS:
        raise ApiError("validation_error", "Unknown sort order.")
    if sort == "relevance" and not q:
        sort = "newest"
    page = max(1, _int(args.get("page"), "page", required=False) or 1)
    per_page = min(50, max(1, _int(args.get("per_page"), "per_page", required=False) or 12))

    clause = " WHERE " + " AND ".join(where)
    total = one("SELECT COUNT(*) AS n" + FROM + clause, **p)["n"]
    items = rows(SELECT + f", {score} AS score" + FROM + clause + f" ORDER BY {SORTS[sort]} LIMIT :lim OFFSET :off",
                 lim=per_page, off=(page - 1) * per_page, **p)
    return {"listings": [shape(r) for r in items], "total": total, "page": page, "per_page": per_page,
            "pages": max(1, -(-total // per_page))}
