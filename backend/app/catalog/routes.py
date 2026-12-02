from flask import Blueprint, g, jsonify, request

from ..auth.decorators import login_required, verified_required
from ..extensions import limiter
from ..utils.errors import ApiError
from ..utils.validators import json_body, normalize_isbn
from . import openlibrary, services

bp = Blueprint("catalog", __name__, url_prefix="/api")


def _limit(default=20, maximum=50):
    try:
        n = int(request.args.get("limit", default))
    except ValueError:
        raise ApiError("validation_error", "limit must be a number.")
    return max(1, min(n, maximum))


def _q():
    return (request.args.get("q") or "").strip()[:100]


def _uid():
    return g.user.id if g.user else None


# ---- institutions
@bp.get("/institutions")
def institutions():
    return jsonify({"institutions": services.search_institutions(_q(), _limit())})


@bp.post("/institutions")
@verified_required
@limiter.limit("30 per hour")
def add_institution():
    inst, created = services.create_institution(json_body(), g.user.id)
    return jsonify({"institution": inst, "created": created}), 201 if created else 200


# ---- courses
@bp.get("/courses")
def courses():
    iid = request.args.get("institution_id", type=int)
    return jsonify({"courses": services.search_courses(_q(), iid, _limit())})


@bp.post("/courses")
@verified_required
@limiter.limit("30 per hour")
def add_course():
    course, created = services.create_course(json_body(), g.user.id)
    return jsonify({"course": course, "created": created}), 201 if created else 200


@bp.get("/courses/<int:course_id>")
def course_detail(course_id):
    course = services.get_course(course_id)
    course["in_my_courses"] = False
    if g.user:
        from ..utils.db import one
        course["in_my_courses"] = bool(one("SELECT id FROM user_courses WHERE user_id = :u AND course_id = :c LIMIT 1",
                                           u=g.user.id, c=course_id))
    return jsonify({"course": course})


# ---- course book lists
@bp.get("/courses/<int:course_id>/books")
def course_books(course_id):
    return jsonify(services.list_course_books(course_id, _uid()))


@bp.post("/courses/<int:course_id>/books")
@verified_required
@limiter.limit("60 per hour")
def add_course_book(course_id):
    cb_id = services.add_course_book(course_id, json_body(), g.user)
    return jsonify({"course_book_id": cb_id, "message": "Added. Classmates can now confirm it."}), 201


@bp.post("/course-books/<int:cb_id>/confirm")
@verified_required
@limiter.limit("120 per hour")
def confirm(cb_id):
    return jsonify(services.confirm_course_book(cb_id, g.user))


@bp.post("/course-books/<int:cb_id>/flag")
@verified_required
@limiter.limit("20 per hour")
def flag(cb_id):
    services.flag_course_book(cb_id, g.user, json_body().get("reason"))
    return jsonify({"message": "Thanks. An admin will review this entry."}), 201


# ---- books
@bp.get("/books")
def books():
    return jsonify({"books": services.search_books(_q(), _limit())})


@bp.get("/books/lookup")
@login_required
@limiter.limit("30 per minute")
def lookup():
    isbn = normalize_isbn(request.args.get("isbn", ""))
    local = services.one_book_by_isbn(isbn)
    if local:
        return jsonify({"found": True, "source": "textswap", "book": local, "service_available": True})
    data, available = openlibrary.lookup(isbn)
    return jsonify({"found": data is not None, "source": "openlibrary", "book": data, "service_available": available,
                    "isbn": isbn})


@bp.get("/books/<int:book_id>")
def book_detail(book_id):
    return jsonify({"book": services.get_book(book_id)})


@bp.post("/books")
@verified_required
@limiter.limit("60 per hour")
def add_book():
    book, created = services.create_book(json_body(), g.user.id)
    return jsonify({"book": book, "created": created}), 201 if created else 200


# ---- My Courses
@bp.get("/me/courses")
@login_required
def my_courses():
    return jsonify({"courses": services.list_user_courses(g.user.id)})


@bp.post("/me/courses")
@login_required
def add_my_course():
    new_id = services.add_user_course(g.user.id, json_body())
    return jsonify({"id": new_id, "message": "Added to your courses."}), 201


@bp.delete("/me/courses/<int:uc_id>")
@login_required
def remove_my_course(uc_id):
    services.remove_user_course(g.user.id, uc_id)
    return jsonify({"message": "Removed."})
