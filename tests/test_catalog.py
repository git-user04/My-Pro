import pytest
from sqlalchemy import text

from app.extensions import db
from app.utils.validators import normalize_isbn
from app.utils.errors import ApiError

ISBN = "9780262033848"  # valid ISBN-13


def scalar(app, sql, **p):
    with app.app_context():
        return db.session.execute(text(sql), p).scalar()


def mk_course(c, inst="Indian Institute of Science", code="CS301", title="Algorithms"):
    i = c.post("/api/institutions", {"name": inst}).get_json()["institution"]["id"]
    return c.post("/api/courses", {"institution_id": i, "course_code": code, "course_title": title}).get_json()["course"]


# ---------- ISBN ----------
def test_isbn_validation():
    assert normalize_isbn("978-0-262-03384-8") == ISBN
    assert normalize_isbn("0-262-03384-4") == ISBN          # ISBN-10 converts to 13
    for bad in ["9780262033849", "123", "abcdefghij", "9770262033848", None]:
        with pytest.raises(ApiError):
            normalize_isbn(bad)


# ---------- institutions ----------
def test_institution_exact_and_near_duplicates(make_user):
    c = make_user("a@x.com")
    r = c.post("/api/institutions", {"name": "Indian Institute of Science", "city": "Bengaluru"})
    assert r.status_code == 201
    again = c.post("/api/institutions", {"name": "  indian institute of SCIENCE "})
    assert again.status_code == 200 and again.get_json()["created"] is False
    near = c.post("/api/institutions", {"name": "Indian Institute of Sciences"})
    assert near.status_code == 409
    err = near.get_json()["error"]
    assert err["code"] == "possible_duplicate" and err["suggestions"][0]["name"] == "Indian Institute of Science"
    forced = c.post("/api/institutions", {"name": "Indian Institute of Sciences", "force": True})
    assert forced.status_code == 201


def test_institution_search_is_public_and_escapes_wildcards(make_user, client):
    c = make_user("a@x.com")
    c.post("/api/institutions", {"name": "Anna University"})
    assert len(client.get("/api/institutions?q=anna").get_json()["institutions"]) == 1
    assert client.get("/api/institutions?q=%25").get_json()["institutions"] == []


def test_writes_need_verified_email(make_user):
    c = make_user("u@x.com", verified=False)
    r = c.post("/api/institutions", {"name": "Some College"})
    assert r.status_code == 403 and r.get_json()["error"]["code"] == "email_not_verified"


# ---------- courses ----------
def test_course_code_normalised_and_unique_per_institution(make_user, client):
    c = make_user("a@x.com")
    first = mk_course(c, code="CS 301")
    assert first["course_code"] == "CS301"
    again = c.post("/api/courses", {"institution_id": first["institution_id"], "course_code": "cs-301", "course_title": "x y z"})
    assert again.status_code == 200 and again.get_json()["course"]["id"] == first["id"]
    other = mk_course(c, inst="Anna University", code="CS301")  # same code, other college = different course
    assert other["id"] != first["id"]
    found = client.get("/api/courses?q=cs301").get_json()["courses"]
    assert len(found) == 2
    assert client.get(f"/api/courses?institution_id={other['institution_id']}").get_json()["courses"][0]["id"] == other["id"]


def test_course_validation(make_user):
    c = make_user("a@x.com")
    assert c.post("/api/courses", {"institution_id": 999, "course_code": "CS1", "course_title": "Intro"}).status_code == 400
    i = c.post("/api/institutions", {"name": "Anna University"}).get_json()["institution"]["id"]
    assert c.post("/api/courses", {"institution_id": i, "course_code": "CS/1!", "course_title": "Intro"}).status_code == 400


# ---------- books ----------
def test_book_dedupe_by_isbn_and_editions_stay_separate(make_user):
    c = make_user("a@x.com")
    b1 = c.post("/api/books", {"title": "Algorithms", "author": "CLRS", "isbn": "978-0-262-03384-8", "edition": "3rd"})
    assert b1.status_code == 201 and b1.get_json()["book"]["isbn13"] == ISBN
    b2 = c.post("/api/books", {"title": "Algorithms (copy)", "author": "CLRS", "isbn": "0262033844"})
    assert b2.status_code == 200 and b2.get_json()["created"] is False
    # same title+author, different edition and different ISBN: a NEW book, never an exact match
    b3 = c.post("/api/books", {"title": "Algorithms", "author": "CLRS", "edition": "4th", "isbn": "9780262046305"})
    assert b3.status_code == 201 and b3.get_json()["book"]["id"] != b1.get_json()["book"]["id"]


def test_book_without_isbn_matches_on_title_author_edition_and_gets_isbn_later(make_user):
    c = make_user("a@x.com")
    a = c.post("/api/books", {"title": "Signals & Systems", "author": "A. Oppenheim", "edition": "2nd"}).get_json()["book"]
    same = c.post("/api/books", {"title": "signals and systems", "author": "a oppenheim", "edition": "2ND"})
    assert same.status_code == 200 and same.get_json()["book"]["id"] == a["id"]
    other_ed = c.post("/api/books", {"title": "Signals and Systems", "author": "A. Oppenheim", "edition": "3rd"})
    assert other_ed.status_code == 201
    enriched = c.post("/api/books", {"title": "Signals and Systems", "author": "A. Oppenheim", "edition": "2nd", "isbn": ISBN})
    assert enriched.get_json()["book"]["id"] == a["id"] and enriched.get_json()["book"]["isbn13"] == ISBN


def test_book_search_and_validation(make_user, client):
    c = make_user("a@x.com")
    c.post("/api/books", {"title": "Computer Networks", "author": "Tanenbaum", "isbn": "9780132126953"})
    assert client.get("/api/books?q=networks").get_json()["books"][0]["author"] == "Tanenbaum"
    assert client.get("/api/books?q=Tanenbaum").get_json()["books"]
    assert client.get("/api/books?q=978-0-13-212695-3").get_json()["books"]
    assert c.post("/api/books", {"title": "X", "author": "Y"}).status_code == 400
    assert c.post("/api/books", {"title": "Ok title", "author": "Ok author", "isbn": "123"}).get_json()["error"]["code"] == "invalid_isbn"


def test_isbn_lookup_local_openlibrary_and_outage(make_user, monkeypatch):
    from app.catalog import openlibrary
    c = make_user("a@x.com")
    assert c.get("/api/books/lookup?isbn=bad").status_code == 400
    monkeypatch.setattr(openlibrary, "lookup", lambda i: ({"isbn": i, "title": "Found It", "author": "Someone",
                                                            "publisher": None, "publish_year": 2001, "edition": None}, True))
    r = c.get(f"/api/books/lookup?isbn={ISBN}").get_json()
    assert r["found"] and r["source"] == "openlibrary" and r["book"]["title"] == "Found It"
    monkeypatch.setattr(openlibrary, "lookup", lambda i: (None, False))
    r = c.get(f"/api/books/lookup?isbn={ISBN}").get_json()
    assert r["found"] is False and r["service_available"] is False  # manual entry still possible
    c.post("/api/books", {"title": "Local Book", "author": "Me Myself", "isbn": ISBN})
    assert c.get(f"/api/books/lookup?isbn={ISBN}").get_json()["source"] == "textswap"


# ---------- course book lists: the Verified rule ----------
def test_course_book_becomes_verified_after_two_other_users_confirm(make_user, client):
    adder, c2, c3 = make_user("a@x.com"), make_user("b@x.com"), make_user("c@x.com")
    course = mk_course(adder)
    r = adder.post(f"/api/courses/{course['id']}/books", {"requirement": "required",
                   "book": {"title": "Algorithms", "author": "CLRS", "isbn": ISBN}})
    assert r.status_code == 201
    cb = r.get_json()["course_book_id"]

    lst = client.get(f"/api/courses/{course['id']}/books").get_json()
    assert lst["verified"] == [] and lst["pending"][0]["status"] == "pending" and lst["threshold"] == 2

    assert adder.post(f"/api/course-books/{cb}/confirm").get_json()["error"]["code"] == "own_entry"
    assert c2.post(f"/api/course-books/{cb}/confirm").get_json() == {"confirm_count": 1, "status": "pending"}
    assert c2.post(f"/api/course-books/{cb}/confirm").status_code == 409          # no double votes
    assert c3.post(f"/api/course-books/{cb}/confirm").get_json() == {"confirm_count": 2, "status": "verified"}

    lst = c2.get(f"/api/courses/{course['id']}/books").get_json()
    assert len(lst["verified"]) == 1 and lst["verified"][0]["confirmed_by_me"] is True
    assert lst["pending"] == []
    assert adder.get(f"/api/courses/{course['id']}/books").get_json()["verified"][0]["added_by_me"] is True


def test_duplicate_course_book_and_unauthenticated_confirm(make_user, client):
    c = make_user("a@x.com")
    course = mk_course(c)
    body = {"requirement": "required", "book": {"title": "Algorithms", "author": "CLRS", "isbn": ISBN}}
    first = c.post(f"/api/courses/{course['id']}/books", body)
    dup = c.post(f"/api/courses/{course['id']}/books", body)
    assert dup.status_code == 409 and dup.get_json()["error"]["course_book_id"] == first.get_json()["course_book_id"]
    assert client.post(f"/api/course-books/1/confirm").status_code == 401
    assert c.post(f"/api/courses/{course['id']}/books", {"requirement": "maybe", "book_id": 1}).status_code == 400


def test_admin_added_entries_are_verified_immediately(make_user):
    admin = make_user("admin@x.com", admin=True)
    course = mk_course(admin)
    admin.post(f"/api/courses/{course['id']}/books", {"requirement": "required", "book": {"title": "Algorithms", "author": "CLRS"}})
    assert len(admin.get(f"/api/courses/{course['id']}/books").get_json()["verified"]) == 1


def test_flagging_creates_one_open_report_per_user(app, make_user):
    a, b = make_user("a@x.com"), make_user("b@x.com")
    course = mk_course(a)
    cb = a.post(f"/api/courses/{course['id']}/books", {"requirement": "required", "book": {"title": "Wrong Book", "author": "Nobody"}}).get_json()["course_book_id"]
    assert b.post(f"/api/course-books/{cb}/flag", {"reason": "x"}).status_code == 400
    assert b.post(f"/api/course-books/{cb}/flag", {"reason": "This is the wrong edition"}).status_code == 201
    assert b.post(f"/api/course-books/{cb}/flag", {"reason": "This is the wrong edition"}).status_code == 409
    assert scalar(app, "SELECT COUNT(*) FROM reports WHERE target_type='course_book' AND status='open'") == 1


# ---------- My Courses ----------
def test_my_courses_add_list_remove_and_privacy(make_user):
    a, b = make_user("a@x.com"), make_user("b@x.com")
    course = mk_course(a)
    r = a.post("/api/me/courses", {"course_id": course["id"], "term_season": "odd", "term_year": 2026})
    assert r.status_code == 201
    assert a.post("/api/me/courses", {"course_id": course["id"], "term_season": "odd", "term_year": 2026}).status_code == 409
    assert a.post("/api/me/courses", {"course_id": course["id"], "term_season": "monsoon", "term_year": 2026}).status_code == 400
    assert a.post("/api/me/courses", {"course_id": 9999, "term_season": "odd", "term_year": 2026}).status_code == 404
    assert a.get(f"/api/courses/{course['id']}").get_json()["course"]["in_my_courses"] is True
    mine = a.get("/api/me/courses").get_json()["courses"]
    assert len(mine) == 1 and mine[0]["course_code"] == "CS301"
    assert b.get("/api/me/courses").get_json()["courses"] == []
    assert b.delete(f"/api/me/courses/{mine[0]['id']}").status_code == 404      # cannot remove someone else's
    assert a.delete(f"/api/me/courses/{mine[0]['id']}").status_code == 200


# ---------- admin merge ----------
def test_merge_requires_admin(make_user):
    c = make_user("a@x.com")
    r = c.post("/api/admin/merge", {"type": "book", "source_id": 1, "target_id": 2})
    assert r.status_code == 403


def test_merge_books_resolves_conflicts(app, make_user):
    admin, u1, u2 = make_user("admin@x.com", admin=True), make_user("u1@x.com"), make_user("u2@x.com")
    course = mk_course(admin)
    cid = course["id"]
    b_src = admin.post("/api/books", {"title": "Algo", "author": "CLRS A"}).get_json()["book"]["id"]
    b_tgt = admin.post("/api/books", {"title": "Algorithms", "author": "CLRS", "isbn": ISBN}).get_json()["book"]["id"]
    cb_src = u1.post(f"/api/courses/{cid}/books", {"requirement": "required", "book_id": b_src}).get_json()["course_book_id"]
    cb_tgt = u1.post(f"/api/courses/{cid}/books", {"requirement": "recommended", "book_id": b_tgt}).get_json()["course_book_id"]
    u2.post(f"/api/course-books/{cb_src}/confirm")
    admin.post(f"/api/course-books/{cb_src}/confirm")
    assert admin.post("/api/admin/merge", {"type": "book", "source_id": b_src, "target_id": b_tgt}).status_code == 200
    assert scalar(app, "SELECT COUNT(*) FROM books WHERE id=:i", i=b_src) == 0
    assert scalar(app, "SELECT COUNT(*) FROM course_books WHERE course_id=:c", c=cid) == 1
    merged = admin.get(f"/api/courses/{cid}/books").get_json()
    assert len(merged["verified"]) == 1 and merged["verified"][0]["requirement"] == "required"   # confirmations folded in
    assert merged["verified"][0]["confirm_count"] == 2
    assert scalar(app, "SELECT COUNT(*) FROM audit_log WHERE action='merge_book'") == 1


def test_merge_institutions_with_overlapping_courses(app, make_user):
    admin, u = make_user("admin@x.com", admin=True), make_user("u@x.com")
    c1 = mk_course(admin, inst="IISc Bangalore", code="CS301")
    c2 = mk_course(admin, inst="Indian Institute of Science", code="CS301")      # duplicate course
    c3 = mk_course(admin, inst="IISc Bangalore", code="MA101", title="Calculus")  # unique to source
    u.post("/api/me/courses", {"course_id": c1["id"], "term_season": "odd", "term_year": 2026})
    u.post("/api/me/courses", {"course_id": c2["id"], "term_season": "odd", "term_year": 2026})
    r = admin.post("/api/admin/merge", {"type": "institution", "source_id": c1["institution_id"], "target_id": c2["institution_id"]})
    assert r.status_code == 200, r.get_json()
    assert scalar(app, "SELECT COUNT(*) FROM institutions") == 1
    assert scalar(app, "SELECT COUNT(*) FROM courses WHERE institution_id=:i", i=c2["institution_id"]) == 2
    assert scalar(app, "SELECT COUNT(*) FROM user_courses WHERE user_id=2") == 1   # duplicate enrolment collapsed
    assert scalar(app, "SELECT course_id FROM user_courses WHERE user_id=2") == c2["id"]
    assert scalar(app, "SELECT institution_id FROM courses WHERE id=:i", i=c3["id"]) == c2["institution_id"]


def test_merge_courses_same_institution_only_and_validation(make_user):
    admin = make_user("admin@x.com", admin=True)
    a = mk_course(admin, inst="Anna University", code="CS1")
    b = mk_course(admin, inst="IISc", code="CS1")
    r = admin.post("/api/admin/merge", {"type": "course", "source_id": a["id"], "target_id": b["id"]})
    assert r.status_code == 400
    assert admin.post("/api/admin/merge", {"type": "course", "source_id": a["id"], "target_id": a["id"]}).status_code == 400
    assert admin.post("/api/admin/merge", {"type": "course", "source_id": 999, "target_id": a["id"]}).status_code == 404
    assert admin.post("/api/admin/merge", {"type": "pizza", "source_id": 1, "target_id": 2}).status_code == 400


def test_seed_demo_is_idempotent(app, client):
    from app.cli import seed_demo
    with app.app_context():
        seed_demo(); seed_demo()
    assert scalar(app, "SELECT COUNT(*) FROM institutions") == 3
    assert scalar(app, "SELECT COUNT(*) FROM course_books WHERE status='verified'") == 4
    assert client.get("/api/courses?q=CS3591").get_json()["courses"][0]["verified_count"] == 1
