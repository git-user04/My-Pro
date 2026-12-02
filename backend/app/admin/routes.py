from flask import Blueprint, g, jsonify

from ..auth.decorators import admin_required
from ..catalog import merge as merge_tools
from ..utils.validators import json_body

bp = Blueprint("admin", __name__, url_prefix="/api/admin")


@bp.post("/merge")
@admin_required
def merge():
    d = json_body()
    merge_tools.merge(d.get("type"), d.get("source_id"), d.get("target_id"), g.user.id)
    return jsonify({"message": "Merged.", "target_id": d["target_id"]})
