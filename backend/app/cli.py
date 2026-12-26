import os
import re

import click
from flask import current_app
from sqlalchemy import text

from .auth import services
from .extensions import db
from .utils.timeutil import utcnow
from .utils.validators import validate_email, validate_password


def run_schema(app):
    """Drop everything and recreate from db/schema.sql (used by init-db and the test suite)."""
    with open(app.config["SCHEMA_FILE"], encoding="utf-8") as f:
        sql = re.sub(r"--[^\n]*", "", f.read())
    with db.engine.begin() as conn:
        conn.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
        for (name,) in conn.execute(text("SHOW TABLES")).all():
            conn.execute(text(f"DROP TABLE IF EXISTS `{name}`"))
        conn.execute(text("SET FOREIGN_KEY_CHECKS = 1"))
        for stmt in (s.strip() for s in sql.split(";")):
            if stmt:
                conn.execute(text(stmt))


def register_cli(app):
    @app.cli.command("init-db")
    @click.confirmation_option(prompt="This DROPS all tables and recreates them. Continue?")
    def init_db():
        run_schema(current_app)
        click.echo("Database schema created.")

    @app.cli.command("create-admin")
    @click.option("--email", default=lambda: os.getenv("ADMIN_EMAIL"), required=True)
    @click.option("--password", default=lambda: os.getenv("ADMIN_PASSWORD"), required=True)
    @click.option("--name", default="Admin")
    @click.option("--city", default="Bengaluru")
    def create_admin(email, password, name, city):
        """FR-A8: admins exist only via the database / this command."""
        email, password = validate_email(email), validate_password(password)
        user = services.get_user_by_email(email)
        if user:
            db.session.execute(text("UPDATE users SET role='admin', email_verified=1 WHERE id=:i"), {"i": user.id})
        else:
            user = services.create_user(name, email, password, city)
            db.session.execute(text("UPDATE users SET role='admin', email_verified=1 WHERE id=:i"), {"i": user.id})
        db.session.commit()
        click.echo(f"Admin ready: {email}")


DEMO = {
    "Indian Institute of Science": ("Bengaluru", [
        ("CS301", "Algorithms", [("Introduction to Algorithms", "Cormen, Leiserson, Rivest, Stein", "3rd", "9780262033848", "required")]),
        ("MA101", "Calculus and Linear Algebra", [("Linear Algebra and Its Applications", "David C. Lay", "5th", None, "required")]),
    ]),
    "Anna University": ("Chennai", [
        ("CS3591", "Computer Networks", [("Computer Networks", "Andrew S. Tanenbaum", "5th", "9780132126953", "required")]),
        ("PH8151", "Engineering Physics", [("Concepts of Physics Vol. 1", "H. C. Verma", None, None, "recommended")]),
    ]),
    "Delhi Technological University": ("Delhi", [
        ("EE210", "Signals and Systems", [("Signals and Systems", "Alan V. Oppenheim", "2nd", None, "required")]),
    ]),
}


def seed_demo():
    """Small demo catalogue. Entries are pre-verified so the UI shows both states; one stays pending."""
    from .catalog.normalize import norm_course_code, norm_institution, norm_text
    for inst, (city, courses) in DEMO.items():
        res = db.session.execute(text("INSERT IGNORE INTO institutions (name, name_norm, city) VALUES (:n, :nn, :c)"),
                                 {"n": inst, "nn": norm_institution(inst), "c": city})
        iid = db.session.execute(text("SELECT id FROM institutions WHERE name_norm=:n"), {"n": norm_institution(inst)}).scalar()
        for code, title, books in courses:
            db.session.execute(text("INSERT IGNORE INTO courses (institution_id, course_code, course_title) VALUES (:i,:c,:t)"),
                               {"i": iid, "c": norm_course_code(code), "t": title})
            cid = db.session.execute(text("SELECT id FROM courses WHERE institution_id=:i AND course_code=:c"),
                                     {"i": iid, "c": norm_course_code(code)}).scalar()
            for btitle, author, edition, isbn, req in books:
                db.session.execute(text("""INSERT IGNORE INTO books (isbn13, title, author, edition, title_norm)
                                           VALUES (:i,:t,:a,:e,:n)"""),
                                   {"i": isbn, "t": btitle, "a": author, "e": edition, "n": norm_text(btitle)})
                bid = db.session.execute(text("SELECT id FROM books WHERE title_norm=:n AND author=:a AND (edition <=> :e)"),
                                         {"n": norm_text(btitle), "a": author, "e": edition}).scalar()
                pending = code == "PH8151"
                db.session.execute(text("""INSERT IGNORE INTO course_books (course_id, book_id, requirement, status, confirm_count)
                                           VALUES (:c,:b,:r,:s,:n)"""),
                                   {"c": cid, "b": bid, "r": req, "s": "pending" if pending else "verified",
                                    "n": 0 if pending else current_app.config["VERIFY_THRESHOLD"]})
    db.session.commit()


def register_demo_cli(app):
    @app.cli.command("seed-demo")
    def _seed():
        """Load a few demo institutions, courses and books (safe to run twice)."""
        seed_demo()
        click.echo("Demo catalogue loaded.")


def register_jobs_cli(app):
    @app.cli.command("run-jobs")
    def _run_jobs():
        """Run maintenance once (expire requests, remind about reservations and expired listings). Use from cron."""
        from .jobs import run_all
        click.echo(run_all())
