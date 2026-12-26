from flask import Blueprint, g, jsonify, request

from ..auth.decorators import login_required, verified_required
from ..extensions import limiter
from ..utils.validators import json_body
from . import services

bp = Blueprint("requests", __name__, url_prefix="/api")


@bp.post("/listings/<int:listing_id>/requests")
@verified_required
@limiter.limit("30 per hour")
def create(listing_id):
    rid = services.create_request(listing_id, json_body(), g.user)
    return jsonify({"id": rid, "message": "Request sent. We'll tell you when the seller responds."}), 201


@bp.get("/me/requests")
@login_required
def mine():
    return jsonify(services.list_mine(g.user))


@bp.get("/requests/<int:request_id>")
@login_required
def detail(request_id):
    return jsonify({"request": services.get_request(request_id, g.user)})


@bp.post("/requests/<int:request_id>/accept")
@verified_required
def accept(request_id):
    services.accept(request_id, request.get_json(silent=True) or {}, g.user)
    return jsonify({"message": "Request accepted. The listing is now reserved."})


@bp.post("/requests/<int:request_id>/decline")
@verified_required
def decline(request_id):
    services.decline(request_id, g.user)
    return jsonify({"message": "Request declined."})


@bp.post("/requests/<int:request_id>/cancel")
@login_required
def cancel(request_id):
    services.cancel(request_id, g.user)
    return jsonify({"message": "Request cancelled."})


@bp.post("/requests/<int:request_id>/reopen")
@login_required
def reopen(request_id):
    services.reopen(request_id, g.user)
    return jsonify({"message": "Listing reopened."})


@bp.post("/requests/<int:request_id>/complete")
@login_required
def complete(request_id):
    services.complete(request_id, g.user)
    return jsonify({"message": "Marked as sold. Don't forget to rate your buyer."})


@bp.post("/requests/<int:request_id>/meetup")
@login_required
@limiter.limit("60 per hour")
def propose(request_id):
    mid = services.propose_meetup(request_id, json_body(), g.user)
    return jsonify({"meetup_id": mid, "message": "Meetup proposed.", "safety_tips": services.SAFETY_TIPS}), 201


@bp.post("/meetups/<int:meetup_id>/confirm")
@login_required
def confirm(meetup_id):
    services.confirm_meetup(meetup_id, g.user)
    return jsonify({"message": "Meetup confirmed."})


@bp.post("/requests/<int:request_id>/rate")
@login_required
def rate(request_id):
    services.rate(request_id, json_body(), g.user)
    return jsonify({"message": "Thanks for rating."}), 201
