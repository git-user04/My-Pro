import os
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
os.environ.setdefault("TEST_DATABASE_URL",
                      "mysql+pymysql://textswap:textswap@127.0.0.1:3306/textswap_test?charset=utf8mb4")

from app import create_app  # noqa: E402
from app.cli import run_schema  # noqa: E402
from app.config import TestConfig  # noqa: E402
from app.extensions import db  # noqa: E402


@pytest.fixture(scope="session")
def app():
    app = create_app(TestConfig)
    # Throwaway route to exercise the auth decorators (real protected routes arrive in later phases).
    from app.auth.decorators import verified_required
    app.add_url_rule("/api/_probe", "probe", verified_required(lambda: ("ok", 200)), methods=["POST"])
    with app.app_context():
        run_schema(app)
    return app


@pytest.fixture(autouse=True)
def clean_db(app):
    """Empty every table between tests (fast and keeps the schema)."""
    from sqlalchemy import text
    with app.app_context():
        with db.engine.begin() as c:
            c.execute(text("SET FOREIGN_KEY_CHECKS=0"))
            for (t,) in c.execute(text("SHOW TABLES")).all():
                c.execute(text(f"TRUNCATE TABLE `{t}`"))
            c.execute(text("SET FOREIGN_KEY_CHECKS=1"))
    app.extensions["outbox"] = []
    yield


class Client:
    """Test client that handles the CSRF token like the frontend does."""

    def __init__(self, app):
        self.c = app.test_client()
        self.app = app
        self.csrf = self.c.get("/api/auth/csrf").get_json()["csrf_token"]

    def _h(self, extra=None):
        h = {"X-CSRF-Token": self.csrf}
        h.update(extra or {})
        return h

    def get(self, url):
        return self.c.get(url)

    def post(self, url, json=None, headers=None):
        return self.c.post(url, json=json if json is not None else {}, headers=self._h(headers))

    def post_form(self, url, data, headers=None):
        return self.c.post(url, data=data, headers=self._h(headers), content_type="multipart/form-data")

    def put(self, url, json=None):
        return self.c.put(url, json=json or {}, headers=self._h())

    def delete(self, url, json=None):
        return self.c.delete(url, json=json or {}, headers=self._h())

    def last_token(self):
        body = self.app.extensions["outbox"][-1]["body"]
        return re.search(r"token=([\w\-]+)", body).group(1)


@pytest.fixture
def client(app):
    return Client(app)


USER = {"name": "Sana Rao", "email": "sana@example.com", "password": "Books1234", "city": "Bengaluru",
        "accept_terms": True}


@pytest.fixture
def registered(client):
    r = client.post("/api/auth/register", USER)
    assert r.status_code == 201, r.get_json()
    return client


@pytest.fixture
def make_user(app):
    """Factory: returns a logged-in Client. verified/admin are set directly in the DB."""
    from sqlalchemy import text

    def _make(email, verified=True, admin=False, name="Test User"):
        c = Client(app)
        r = c.post("/api/auth/register", {**USER, "email": email, "name": name})
        assert r.status_code == 201, r.get_json()
        with app.app_context():
            db.session.execute(text("UPDATE users SET email_verified=:v, role=:r WHERE email=:e"),
                               {"v": int(verified), "r": "admin" if admin else "student", "e": email})
            db.session.commit()
        return c
    return _make
