import json
import threading
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.exc import IntegrityError

from app import jobs
from app.extensions import db
from conftest import Client, USER
from test_listings import book, files, lid, listing, png, sql

PHONE = "+91 98765 43210"


def future(days=2, naive=False):
    dt = datetime.now(timezone.utc) + timedelta(days=days)
    return dt.strftime("%Y-%m-%dT%H:%M:%S") if naive else dt.isoformat()


def ask(c, listing_id, **body):
    return c.post(f"/api/listings/{listing_id}/requests", body)


def rid(r):
    assert r.status_code == 201, r.get_json()
    return r.get_json()["id"]


def view(c, request_id):
    r = c.get(f"/api/requests/{request_id}")
    assert r.status_code == 200, r.get_json()
    return r.get_json()["request"]


@pytest.fixture
def trade(make_user):
    seller = make_user("seller@x.com", name="Sana Rao")
    seller.put("/api/me", {"contact_phone": PHONE})
    b1 = make_user("b1@x.com", name="Arjun Menon")
    b2 = make_user("b2@x.com", name="Meera Das")
    l = lid(listing(seller, book(seller)))
    return type("T", (), dict(seller=seller, b1=b1, b2=b2, listing=l))


@pytest.fixture
def accepted(trade):
    r1 = rid(ask(trade.b1, trade.listing, message="Still available?"))
    assert trade.seller.post(f"/api/requests/{r1}/accept", {"share_contact": "email"}).status_code == 200
    trade.r1 = r1
    return trade


# ---------- creating a request ----------
def test_request_notifies_seller_in_app_and_by_email(app, trade):
    r = rid(ask(trade.b1, trade.listing, message="Hi!", offered_price=200, share_contact="email"))
    inbox = trade.seller.get("/api/me/notifications").get_json()
    assert inbox["unread_count"] == 1 and inbox["notifications"][0]["type"] == "request_received"
    assert inbox["notifications"][0]["url"] == f"/request.html?id={r}"
    assert any(m["to"] == "seller@x.com" for m in app.extensions["outbox"])
    d = view(trade.seller, r)
    assert d["role"] == "seller" and d["offered_price"] == 200.0 and d["message"] == "Hi!" and d["actions"] == ["accept", "decline"]


@pytest.mark.parametrize("body,code", [
    ({"offered_price": "abc"}, 400), ({"offered_price": -5}, 400), ({"message": "x" * 501}, 400),
    ({"share_contact": "fax"}, 400), ({"share_contact": "phone"}, 400)])   # b1 has no phone saved
def test_request_validation(trade, body, code):
    assert ask(trade.b1, trade.listing, **body).status_code == code


def test_request_rules(app, trade, make_user, client):
    assert ask(client, trade.listing).status_code == 401
    assert ask(trade.seller, trade.listing).get_json()["error"]["code"] == "own_listing"
    assert ask(make_user("u@x.com", verified=False), trade.listing).get_json()["error"]["code"] == "email_not_verified"
    assert ask(trade.b1, 9999).status_code == 404
    first = rid(ask(trade.b1, trade.listing))
    dup = ask(trade.b1, trade.listing)
    assert dup.status_code == 409 and dup.get_json()["error"]["request_id"] == first          # FR-R8
    sql(app, "UPDATE listings SET expires_at='2001-01-01' WHERE id=:i", i=trade.listing)
    assert ask(trade.b2, trade.listing).get_json()["error"]["code"] == "not_available"          # expired
    sql(app, "UPDATE listings SET expires_at='2099-01-01', status='withdrawn' WHERE id=:i", i=trade.listing)
    assert ask(trade.b2, trade.listing).status_code == 404


def test_phone_can_be_shared_once_saved(trade):
    trade.b1.put("/api/me", {"contact_phone": "+91 91234 56789"})
    assert ask(trade.b1, trade.listing, share_contact="phone").status_code == 201


def test_listing_page_shows_my_request_state(trade):
    assert trade.b1.get(f"/api/listings/{trade.listing}").get_json()["listing"]["my_request"] is None
    r = rid(ask(trade.b1, trade.listing))
    assert trade.b1.get(f"/api/listings/{trade.listing}").get_json()["listing"]["my_request"] == {"id": r, "status": "pending"}
    assert trade.seller.get(f"/api/listings/{trade.listing}").get_json()["listing"]["pending_requests"] == 1


# ---------- G4: contact privacy ----------
def test_no_contact_before_acceptance_and_only_chosen_detail_after(app, trade, make_user, client):
    r = rid(ask(trade.b1, trade.listing, share_contact="email"))
    for who in (trade.b1, trade.seller):
        v = view(who, r)
        assert v["contact"] is None
        assert "seller@x.com" not in json.dumps(v) and "b1@x.com" not in json.dumps(v) and PHONE not in json.dumps(v)
    assert "@x.com" not in json.dumps(trade.b1.get(f"/api/listings/{trade.listing}").get_json())
    trade.seller.post(f"/api/requests/{r}/accept", {"share_contact": "phone"})
    assert view(trade.b1, r)["contact"] == {"name": "Sana", "method": "phone", "value": PHONE}       # seller chose phone
    assert view(trade.seller, r)["contact"] == {"name": "Arjun", "method": "email", "value": "b1@x.com"}  # buyer chose email
    assert make_user("stranger@x.com").get(f"/api/requests/{r}").status_code == 404                 # third party
    assert make_user("stranger2@x.com", verified=False).get(f"/api/requests/{r}").status_code == 404
    assert client.get(f"/api/requests/{r}").status_code == 401
    admin = make_user("admin@x.com", admin=True)
    assert view(admin, r)["contacts"]["buyer"]["value"] == "b1@x.com"
    # emails sent along the way never carry contact details
    bodies = " ".join(m["body"] for m in app.extensions["outbox"])
    assert PHONE not in bodies and "b1@x.com" not in bodies.replace("to b1@x.com", "")


def test_contact_disappears_after_completion(accepted):
    accepted.seller.post(f"/api/requests/{accepted.r1}/complete")
    assert view(accepted.b1, accepted.r1)["contact"] is None


def test_accept_needs_phone_when_sharing_phone(trade, make_user):
    seller2 = make_user("s2@x.com")
    l = lid(listing(seller2, book(seller2, "Other", "Someone Else")))
    r = rid(ask(trade.b1, l))
    assert seller2.post(f"/api/requests/{r}/accept", {"share_contact": "phone"}).get_json()["error"]["code"] == "phone_missing"


# ---------- accept: reserve + queue ----------
def test_accept_reserves_listing_and_blocks_new_requests(accepted):
    d = accepted.seller.get(f"/api/listings/{accepted.listing}").get_json()["listing"]
    assert d["status"] == "reserved"
    assert ask(accepted.b2, accepted.listing).get_json()["error"]["code"] == "not_available"       # no new requests while reserved


def test_other_pending_requests_are_queued_by_default(trade):
    r1, r2 = rid(ask(trade.b1, trade.listing)), rid(ask(trade.b2, trade.listing))
    trade.seller.post(f"/api/requests/{r2}/accept", {})
    assert view(trade.b1, r1)["status"] == "queued" and view(trade.b2, r2)["status"] == "accepted"
    assert any(n["type"] == "request_queued" for n in trade.b1.get("/api/me/notifications").get_json()["notifications"])
    assert trade.seller.post(f"/api/requests/{r1}/accept", {}).get_json()["error"]["code"] == "listing_not_available"


def test_other_pending_requests_declined_when_queue_is_off(app, trade):
    app.config["QUEUE_PENDING_ON_ACCEPT"] = False
    try:
        r1, r2 = rid(ask(trade.b1, trade.listing)), rid(ask(trade.b2, trade.listing))
        trade.seller.post(f"/api/requests/{r1}/accept", {})
        assert view(trade.b2, r2)["status"] == "declined"
    finally:
        app.config["QUEUE_PENDING_ON_ACCEPT"] = True


def test_only_the_seller_can_accept_or_decline(trade):
    r = rid(ask(trade.b1, trade.listing))
    assert trade.b1.post(f"/api/requests/{r}/accept", {}).status_code == 403
    assert trade.b2.post(f"/api/requests/{r}/decline").status_code == 403
    assert trade.seller.post("/api/requests/9999/accept", {}).status_code == 404
    assert trade.seller.post(f"/api/requests/{r}/decline").status_code == 200
    assert trade.seller.post(f"/api/requests/{r}/accept", {}).get_json()["error"]["code"] == "invalid_status"
    assert view(trade.b1, r)["status"] == "declined"
    assert ask(trade.b1, trade.listing).status_code == 201          # after a decline the buyer may ask again


# ---------- the concurrency guarantee ----------
def test_two_simultaneous_accepts_never_both_win(app, make_user):
    seller = make_user("seller@x.com")
    buyers = [make_user("a@x.com"), make_user("b@x.com")]
    for round_no in range(4):
        l = lid(listing(seller, book(seller, f"Book {round_no}", f"Author {round_no}")))
        ids = [rid(ask(b, l)) for b in buyers]
        clients = []
        for _ in range(2):  # two independent sessions of the same seller, like two browser tabs
            c = Client(app)
            assert c.post("/api/auth/login", {"email": "seller@x.com", "password": USER["password"]}).status_code == 200
            clients.append(c)
        gate, codes = threading.Barrier(2), []

        def go(c, request_id):
            gate.wait()
            codes.append(c.post(f"/api/requests/{request_id}/accept", {}).status_code)

        threads = [threading.Thread(target=go, args=(c, i)) for c, i in zip(clients, ids)]
        [t.start() for t in threads]; [t.join() for t in threads]
        assert sorted(codes) == [200, 409], codes
        with app.app_context():
            accepted = db.session.execute(db.text("SELECT COUNT(*) FROM exchange_requests WHERE listing_id=:l AND status='accepted'"), {"l": l}).scalar()
            status = db.session.execute(db.text("SELECT status FROM listings WHERE id=:l"), {"l": l}).scalar()
        assert accepted == 1 and status == "reserved"


def test_database_itself_refuses_a_second_accepted_request(app, trade):
    r1, r2 = rid(ask(trade.b1, trade.listing)), rid(ask(trade.b2, trade.listing))
    sql(app, "UPDATE exchange_requests SET status='accepted' WHERE id=:i", i=r1)
    with pytest.raises(IntegrityError):
        sql(app, "UPDATE exchange_requests SET status='accepted' WHERE id=:i", i=r2)


# ---------- cancel / reopen / queue ----------
def test_buyer_cancels_pending_request(trade):
    r = rid(ask(trade.b1, trade.listing))
    assert trade.b2.post(f"/api/requests/{r}/cancel").status_code == 403
    assert trade.b1.post(f"/api/requests/{r}/cancel").status_code == 200
    assert trade.b1.post(f"/api/requests/{r}/cancel").status_code == 409
    assert view(trade.seller, r)["status"] == "cancelled"


def test_accepted_buyer_backs_out_and_queue_returns_to_seller(trade):
    r1, r2 = rid(ask(trade.b1, trade.listing)), rid(ask(trade.b2, trade.listing))
    trade.seller.post(f"/api/requests/{r1}/accept", {})
    trade.b1.post(f"/api/requests/{r1}/meetup", {"place": "Library steps", "scheduled_at": future()})
    assert view(trade.seller, r2)["status"] == "queued"
    assert trade.b1.post(f"/api/requests/{r1}/cancel").status_code == 200
    assert trade.seller.get(f"/api/listings/{trade.listing}").get_json()["listing"]["status"] == "active"
    assert view(trade.b2, r2)["status"] == "pending"                       # next in line is back on the seller's desk
    assert view(trade.seller, r1)["meetup"]["status"] == "cancelled"
    assert trade.seller.post(f"/api/requests/{r2}/accept", {}).status_code == 200


def test_seller_reopens_when_meetup_falls_through(trade):
    r1 = rid(ask(trade.b1, trade.listing))
    trade.seller.post(f"/api/requests/{r1}/accept", {})
    assert trade.b1.post(f"/api/requests/{r1}/reopen").status_code == 403
    assert trade.seller.post(f"/api/requests/{r1}/reopen").status_code == 200
    assert trade.seller.get(f"/api/listings/{trade.listing}").get_json()["listing"]["status"] == "active"
    assert view(trade.b1, r1)["status"] == "cancelled" and view(trade.b1, r1)["contact"] is None
    assert trade.seller.post(f"/api/requests/{r1}/reopen").status_code == 409


# ---------- meetups ----------
def test_meetup_propose_confirm_and_counter(accepted):
    s, b, r = accepted.seller, accepted.b1, accepted.r1
    p = s.post(f"/api/requests/{r}/meetup", {"place": "Main library entrance", "scheduled_at": future()})
    assert p.status_code == 201 and len(p.get_json()["safety_tips"]) >= 3                # safety tips shown at proposal time
    mid = p.get_json()["meetup_id"]
    assert view(b, r)["actions"].count("confirm_meetup") == 1 and "confirm_meetup" not in view(s, r)["actions"]
    assert s.post(f"/api/meetups/{mid}/confirm").get_json()["error"]["code"] == "own_proposal"
    counter = b.post(f"/api/requests/{r}/meetup", {"place": "Campus cafe", "scheduled_at": future(3, naive=True)})
    assert counter.get_json()["meetup_id"] == mid                                         # same meetup, replaced
    assert view(s, r)["meetup"]["place"] == "Campus cafe" and view(s, r)["meetup"]["status"] == "proposed"
    assert b.post(f"/api/meetups/{mid}/confirm").status_code == 403
    assert s.post(f"/api/meetups/{mid}/confirm").status_code == 200
    assert view(b, r)["meetup"]["status"] == "confirmed"
    assert s.post(f"/api/meetups/{mid}/confirm").status_code == 409
    assert any(n["type"] == "meetup_confirmed" for n in b.get("/api/me/notifications").get_json()["notifications"])


def test_meetup_rules(app, trade, make_user):
    r = rid(ask(trade.b1, trade.listing))
    assert trade.b1.post(f"/api/requests/{r}/meetup", {"place": "Library", "scheduled_at": future()}).status_code == 409   # not accepted yet
    trade.seller.post(f"/api/requests/{r}/accept", {})
    ok = {"place": "Library", "scheduled_at": future()}
    assert make_user("x@x.com").post(f"/api/requests/{r}/meetup", ok).status_code == 404
    for bad in [{"place": "ab"}, {"scheduled_at": "tomorrow"}, {"scheduled_at": future(-1)}, {"scheduled_at": future(400)}, {"scheduled_at": None}]:
        assert trade.b1.post(f"/api/requests/{r}/meetup", {**ok, **bad}).status_code == 400, bad
    mid = trade.b1.post(f"/api/requests/{r}/meetup", ok).get_json()["meetup_id"]
    assert make_user("x2@x.com").post(f"/api/meetups/{mid}/confirm").status_code == 404
    assert trade.seller.post("/api/meetups/9999/confirm").status_code == 404


# ---------- complete + ratings ----------
def test_complete_sells_listing_and_settles_queue_then_both_rate(accepted):
    assert accepted.b1.post(f"/api/requests/{accepted.r1}/complete").status_code == 403
    assert accepted.seller.post(f"/api/requests/{accepted.r1}/complete").status_code == 200
    assert view(accepted.b1, accepted.r1)["status"] == "completed"
    assert accepted.seller.get(f"/api/listings/{accepted.listing}").get_json()["listing"]["status"] == "sold"
    assert any(n["type"] == "exchange_completed" for n in accepted.b1.get("/api/me/notifications").get_json()["notifications"])
    assert accepted.seller.post(f"/api/requests/{accepted.r1}/complete").status_code == 409
    assert "rate" in view(accepted.b1, accepted.r1)["actions"]
    assert accepted.b1.post(f"/api/requests/{accepted.r1}/rate", {"score": 5, "comment": "Smooth"}).status_code == 201
    assert accepted.b1.post(f"/api/requests/{accepted.r1}/rate", {"score": 4}).get_json()["error"]["code"] == "already_rated"
    assert accepted.seller.post(f"/api/requests/{accepted.r1}/rate", {"score": 3}).status_code == 201
    assert "rate" not in view(accepted.b1, accepted.r1)["actions"]
    # each side now shows the other's new average
    assert view(accepted.b1, accepted.r1)["other_party"] == {"first_name": "Sana", "rating_avg": 5.0, "rating_count": 1}
    assert view(accepted.seller, accepted.r1)["other_party"]["rating_avg"] == 3.0


def test_queued_requests_are_declined_when_sold(trade):
    r1, r2 = rid(ask(trade.b1, trade.listing)), rid(ask(trade.b2, trade.listing))
    trade.seller.post(f"/api/requests/{r1}/accept", {})
    trade.seller.post(f"/api/requests/{r1}/complete")
    assert view(trade.b2, r2)["status"] == "declined"
    assert any("sold to someone else" in n["text"] for n in trade.b2.get("/api/me/notifications").get_json()["notifications"])


def test_rating_rules(app, accepted, make_user):
    assert accepted.b1.post(f"/api/requests/{accepted.r1}/rate", {"score": 5}).get_json()["error"]["code"] == "invalid_status"
    accepted.seller.post(f"/api/requests/{accepted.r1}/complete")
    for bad in [{"score": 0}, {"score": 6}, {"score": "5"}, {"score": True}, {}, {"score": 3.5}]:
        assert accepted.b1.post(f"/api/requests/{accepted.r1}/rate", bad).status_code == 400, bad
    assert make_user("x@x.com").post(f"/api/requests/{accepted.r1}/rate", {"score": 5}).status_code == 404
    accepted.b1.post(f"/api/requests/{accepted.r1}/rate", {"score": 5})
    assert float(sql(app, "SELECT rating_avg FROM users WHERE email='seller@x.com'").scalar()) == 5.0


def test_withdrawing_listing_declines_reservation_and_tells_buyer(accepted):
    accepted.seller.delete(f"/api/listings/{accepted.listing}")
    assert view(accepted.b1, accepted.r1)["status"] == "declined"
    assert any("withdrawn" in n["text"] for n in accepted.b1.get("/api/me/notifications").get_json()["notifications"])


# ---------- my requests ----------
def test_my_requests_separates_sent_and_received(trade):
    r = rid(ask(trade.b1, trade.listing))
    sent = trade.b1.get("/api/me/requests").get_json()
    got = trade.seller.get("/api/me/requests").get_json()
    assert [x["id"] for x in sent["sent"]] == [r] and sent["received"] == []
    assert [x["id"] for x in got["received"]] == [r] and got["sent"] == []
    assert got["received"][0]["other_first_name"] == "Arjun" and "email" not in json.dumps(got)
    assert trade.b2.get("/api/me/requests").get_json() == {"sent": [], "received": []}


# ---------- notifications ----------
def test_notifications_read_state_and_isolation(trade):
    rid(ask(trade.b1, trade.listing)); rid(ask(trade.b2, trade.listing))
    inbox = trade.seller.get("/api/me/notifications").get_json()
    assert inbox["unread_count"] == 2
    first = inbox["notifications"][0]["id"]
    assert trade.b1.post("/api/me/notifications/read", {"ids": [first]}).status_code == 200      # not theirs: no effect
    assert trade.seller.get("/api/me/notifications").get_json()["unread_count"] == 2
    trade.seller.post("/api/me/notifications/read", {"ids": [first]})
    assert trade.seller.get("/api/me/notifications").get_json()["unread_count"] == 1
    assert len(trade.seller.get("/api/me/notifications?unread=1").get_json()["notifications"]) == 1
    trade.seller.post("/api/me/notifications/read", {"all": True})
    assert trade.seller.get("/api/me/notifications").get_json()["unread_count"] == 0
    assert trade.seller.post("/api/me/notifications/read", {"ids": "x"}).status_code == 400


def test_email_opt_out_is_respected(app, trade):
    trade.seller.put("/api/me", {"notify_email": False})
    app.extensions["outbox"].clear()
    rid(ask(trade.b1, trade.listing))
    assert not [m for m in app.extensions["outbox"] if m["to"] == "seller@x.com"]
    assert trade.seller.get("/api/me/notifications").get_json()["unread_count"] == 1      # in-app still works


# ---------- scheduled jobs ----------
def test_pending_requests_expire_after_seven_days(app, trade):
    old, fresh = rid(ask(trade.b1, trade.listing)), rid(ask(trade.b2, trade.listing))
    sql(app, "UPDATE exchange_requests SET updated_at = :d WHERE id = :i", d=datetime.now() - timedelta(days=8), i=old)
    with app.app_context():
        assert jobs.expire_pending_requests() == 1 and jobs.expire_pending_requests() == 0   # idempotent
    assert view(trade.b1, old)["status"] == "expired" and view(trade.b2, fresh)["status"] == "pending"
    assert any(n["type"] == "request_expired" for n in trade.b1.get("/api/me/notifications").get_json()["notifications"])
    assert ask(trade.b1, trade.listing).status_code == 201                              # may ask again after expiry


def test_queued_requests_do_not_expire_while_waiting(app, trade):
    r1, r2 = rid(ask(trade.b1, trade.listing)), rid(ask(trade.b2, trade.listing))
    trade.seller.post(f"/api/requests/{r1}/accept", {})
    sql(app, "UPDATE exchange_requests SET updated_at = :d WHERE id = :i", d=datetime.now() - timedelta(days=30), i=r2)
    with app.app_context():
        jobs.expire_pending_requests()
    assert view(trade.b2, r2)["status"] == "queued"


def test_stale_reservation_reminder_is_sent_once(app, accepted):
    sql(app, "UPDATE exchange_requests SET responded_at = :d WHERE id = :i", d=datetime.now() - timedelta(days=15), i=accepted.r1)
    with app.app_context():
        assert jobs.remind_stale_reservations() == 1 and jobs.remind_stale_reservations() == 0
    types = [n["type"] for n in accepted.seller.get("/api/me/notifications").get_json()["notifications"]]
    assert types.count("reservation_stale") == 1


def test_expired_listing_notice_once_and_again_after_renewal(app, trade):
    sql(app, "UPDATE listings SET expires_at = '2001-01-01 00:00:00' WHERE id=:i", i=trade.listing)
    with app.app_context():
        assert jobs.notify_expired_listings() == 1 and jobs.notify_expired_listings() == 0
    trade.seller.post(f"/api/listings/{trade.listing}/renew")
    sql(app, "UPDATE listings SET expires_at = '2002-02-02 00:00:00' WHERE id=:i", i=trade.listing)
    with app.app_context():
        assert jobs.notify_expired_listings() == 1                                       # a new expiry gets a new notice


def test_run_jobs_cli_command(app, trade):
    out = app.test_cli_runner().invoke(args=["run-jobs"])
    assert out.exit_code == 0 and "expired_requests" in out.output
