import re
from datetime import date

from flask import current_app
from sqlalchemy.exc import IntegrityError

from ..extensions import db
from ..utils.db import one, rows, run
from ..utils.errors import ApiError
from ..utils.validators import clean_str, normalize_isbn
from .normalize import like_escape, norm_course_code, norm_institution, norm_text, similarity

TERMS = {"spring", "summer", "autumn", "winter", "odd", "even"}


# ------------------------------------------------------------------ institutions
def search_institutions(q, limit):
    n = norm_institution(q) if q else ""
    if not n:
        return rows("SELECT id, name, city, country FROM institutions ORDER BY name LIMIT :l", l=limit)
    return rows("""SELECT id, name, city, country FROM institutions
                   WHERE name_norm LIKE :q ORDER BY name LIMIT :l""", q=f"%{like_escape(n)}%", l=limit)


def similar_institutions(norm, limit=5):
    """Near-duplicates by spelling. (Fine for the expected scale; admins can merge what slips through.)"""
    found = []
    for c in rows("SELECT id, name, city, country, name_norm FROM institutions"):
        short = min(len(norm), len(c["name_norm"]))
        contains = short >= 6 and (norm in c["name_norm"] or c["name_norm"] in norm)
        score = similarity(norm, c["name_norm"])
        if score >= 0.8 or contains:
            found.append((score, {k: c[k] for k in ("id", "name", "city", "country")}))
    return [c for _, c in sorted(found, key=lambda x: -x[0])[:limit]]


def create_institution(data, user_id):
    name = clean_str(data.get("name"), "Institution name", 3, 255)
    city = clean_str(data.get("city"), "City", 2, 100, required=False)
    country = clean_str(data.get("country"), "Country", 2, 100, required=False) or "India"
    norm = norm_institution(name)
    existing = one("SELECT id, name, city, country FROM institutions WHERE name_norm = :n", n=norm)
    if existing:
        return existing, False
    if data.get("force") is not True:
        sims = similar_institutions(norm)
        if sims:
            raise ApiError("possible_duplicate", "A similar institution already exists. Use it, or confirm this is a different one.",
                           409, {"suggestions": sims})
    try:
        res = run("INSERT INTO institutions (name, name_norm, city, country, created_by) VALUES (:n, :nn, :c, :co, :u)",
                  n=name, nn=norm, c=city, co=country, u=user_id)
        db.session.commit()
    except IntegrityError:  # lost a race with another request
        db.session.rollback()
        return one("SELECT id, name, city, country FROM institutions WHERE name_norm = :n", n=norm), False
    return one("SELECT id, name, city, country FROM institutions WHERE id = :i", i=res.lastrowid), True


# ------------------------------------------------------------------ courses
COURSE_SELECT = """
SELECT c.id, c.course_code, c.course_title, c.institution_id, i.name AS institution_name,
  (SELECT COUNT(*) FROM course_books cb WHERE cb.course_id = c.id AND cb.status = 'verified') AS verified_count,
  (SELECT COUNT(*) FROM course_books cb WHERE cb.course_id = c.id AND cb.status = 'pending') AS pending_count
FROM courses c JOIN institutions i ON i.id = c.institution_id"""


def search_courses(q, institution_id, limit):
    where, p = [], {"l": limit}
    if q:
        where.append("(c.course_code LIKE :code OR c.course_title LIKE :title OR i.name_norm LIKE :inst)")
        p.update(code=f"%{like_escape(norm_course_code(q))}%", title=f"%{like_escape(q.strip())}%",
                 inst=f"%{like_escape(norm_institution(q))}%")
    if institution_id:
        where.append("c.institution_id = :iid")
        p["iid"] = institution_id
    sql = COURSE_SELECT + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY i.name, c.course_code LIMIT :l"
    return rows(sql, **p)


def get_course(course_id):
    c = one(COURSE_SELECT + " WHERE c.id = :i", i=course_id)
    if not c:
        raise ApiError("not_found", "Course not found.", 404)
    return c


def create_course(data, user_id):
    inst_id = data.get("institution_id")
    if not isinstance(inst_id, int) or not one("SELECT id FROM institutions WHERE id = :i", i=inst_id):
        raise ApiError("validation_error", "Choose an existing institution first.")
    raw_code = clean_str(data.get("course_code"), "Course code", 2, 30)
    code = norm_course_code(raw_code)
    if not re.fullmatch(r"[A-Z0-9._]{2,30}", code):
        raise ApiError("validation_error", "Course code can only use letters, numbers, dots and underscores.")
    title = clean_str(data.get("course_title"), "Course title", 3, 255)
    existing = one("SELECT id FROM courses WHERE institution_id = :i AND course_code = :c", i=inst_id, c=code)
    if existing:
        return get_course(existing["id"]), False
    try:
        res = run("INSERT INTO courses (institution_id, course_code, course_title, created_by) VALUES (:i, :c, :t, :u)",
                  i=inst_id, c=code, t=title, u=user_id)
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return get_course(one("SELECT id FROM courses WHERE institution_id = :i AND course_code = :c", i=inst_id, c=code)["id"]), False
    return get_course(res.lastrowid), True


# ------------------------------------------------------------------ books
BOOK_COLS = "id, isbn13, title, author, edition, publisher, publish_year"


def search_books(q, limit):
    if not q:
        return rows(f"SELECT {BOOK_COLS} FROM books ORDER BY title LIMIT :l", l=limit)
    like = f"%{like_escape(norm_text(q))}%"
    digits = re.sub(r"[\s\-]", "", q)
    return rows(f"""SELECT {BOOK_COLS} FROM books
                    WHERE title_norm LIKE :t OR author LIKE :a OR isbn13 = :isbn
                    ORDER BY title LIMIT :l""", t=like, a=f"%{like_escape(q.strip())}%", isbn=digits, l=limit)


def get_book(book_id):
    b = one(f"SELECT {BOOK_COLS} FROM books WHERE id = :i", i=book_id)
    if not b:
        raise ApiError("not_found", "Book not found.", 404)
    return b


def create_book(data, user_id):
    """Find-or-create. Different editions never match each other: ISBN decides, and without an ISBN
    title + author + edition must all match."""
    title = clean_str(data.get("title"), "Title", 2, 300)
    author = clean_str(data.get("author"), "Author", 2, 300)
    edition = clean_str(data.get("edition"), "Edition", 1, 50, required=False)
    publisher = clean_str(data.get("publisher"), "Publisher", 1, 200, required=False)
    year = data.get("publish_year")
    if year in ("", None):
        year = None
    elif not isinstance(year, int) or not 1900 <= year <= date.today().year + 1:
        raise ApiError("validation_error", "Publication year looks wrong.")
    isbn = normalize_isbn(data["isbn"]) if data.get("isbn") else None
    tnorm = norm_text(title)

    if isbn:
        existing = one(f"SELECT {BOOK_COLS} FROM books WHERE isbn13 = :i", i=isbn)
        if existing:
            return existing, False

    # same title + author + edition already known (without the ISBN, or this is the ISBN-less entry)
    for cand in rows(f"SELECT {BOOK_COLS} FROM books WHERE title_norm = :t", t=tnorm):
        if norm_text(cand["author"]) == norm_text(author) and norm_text(cand["edition"] or "") == norm_text(edition or ""):
            if isbn and not cand["isbn13"]:
                run("UPDATE books SET isbn13 = :i WHERE id = :b", i=isbn, b=cand["id"])
                db.session.commit()
                cand["isbn13"] = isbn
                return cand, False
            if not isbn or cand["isbn13"] is None:
                return cand, False

    try:
        res = run("""INSERT INTO books (isbn13, title, author, edition, publisher, publish_year, title_norm, created_by)
                     VALUES (:i, :t, :a, :e, :p, :y, :tn, :u)""",
                  i=isbn, t=title, a=author, e=edition, p=publisher, y=year, tn=tnorm, u=user_id)
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return one(f"SELECT {BOOK_COLS} FROM books WHERE isbn13 = :i", i=isbn), False
    return get_book(res.lastrowid), True


# ------------------------------------------------------------------ course book lists
def list_course_books(course_id, user_id):
    get_course(course_id)
    items = rows("""
        SELECT cb.id, cb.requirement, cb.status, cb.confirm_count, cb.added_by,
               b.id AS book_id, b.isbn13, b.title, b.author, b.edition, b.publisher, b.publish_year,
               (SELECT COUNT(*) FROM course_book_confirmations x
                 WHERE x.course_book_id = cb.id AND x.user_id = :u) AS confirmed_by_me
        FROM course_books cb JOIN books b ON b.id = cb.book_id
        WHERE cb.course_id = :c AND cb.status <> 'removed'
        ORDER BY cb.requirement = 'required' DESC, b.title""", c=course_id, u=user_id or 0)
    out = {"verified": [], "pending": [], "threshold": current_app.config["VERIFY_THRESHOLD"]}
    for r in items:
        entry = {
            "id": r["id"], "requirement": r["requirement"], "status": r["status"],
            "confirm_count": r["confirm_count"], "added_by_me": bool(user_id) and r["added_by"] == user_id,
            "confirmed_by_me": bool(r["confirmed_by_me"]),
            "book": {k: r[k] for k in ("isbn13", "title", "author", "edition", "publisher", "publish_year")} | {"id": r["book_id"]},
        }
        out["verified" if r["status"] == "verified" else "pending"].append(entry)
    return out


def add_course_book(course_id, data, user):
    get_course(course_id)
    requirement = data.get("requirement")
    if requirement not in ("required", "recommended"):
        raise ApiError("validation_error", "Choose Required or Recommended.")
    if isinstance(data.get("book_id"), int):
        book = get_book(data["book_id"])
    elif isinstance(data.get("book"), dict):
        book, _ = create_book(data["book"], user.id)
    else:
        raise ApiError("validation_error", "Provide a book_id or book details.")

    threshold = current_app.config["VERIFY_THRESHOLD"]
    is_admin = user.role == "admin"
    status, count = ("verified", threshold) if is_admin else ("pending", 0)
    ex = one("SELECT id, status FROM course_books WHERE course_id = :c AND book_id = :b FOR UPDATE", c=course_id, b=book["id"])
    if ex and ex["status"] != "removed":
        raise ApiError("already_listed", "This book is already on the course list.", 409, {"course_book_id": ex["id"]})
    if ex:  # re-adding something an admin removed starts over as pending
        run("DELETE FROM course_book_confirmations WHERE course_book_id = :i", i=ex["id"])
        run("""UPDATE course_books SET requirement=:r, status=:s, confirm_count=:n, added_by=:u WHERE id=:i""",
            r=requirement, s=status, n=count, u=user.id, i=ex["id"])
        cb_id = ex["id"]
    else:
        cb_id = run("""INSERT INTO course_books (course_id, book_id, requirement, status, confirm_count, added_by)
                       VALUES (:c, :b, :r, :s, :n, :u)""",
                    c=course_id, b=book["id"], r=requirement, s=status, n=count, u=user.id).lastrowid
    db.session.commit()
    return cb_id


def confirm_course_book(cb_id, user):
    cb = one("SELECT id, status, added_by FROM course_books WHERE id = :i FOR UPDATE", i=cb_id)
    if not cb or cb["status"] == "removed":
        raise ApiError("not_found", "That course book entry does not exist.", 404)
    if cb["added_by"] == user.id:
        raise ApiError("own_entry", "You added this entry. Ask a classmate to confirm it.", 403)
    if one("SELECT id FROM course_book_confirmations WHERE course_book_id = :i AND user_id = :u", i=cb_id, u=user.id):
        raise ApiError("already_confirmed", "You already confirmed this entry.", 409)
    run("INSERT INTO course_book_confirmations (course_book_id, user_id) VALUES (:i, :u)", i=cb_id, u=user.id)
    count = one("SELECT COUNT(*) AS n FROM course_book_confirmations WHERE course_book_id = :i", i=cb_id)["n"]
    status = "verified" if cb["status"] == "verified" or count >= current_app.config["VERIFY_THRESHOLD"] else "pending"
    run("UPDATE course_books SET confirm_count = :n, status = :s WHERE id = :i", n=count, s=status, i=cb_id)
    db.session.commit()
    return {"confirm_count": count, "status": status}


def flag_course_book(cb_id, user, reason):
    reason = clean_str(reason, "Reason", 5, 500)
    if not one("SELECT id FROM course_books WHERE id = :i AND status <> 'removed'", i=cb_id):
        raise ApiError("not_found", "That course book entry does not exist.", 404)
    if one("""SELECT id FROM reports WHERE reporter_id = :u AND target_type = 'course_book'
              AND target_id = :i AND status = 'open'""", u=user.id, i=cb_id):
        raise ApiError("already_flagged", "You already flagged this entry. An admin will review it.", 409)
    run("INSERT INTO reports (reporter_id, target_type, target_id, reason) VALUES (:u, 'course_book', :i, :r)",
        u=user.id, i=cb_id, r=reason)
    db.session.commit()


# ------------------------------------------------------------------ My Courses
def list_user_courses(user_id):
    return rows("""
        SELECT uc.id, uc.term_season, uc.term_year, c.id AS course_id, c.course_code, c.course_title,
               i.name AS institution_name,
               (SELECT COUNT(*) FROM course_books cb WHERE cb.course_id = c.id AND cb.status = 'verified') AS verified_count
        FROM user_courses uc JOIN courses c ON c.id = uc.course_id JOIN institutions i ON i.id = c.institution_id
        WHERE uc.user_id = :u ORDER BY uc.term_year DESC, uc.term_season, c.course_code""", u=user_id)


def add_user_course(user_id, data):
    course_id, season, year = data.get("course_id"), data.get("term_season"), data.get("term_year")
    if not isinstance(course_id, int):
        raise ApiError("validation_error", "Choose a course.")
    get_course(course_id)
    if season not in TERMS:
        raise ApiError("validation_error", "Choose a valid term.")
    if not isinstance(year, int) or not 2000 <= year <= 2100:
        raise ApiError("validation_error", "Enter a valid year.")
    try:
        res = run("INSERT INTO user_courses (user_id, course_id, term_season, term_year) VALUES (:u, :c, :s, :y)",
                  u=user_id, c=course_id, s=season, y=year)
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        raise ApiError("already_added", "This course is already in your list for that term.", 409)
    return res.lastrowid


def remove_user_course(user_id, uc_id):
    res = run("DELETE FROM user_courses WHERE id = :i AND user_id = :u", i=uc_id, u=user_id)
    db.session.commit()
    if res.rowcount == 0:
        raise ApiError("not_found", "That course is not in your list.", 404)


def one_book_by_isbn(isbn13):
    return one(f"SELECT {BOOK_COLS} FROM books WHERE isbn13 = :i", i=isbn13)
