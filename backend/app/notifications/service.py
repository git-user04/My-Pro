import json

from flask import current_app, g

from ..extensions import db
from ..utils.db import one, rows, run
from ..utils.mailer import send_email


def notify(user_id, ntype, text, url, payload=None, email=False, ref=None):
    """Insert an in-app notification (FR-N1). With email=True also queue an email (FR-N2), which is only sent
    by flush_emails() AFTER the caller commits, and only if the user has not opted out.
    Emails never contain contact details."""
    run("INSERT INTO notifications (user_id, type, payload, ref) VALUES (:u, :t, :p, :r)",
        u=user_id, t=ntype, p=json.dumps({"text": text, "url": url, **(payload or {})}), r=ref)
    if email:
        u = one("SELECT email, name, notify_email, status FROM users WHERE id = :i", i=user_id)
        if u and u["notify_email"] and u["status"] == "active":
            if "_emails" not in g:
                g._emails = []
            g._emails.append((u["email"], u["name"], text, url))


def flush_emails():
    """Send queued emails. Call after db.session.commit(). A mail failure never breaks the request."""
    for to, name, text, url in g.pop("_emails", []):
        try:
            send_email(to, text, f"Hi {name.split()[0]},\n\n{text}\n\nOpen it here: {current_app.config['BASE_URL']}{url}\n\n"
                                 "You can turn these emails off in Settings.")
        except Exception:  # noqa: BLE001
            current_app.logger.exception("notification email failed")


def already_sent(user_id, ntype, ref):
    return bool(one("SELECT id FROM notifications WHERE user_id = :u AND type = :t AND ref = :r LIMIT 1", u=user_id, t=ntype, r=ref))


def list_for(user_id, limit=30, unread_only=False):
    items = rows(f"""SELECT id, type, payload, is_read, created_at FROM notifications WHERE user_id = :u
                     {'AND is_read = 0' if unread_only else ''} ORDER BY id DESC LIMIT :l""", u=user_id, l=limit)
    out = []
    for n in items:
        data = json.loads(n["payload"])
        out.append({"id": n["id"], "type": n["type"], "text": data.get("text"), "url": data.get("url"),
                    "read": bool(n["is_read"]), "created_at": n["created_at"].isoformat() + "Z"})
    unread = one("SELECT COUNT(*) AS n FROM notifications WHERE user_id = :u AND is_read = 0", u=user_id)["n"]
    return out, unread


def mark_read(user_id, ids=None):
    if ids is None:
        run("UPDATE notifications SET is_read = 1 WHERE user_id = :u", u=user_id)
    else:
        for i in ids:
            run("UPDATE notifications SET is_read = 1 WHERE user_id = :u AND id = :i", u=user_id, i=i)
    db.session.commit()
