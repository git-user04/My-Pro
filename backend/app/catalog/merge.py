"""Admin merge tools (FR-C8). Each merge runs in ONE transaction and moves everything that points at the
source row to the target row, resolving unique-key conflicts instead of failing."""
from flask import current_app

from ..extensions import db
from ..utils.audit import audit
from ..utils.db import one, rows, run
from ..utils.errors import ApiError


def _exists(table, row_id, label):
    row = one(f"SELECT * FROM {table} WHERE id = :i FOR UPDATE", i=row_id)  # table names are constants below
    if not row:
        raise ApiError("not_found", f"{label} {row_id} does not exist.", 404)
    return row


def _merge_course_book(src, tgt):
    """Both courses/books already list the same pairing: fold src into tgt."""
    run("""INSERT IGNORE INTO course_book_confirmations (course_book_id, user_id, created_at)
           SELECT :t, user_id, created_at FROM course_book_confirmations WHERE course_book_id = :s""",
        t=tgt["id"], s=src["id"])
    count = one("SELECT COUNT(*) AS n FROM course_book_confirmations WHERE course_book_id = :t", t=tgt["id"])["n"]
    statuses = {src["status"], tgt["status"]}
    status = "verified" if "verified" in statuses else "pending" if "pending" in statuses else "removed"
    if status == "pending" and count >= current_app.config["VERIFY_THRESHOLD"]:
        status = "verified"
    requirement = "required" if "required" in (src["requirement"], tgt["requirement"]) else "recommended"
    run("UPDATE course_books SET confirm_count=:n, status=:s, requirement=:r WHERE id=:t",
        n=count, s=status, r=requirement, t=tgt["id"])
    run("UPDATE reports SET target_id = :t WHERE target_type = 'course_book' AND target_id = :s", t=tgt["id"], s=src["id"])
    run("DELETE FROM course_books WHERE id = :s", s=src["id"])  # its confirmations cascade


def _merge_course_rows(src_id, tgt_id):
    for scb in rows("SELECT * FROM course_books WHERE course_id = :s", s=src_id):
        tcb = one("SELECT * FROM course_books WHERE course_id = :t AND book_id = :b", t=tgt_id, b=scb["book_id"])
        if tcb:
            _merge_course_book(scb, tcb)
        else:
            run("UPDATE course_books SET course_id = :t WHERE id = :i", t=tgt_id, i=scb["id"])
    run("UPDATE IGNORE user_courses SET course_id = :t WHERE course_id = :s", t=tgt_id, s=src_id)
    run("DELETE FROM user_courses WHERE course_id = :s", s=src_id)  # duplicates left behind by IGNORE
    run("UPDATE listings SET course_id = :t WHERE course_id = :s", t=tgt_id, s=src_id)
    run("UPDATE wanted_posts SET course_id = :t WHERE course_id = :s", t=tgt_id, s=src_id)
    run("DELETE FROM courses WHERE id = :s", s=src_id)


def merge(kind, source_id, target_id, actor_id):
    if kind not in ("institution", "course", "book"):
        raise ApiError("validation_error", "type must be institution, course or book.")
    if not isinstance(source_id, int) or not isinstance(target_id, int) or source_id == target_id:
        raise ApiError("validation_error", "Choose two different records to merge.")
    try:
        if kind == "book":
            src, tgt = _exists("books", source_id, "Book"), _exists("books", target_id, "Book")
            for scb in rows("SELECT * FROM course_books WHERE book_id = :s", s=source_id):
                tcb = one("SELECT * FROM course_books WHERE course_id = :c AND book_id = :t", c=scb["course_id"], t=target_id)
                if tcb:
                    _merge_course_book(scb, tcb)
                else:
                    run("UPDATE course_books SET book_id = :t WHERE id = :i", t=target_id, i=scb["id"])
            run("UPDATE listings SET book_id = :t WHERE book_id = :s", t=target_id, s=source_id)
            run("UPDATE wanted_posts SET book_id = :t WHERE book_id = :s", t=target_id, s=source_id)
            run("DELETE FROM books WHERE id = :s", s=source_id)
            if src["isbn13"] and not tgt["isbn13"]:
                run("UPDATE books SET isbn13 = :i WHERE id = :t", i=src["isbn13"], t=target_id)
        elif kind == "course":
            src, tgt = _exists("courses", source_id, "Course"), _exists("courses", target_id, "Course")
            if src["institution_id"] != tgt["institution_id"]:
                raise ApiError("validation_error", "Courses can only be merged within one institution. Merge the institutions first.")
            _merge_course_rows(source_id, target_id)
        else:
            _exists("institutions", source_id, "Institution")
            _exists("institutions", target_id, "Institution")
            for course in rows("SELECT id, course_code FROM courses WHERE institution_id = :s", s=source_id):
                twin = one("SELECT id FROM courses WHERE institution_id = :t AND course_code = :c", t=target_id, c=course["course_code"])
                if twin:
                    _merge_course_rows(course["id"], twin["id"])
                else:
                    run("UPDATE courses SET institution_id = :t WHERE id = :c", t=target_id, c=course["id"])
            run("DELETE FROM institutions WHERE id = :s", s=source_id)
        audit(actor_id, f"merge_{kind}", kind, target_id)
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise
