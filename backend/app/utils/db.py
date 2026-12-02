from sqlalchemy import text

from ..extensions import db


def rows(sql, **params):
    return [dict(r._mapping) for r in db.session.execute(text(sql), params)]


def one(sql, **params):
    r = db.session.execute(text(sql), params).first()
    return dict(r._mapping) if r else None


def run(sql, **params):
    return db.session.execute(text(sql), params)
