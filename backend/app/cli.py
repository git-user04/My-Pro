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
