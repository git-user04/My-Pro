import io

import pytest
from PIL import Image
from sqlalchemy import text

from app.extensions import db


# ---------- helpers ----------
def png(color="red", size=(40, 30)):
    b = io.BytesIO(); Image.new("RGB", size, color).save(b, "PNG"); return b.getvalue()


def jpeg_with_gps():
    img = Image.new("RGB", (50, 40), "blue")
    exif = Image.Exif()
    exif[0x010F] = "SecretCameraMaker"          # Make
    exif[0x8825] = {1: "N", 2: (12.0, 58.0, 0.0)}  # GPS IFD
    b = io.BytesIO(); img.save(b, "JPEG", exif=exif); return b.getvalue()


def files(*blobs, names=None):
    return [(io.BytesIO(b), (names[i] if names else f"p{i}.png")) for i, b in enumerate(blobs)]


def sql(app, q, **p):
    with app.app_context():
        r = db.session.execute(text(q), p)
        db.session.commit()
        return r


def book(c, title="Algorithms", author="CLRS", isbn=None, edition=None):
    body = {"title": title, "author": author, "edition": edition, "isbn": isbn}
    return c.post("/api/books", {k: v for k, v in body.items() if v}).get_json()["book"]["id"]


def course(c, inst="Anna University", code="CS301"):
    i = c.post("/api/institutions", {"name": inst}).get_json()["institution"]["id"]
    return c.post("/api/courses", {"institution_id": i, "course_code": code, "course_title": "Some Course"}).get_json()["course"]


def listing(c, book_id, photos=None, **over):
    data = {"book_id": book_id, "price": "250", "condition": "good", "meetup_area": "Main library",
            "description": "Some notes inside", **over}
    data["photos"] = photos if photos is not None else files(png())
    return c.post_form("/api/listings", data)


def lid(r):
    assert r.status_code == 201, r.get_json()
    return r.get_json()["id"]


@pytest.fixture
def seller(make_user):
    return make_user("seller@x.com", name="Sana Rao")


# ---------- create + detail ----------
def test_create_and_detail_hides_contact_details(seller, make_user, client):
    b = book(seller)
    c = course(seller)
    l = lid(listing(seller, b, course_id=c["id"], term_season="odd", term_year="2026", currency="inr"))
    d = make_user("buyer@x.com").get(f"/api/listings/{l}").get_json()["listing"]
    assert d["price"] == 250.0 and d["currency"] == "INR" and d["condition"] == "good"
    assert d["seller"]["first_name"] == "Sana" and d["course"]["code"] == "CS301"
    assert d["meetup_area"] == "Main library" and d["description"] == "Some notes inside" and not d["limited"]
    raw = str(d)
    assert "Rao" not in raw and "seller@x.com" not in raw and "contact_phone" not in raw and "email" not in raw


def test_guest_gets_limited_detail(seller, client):
    l = lid(listing(seller, book(seller), photos=files(png(), png("green"))))
    d = client.get(f"/api/listings/{l}").get_json()["listing"]
    assert d["limited"] is True and "meetup_area" not in d and "description" not in d and len(d["photos"]) == 1
    assert seller.get(f"/api/listings/{l}").get_json()["listing"]["is_owner"] is True


def test_create_requires_verified_login(make_user, client, seller):
    b = book(seller)
    assert listing(client, b).status_code == 401
    unverified = make_user("u@x.com", verified=False)
    assert listing(unverified, b).get_json()["error"]["code"] == "email_not_verified"


@pytest.mark.parametrize("over,msg", [
    ({"price": "abc"}, "Price"), ({"price": "-5"}, "Price"), ({"price": "9999999"}, "Price"),
    ({"condition": "mint"}, "condition"), ({"meetup_area": " "}, "required"), ({"currency": "XYZ"}, "Currency"),
    ({"book_id": "999"}, "book"), ({"term_season": "odd"}, "both"), ({"term_season": "monsoon", "term_year": "2026"}, "semester"),
    ({"course_id": "999"}, "course"),
])
def test_create_validation(seller, over, msg):
    b = book(seller)
    over = {"book_id": b, **over}
    r = listing(seller, over.pop("book_id"), **over)
    assert r.status_code == 400 and msg.lower() in r.get_json()["error"]["message"].lower()


def test_photo_rules_on_create(seller):
    b = book(seller)
    assert listing(seller, b, photos=[]).status_code == 400                                 # none
    assert listing(seller, b, photos=files(*[png()] * 5)).status_code == 400                # too many
    fake = [(io.BytesIO(b"<?php echo 1; ?>"), "shell.jpg")]
    assert listing(seller, b, photos=fake).get_json()["error"]["code"] == "invalid_photo"   # not an image
    gif = io.BytesIO(); Image.new("P", (5, 5)).save(gif, "GIF")
    assert listing(seller, b, photos=files(gif.getvalue(), names=["a.png"])).get_json()["error"]["code"] == "invalid_photo"
    big = io.BytesIO(); Image.frombytes("RGB", (900, 900), __import__("os").urandom(900 * 900 * 3)).save(big, "PNG")
    assert len(big.getvalue()) > 2 * 1024 * 1024
    assert listing(seller, b, photos=files(big.getvalue())).status_code == 413
    assert listing(seller, b, photos=files(*[png()] * 4)).status_code == 201                # exactly 4 is fine


def test_photos_are_reencoded_stripped_renamed_and_served(app, seller, client):
    l = lid(listing(seller, book(seller), photos=files(jpeg_with_gps(), names=["../../evil name.jpg"])))
    url = client.get(f"/api/listings/{l}").get_json()["listing"]["photos"][0]["url"]
    assert url.startswith("/uploads/") and "evil" not in url and url.endswith(".jpg")
    r = client.get(url)
    assert r.status_code == 200 and r.mimetype == "image/jpeg" and r.headers["X-Content-Type-Options"] == "nosniff"
    img = Image.open(io.BytesIO(r.data))
    assert img.format == "JPEG" and not img.getexif() and b"SecretCameraMaker" not in r.data and b"GPS" not in r.data
    for bad in ["/uploads/..%2f..%2fetc%2fpasswd", "/uploads/notahash.jpg", "/uploads/" + "0" * 32 + ".jpg"]:
        assert client.get(bad).status_code == 404


def test_oversized_request_is_rejected_as_json(seller):
    r = listing(seller, book(seller), photos=[(io.BytesIO(b"0" * (13 * 1024 * 1024)), "huge.png")])
    assert r.status_code == 413 and r.get_json()["error"]["code"] in ("too_large", "photo_too_large")


def test_duplicate_listing_warning(seller):
    b = book(seller)
    first = lid(listing(seller, b))
    r = listing(seller, b)
    assert r.status_code == 409 and r.get_json()["error"]["code"] == "duplicate_listing" and r.get_json()["error"]["listing_id"] == first
    assert listing(seller, b, confirm_duplicate="true").status_code == 201


# ---------- visibility ----------
def test_non_live_listings_only_visible_to_owner(seller, make_user, client):
    l = lid(listing(seller, book(seller)))
    seller.delete(f"/api/listings/{l}")
    assert client.get(f"/api/listings/{l}").status_code == 404
    assert make_user("o@x.com").get(f"/api/listings/{l}").status_code == 404
    assert seller.get(f"/api/listings/{l}").get_json()["listing"]["status"] == "withdrawn"
    assert make_user("admin@x.com", admin=True).get(f"/api/listings/{l}").status_code == 200


# ---------- edit and status changes ----------
def test_edit_rules(seller, make_user):
    l = lid(listing(seller, book(seller)))
    assert seller.put(f"/api/listings/{l}", {"price": 199.5, "condition": "fair", "description": "Updated"}).status_code == 200
    d = seller.get(f"/api/listings/{l}").get_json()["listing"]
    assert d["price"] == 199.5 and d["condition"] == "fair" and d["description"] == "Updated" and d["meetup_area"] == "Main library"
    assert seller.put(f"/api/listings/{l}", {"price": "x"}).status_code == 400
    assert make_user("o@x.com").put(f"/api/listings/{l}", {"price": 1}).status_code == 403
    seller.post(f"/api/listings/{l}/sold")
    assert seller.put(f"/api/listings/{l}", {"price": 5}).status_code == 409


def test_withdraw_sold_renew_transitions(app, seller, make_user):
    other = make_user("o@x.com")
    a, b = lid(listing(seller, book(seller))), lid(listing(seller, book(seller, "Other", "Someone")))
    assert other.post(f"/api/listings/{a}/sold").status_code == 403
    assert other.delete(f"/api/listings/{a}").status_code == 403
    sql(app, "UPDATE listings SET expires_at = '2001-01-01' WHERE id=:i", i=a)
    assert seller.get("/api/me/listings").get_json()["listings"][-1]["expired"] is True
    assert seller.post(f"/api/listings/{a}/renew").status_code == 200
    assert seller.get(f"/api/listings/{a}").get_json()["listing"]["expired"] is False
    assert seller.post(f"/api/listings/{a}/sold").status_code == 200
    assert seller.post(f"/api/listings/{a}/sold").status_code == 409
    assert seller.delete(f"/api/listings/{a}").status_code == 409
    assert seller.delete(f"/api/listings/{b}").status_code == 200
    assert seller.post(f"/api/listings/{b}/renew").status_code == 409


def test_withdraw_and_sold_settle_open_requests(app, seller, make_user):
    buyer = make_user("b@x.com")
    l1, l2 = lid(listing(seller, book(seller))), lid(listing(seller, book(seller, "Two", "Auth Two")))
    bid = sql(app, "SELECT id FROM users WHERE email='b@x.com'").scalar()
    for l, status in ((l1, "pending"), (l2, "accepted")):
        sql(app, "INSERT INTO exchange_requests (listing_id, buyer_id, status) VALUES (:l,:b,:s)", l=l, b=bid, s=status)
    seller.delete(f"/api/listings/{l1}")
    seller.post(f"/api/listings/{l2}/sold")
    assert sql(app, "SELECT status FROM exchange_requests WHERE listing_id=:l", l=l1).scalar() == "declined"
    assert sql(app, "SELECT status FROM exchange_requests WHERE listing_id=:l", l=l2).scalar() == "completed"


def test_photo_add_and_delete_rules(seller, make_user):
    l = lid(listing(seller, book(seller), photos=files(png(), png("green"), png("blue"))))
    ids = [p["id"] for p in seller.get(f"/api/listings/{l}").get_json()["listing"]["photos"]]
    assert seller.post_form(f"/api/listings/{l}/photos", {"photos": files(png(), png())}).status_code == 400   # would make 5
    assert seller.post_form(f"/api/listings/{l}/photos", {"photos": files(png())}).status_code == 201
    assert make_user("o@x.com").delete(f"/api/listings/{l}/photos/{ids[0]}").status_code == 403
    for pid in ids:
        assert seller.delete(f"/api/listings/{l}/photos/{pid}").status_code == 200
    last = seller.get(f"/api/listings/{l}").get_json()["listing"]["photos"][0]["id"]
    r = seller.delete(f"/api/listings/{l}/photos/{last}")
    assert r.status_code == 409 and r.get_json()["error"]["code"] == "last_photo"
    assert seller.delete(f"/api/listings/{l}/photos/99999").status_code == 404


def test_my_listings_only_shows_own(seller, make_user):
    lid(listing(seller, book(seller)))
    other = make_user("o@x.com")
    lid(listing(other, book(other, "Their Book", "Their Author")))
    mine = seller.get("/api/me/listings").get_json()["listings"]
    assert len(mine) == 1 and mine[0]["book"]["title"] == "Algorithms" and mine[0]["pending_requests"] == 0
    assert other.get("/api/me/listings").get_json()["listings"][0]["book"]["title"] == "Their Book"


# ---------- search ----------
@pytest.fixture
def market(app, make_user):
    """Three sellers in two cities with varied books, courses, prices and conditions."""
    s1, s2, s3 = (make_user("s1@x.com", name="Asha K"), make_user("s2@x.com", name="Ravi P"), make_user("s3@x.com", name="Meera N"))
    sql(app, "UPDATE users SET city='Bengaluru' WHERE email IN ('s1@x.com','s3@x.com')")
    sql(app, "UPDATE users SET city='Chennai' WHERE email='s2@x.com'")
    anna, iisc = course(s1, "Anna University", "CS301"), course(s1, "Indian Institute of Science", "CS301")
    ma = course(s1, "Anna University", "MA101")
    algo = book(s1, "Algorithms", "Cormen", "9780262033848")
    algo_ds = book(s1, "Algorithms and Data Structures", "Wirth")
    nets = book(s1, "Computer Networks", "Tanenbaum", "9780132126953")
    calc = book(s1, "Calculus", "Stewart")
    ids = {
        "algo_cheap": lid(listing(s1, algo, price="100", condition="fair", course_id=anna["id"], term_season="odd", term_year="2026")),
        "algo_ds": lid(listing(s2, algo_ds, price="300", condition="like_new", course_id=anna["id"], term_season="even", term_year="2026")),
        "nets": lid(listing(s2, nets, price="450", condition="new", course_id=iisc["id"], term_season="odd", term_year="2026")),
        "calc": lid(listing(s3, calc, price="150", condition="good", course_id=ma["id"], term_season="odd", term_year="2025")),
    }
    return {"ids": ids, "anna": anna, "iisc": iisc, "client": make_user("viewer@x.com")}


def titles(c, qs):
    r = c.get("/api/listings?" + qs).get_json()
    return [x["book"]["title"] for x in r["listings"]]


def test_search_by_title_author_isbn_and_course_code(market):
    c = market["client"]
    assert set(titles(c, "q=algorithms")) == {"Algorithms", "Algorithms and Data Structures"}
    assert titles(c, "q=tanenbaum") == ["Computer Networks"]
    assert titles(c, "q=networks tanenbaum") == ["Computer Networks"]          # words in any order, across title and author
    assert titles(c, "q=netw") == ["Computer Networks"]                         # partial word
    assert titles(c, "q=978-0-13-212695-3") == ["Computer Networks"]
    assert set(titles(c, "q=cs301")) == {"Algorithms", "Algorithms and Data Structures", "Computer Networks"}
    assert titles(c, "q=cs 301&institution_id=" + str(market["iisc"]["institution_id"])) == ["Computer Networks"]
    assert titles(c, "q=zzzznothing") == []
    assert titles(c, "q=%25") == [] and titles(c, "q=_") == []                  # wildcards are literal


def test_search_relevance_puts_exact_title_first(market):
    assert titles(market["client"], "q=algorithms")[0] == "Algorithms"


def test_search_filters(market):
    c = market["client"]
    assert titles(c, f"course_id={market['anna']['id']}") and set(titles(c, f"course_id={market['anna']['id']}")) == {"Algorithms", "Algorithms and Data Structures"}
    assert titles(c, "term_season=even&term_year=2026") == ["Algorithms and Data Structures"]
    assert titles(c, "term_year=2025") == ["Calculus"]
    assert set(titles(c, "condition=new,like_new")) == {"Computer Networks", "Algorithms and Data Structures"}
    assert set(titles(c, "min_price=120&max_price=300")) == {"Calculus", "Algorithms and Data Structures"}
    assert set(titles(c, "city=chennai")) == {"Algorithms and Data Structures", "Computer Networks"}
    assert set(titles(c, "city=Bengaluru")) == {"Algorithms", "Calculus"}
    for bad in ["condition=mint", "min_price=abc", "term_season=monsoon", "sort=random", "institution_id=x"]:
        assert c.get("/api/listings?" + bad).status_code == 400, bad


def test_search_sort_and_pagination(market, client):
    c = market["client"]
    assert titles(c, "sort=price_asc") == ["Algorithms", "Calculus", "Algorithms and Data Structures", "Computer Networks"]
    assert titles(c, "sort=price_desc")[0] == "Computer Networks"
    assert titles(c, "sort=newest")[0] == "Calculus"
    p1 = client.get("/api/listings?per_page=3&page=1&sort=price_asc").get_json()   # guests can search too
    p2 = client.get("/api/listings?per_page=3&page=2&sort=price_asc").get_json()
    assert p1["total"] == 4 and p1["pages"] == 2 and len(p1["listings"]) == 3 and len(p2["listings"]) == 1
    assert "meetup_area" not in p1["listings"][0] and "description" not in p1["listings"][0]
    assert client.get("/api/listings?per_page=500").get_json()["per_page"] == 50


def test_search_excludes_expired_and_non_active(app, market):
    c, ids = market["client"], market["ids"]
    sql(app, "UPDATE listings SET expires_at='2001-01-01' WHERE id=:i", i=ids["calc"])
    sql(app, "UPDATE listings SET status='reserved' WHERE id=:i", i=ids["nets"])
    sql(app, "UPDATE listings SET status='sold' WHERE id=:i", i=ids["algo_ds"])
    assert titles(c, "") == ["Algorithms"]
    assert c.get("/api/listings").get_json()["total"] == 1
