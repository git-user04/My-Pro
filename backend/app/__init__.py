from flask import Flask, g, jsonify, send_from_directory, session
from sqlalchemy import text

from .cli import register_cli, register_demo_cli, register_jobs_cli
from .config import Config
from .extensions import db, limiter
from .security import add_security_headers, csrf_protect
from .utils.errors import register_error_handlers


def create_app(config_object=None):
    cfg = config_object or Config
    app = Flask(__name__, static_folder=cfg.FRONTEND_DIR, static_url_path="")
    app.config.from_object(cfg)

    if not app.config["SECRET_KEY"] or app.config["SECRET_KEY"] == "change-me-to-a-long-random-string":
        if app.config["APP_ENV"] == "production":
            raise RuntimeError("Set a strong SECRET_KEY in the environment.")
        app.config["SECRET_KEY"] = "dev-only-insecure-key"
    if not app.config["SQLALCHEMY_DATABASE_URI"]:
        raise RuntimeError("DATABASE_URL is not set. Copy .env.example to .env and fill it in.")

    db.init_app(app)
    limiter.init_app(app)
    register_error_handlers(app)
    register_cli(app)
    register_demo_cli(app)
    register_jobs_cli(app)

    from .admin import routes as admin_routes
    from .auth import profile, routes as auth_routes
    from .catalog import routes as catalog_routes
    from .listings import routes as listing_routes
    from .notifications import routes as notification_routes
    from .requests import routes as request_routes
    for module in (auth_routes, profile, catalog_routes, listing_routes, request_routes, notification_routes, admin_routes):
        app.register_blueprint(module.bp)

    @app.before_request
    def load_user():
        g.user = None
        uid = session.get("user_id")
        if uid:
            row = db.session.execute(text("SELECT * FROM users WHERE id = :i"), {"i": uid}).first()
            if row and row.status == "active":
                g.user = row
            else:  # deleted or suspended: drop the session
                session.pop("user_id", None)

    app.before_request(csrf_protect)
    app.after_request(add_security_headers)

    if app.config["SCHEDULER_ENABLED"] and not app.config.get("TESTING"):
        from .jobs import start_scheduler
        start_scheduler(app)

    @app.get("/api/health")
    def health():
        return jsonify({"status": "ok"})

    @app.get("/")
    def index():
        return send_from_directory(app.static_folder, "index.html")

    return app
