from flask import Blueprint, current_app, g, jsonify, request, send_from_directory
import re

from ..auth.decorators import login_required, verified_required
from ..extensions import limiter
from ..utils.errors import ApiError
from ..utils.validators import json_body
from . import services

bp = Blueprint("listings", __name__)


@bp.get("/api/listings")
def search():
    return jsonify(services.search(request.args))


@bp.post("/api/listings")
@verified_required
@limiter.limit("20 per hour")
def create():
    new_id = services.create_listing(request.form, request.files.getlist("photos"), g.user)
    return jsonify({"id": new_id, "message": "Your listing is live."}), 201


@bp.get("/api/listings/<int:listing_id>")
def detail(listing_id):
    return jsonify({"listing": services.get_detail(listing_id, g.user)})


@bp.put("/api/listings/<int:listing_id>")
@verified_required
def edit(listing_id):
    services.update_listing(listing_id, json_body(), g.user)
    return jsonify({"message": "Listing updated."})


@bp.delete("/api/listings/<int:listing_id>")
@login_required
def withdraw(listing_id):
    services.withdraw(listing_id, g.user)
    return jsonify({"message": "Listing withdrawn."})


@bp.post("/api/listings/<int:listing_id>/sold")
@login_required
def sold(listing_id):
    services.mark_sold(listing_id, g.user)
    return jsonify({"message": "Marked as sold."})


@bp.post("/api/listings/<int:listing_id>/renew")
@login_required
def renew(listing_id):
    services.renew(listing_id, g.user)
    return jsonify({"message": "Listing renewed."})


@bp.post("/api/listings/<int:listing_id>/photos")
@verified_required
@limiter.limit("40 per hour")
def add_photos(listing_id):
    services.add_photos(listing_id, request.files.getlist("photos"), g.user)
    return jsonify({"message": "Photos added."}), 201


@bp.delete("/api/listings/<int:listing_id>/photos/<int:photo_id>")
@login_required
def delete_photo(listing_id, photo_id):
    services.delete_photo(listing_id, photo_id, g.user)
    return jsonify({"message": "Photo removed."})


@bp.get("/api/me/listings")
@login_required
def mine():
    return jsonify({"listings": services.my_listings(g.user)})


@bp.get("/uploads/<name>")
def uploaded(name):
    if not re.fullmatch(r"[0-9a-f]{32}\.(jpg|png)", name):
        raise ApiError("not_found", "File not found.", 404)
    resp = send_from_directory(current_app.config["UPLOAD_DIR"], name, max_age=86400)
    resp.headers["Cache-Control"] = "public, max-age=86400"
    return resp
