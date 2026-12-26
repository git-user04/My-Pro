"""Scheduled maintenance (FR-R7, FR-L6). Every job is idempotent, so running twice is harmless."""
from datetime import timedelta

from flask import current_app

from .extensions import db
from .notifications.service import already_sent, flush_emails, notify
from .utils.db import rows, run
from .utils.timeutil import utcnow


def expire_pending_requests():
    """Pending requests with no seller response for REQUEST_EXPIRY_DAYS become 'expired'."""
    cutoff = utcnow() - timedelta(days=current_app.config["REQUEST_EXPIRY_DAYS"])
    n = 0
    for r in rows("""SELECT r.id, r.buyer_id, b.title FROM exchange_requests r JOIN listings l ON l.id = r.listing_id
                     JOIN books b ON b.id = l.book_id WHERE r.status = 'pending' AND r.updated_at < :c""", c=cutoff):
        if run("UPDATE exchange_requests SET status = 'expired' WHERE id = :i AND status = 'pending'", i=r["id"]).rowcount:
            notify(r["buyer_id"], "request_expired", f"Your request for \"{r['title']}\" expired because the seller did not respond.",
                   f"/request.html?id={r['id']}", {"request_id": r["id"]})
            n += 1
    db.session.commit()
    flush_emails()
    return n


def remind_stale_reservations():
    """Reserved for RESERVATION_REMINDER_DAYS with no completion: nudge the seller once per reservation."""
    cutoff = utcnow() - timedelta(days=current_app.config["RESERVATION_REMINDER_DAYS"])
    n = 0
    for r in rows("""SELECT r.id, l.seller_id, b.title FROM exchange_requests r JOIN listings l ON l.id = r.listing_id
                     JOIN books b ON b.id = l.book_id
                     WHERE r.status = 'accepted' AND l.status = 'reserved' AND r.responded_at < :c""", c=cutoff):
        ref = f"reservation-{r['id']}"
        if not already_sent(r["seller_id"], "reservation_stale", ref):
            notify(r["seller_id"], "reservation_stale",
                   f"\"{r['title']}\" has been reserved for over {current_app.config['RESERVATION_REMINDER_DAYS']} days. "
                   "Mark it sold, or reopen it if the meetup fell through.", f"/request.html?id={r['id']}",
                   {"request_id": r["id"]}, email=True, ref=ref)
            n += 1
    db.session.commit()
    flush_emails()
    return n


def notify_expired_listings():
    """Active listings past expires_at are hidden from search; tell the seller once so they can renew (FR-L6)."""
    n = 0
    for r in rows("""SELECT l.id, l.seller_id, l.expires_at, b.title FROM listings l JOIN books b ON b.id = l.book_id
                     WHERE l.status = 'active' AND l.expires_at < :n""", n=utcnow()):
        ref = f"listing-{r['id']}-{r['expires_at']:%Y%m%d%H%M%S}"
        if not already_sent(r["seller_id"], "listing_expired", ref):
            notify(r["seller_id"], "listing_expired", f"Your listing \"{r['title']}\" has expired. Renew it to show it to buyers again.",
                   "/my-listings.html", {"listing_id": r["id"]}, email=True, ref=ref)
            n += 1
    db.session.commit()
    flush_emails()
    return n


def run_all():
    return {"expired_requests": expire_pending_requests(), "stale_reservations": remind_stale_reservations(),
            "expired_listings": notify_expired_listings()}


def start_scheduler(app):
    """In-process scheduler for single-worker deployments. With several workers, set SCHEDULER_ENABLED=false and
    run `flask run-jobs` from cron instead."""
    import os
    if os.environ.get("FLASK_DEBUG") == "1" and os.environ.get("WERKZEUG_RUN_MAIN") != "true":
        return None  # the reloader's parent process must not start a second scheduler
    from apscheduler.schedulers.background import BackgroundScheduler

    def tick():
        with app.app_context():
            try:
                run_all()
            except Exception:  # noqa: BLE001
                app.logger.exception("scheduled jobs failed")
                db.session.rollback()

    sched = BackgroundScheduler(daemon=True)
    sched.add_job(tick, "interval", minutes=app.config["JOB_INTERVAL_MINUTES"], id="maintenance", max_instances=1, coalesce=True)
    sched.start()
    return sched
