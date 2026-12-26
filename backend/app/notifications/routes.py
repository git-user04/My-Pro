from flask import Blueprint, g, jsonify, request

from ..auth.decorators import login_required
from ..utils.errors import ApiError
from ..utils.validators import json_body
from . import service

bp = Blueprint("notifications", __name__, url_prefix="/api/me/notifications")


@bp.get("")
@login_required
def list_notifications():
    try:
        limit = max(1, min(int(request.args.get("limit", 30)), 100))
    except ValueError:
        raise ApiError("validation_error", "limit must be a number.")
    items, unread = service.list_for(g.user.id, limit, request.args.get("unread") == "1")
    return jsonify({"notifications": items, "unread_count": unread})


@bp.post("/read")
@login_required
def read():
    data = json_body()
    ids = data.get("ids")
    if ids is not None and (not isinstance(ids, list) or not all(isinstance(i, int) for i in ids)):
        raise ApiError("validation_error", "ids must be a list of numbers.")
    service.mark_read(g.user.id, None if data.get("all") is True else (ids or []))
    return jsonify({"message": "Marked as read."})
