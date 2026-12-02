from functools import wraps

from flask import g

from ..utils.errors import ApiError


def login_required(fn):
    @wraps(fn)
    def wrapper(*a, **kw):
        if g.get("user") is None:
            raise ApiError("auth_required", "Log in to continue.", 401)
        return fn(*a, **kw)
    return wrapper


def verified_required(fn):
    """For creating listings, requests, wanted posts (FR-A3)."""
    @wraps(fn)
    @login_required
    def wrapper(*a, **kw):
        if not g.user.email_verified:
            raise ApiError("email_not_verified", "Verify your email before doing this.", 403)
        return fn(*a, **kw)
    return wrapper


def admin_required(fn):
    @wraps(fn)
    @login_required
    def wrapper(*a, **kw):
        if g.user.role != "admin":
            raise ApiError("forbidden", "Admins only.", 403)
        return fn(*a, **kw)
    return wrapper
