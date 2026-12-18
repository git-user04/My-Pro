from flask import jsonify


class ApiError(Exception):
    """Raised anywhere in the app; rendered as {"error": {"code", "message"}}."""

    def __init__(self, code, message, status=400, extra=None):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status
        self.extra = extra or {}  # merged into the error object, e.g. {"suggestions": [...]}


def error_response(code, message, status, extra=None):
    return jsonify({"error": {"code": code, "message": message, **(extra or {})}}), status


def register_error_handlers(app):
    @app.errorhandler(ApiError)
    def _api(e):
        return error_response(e.code, e.message, e.status, e.extra)

    @app.errorhandler(404)
    def _404(_e):
        return error_response("not_found", "That page or resource does not exist.", 404)

    @app.errorhandler(405)
    def _405(_e):
        return error_response("method_not_allowed", "This method is not allowed here.", 405)

    @app.errorhandler(413)
    def _413(_e):
        return error_response("too_large", "That upload is too large. Photos can be 2 MB each.", 413)

    @app.errorhandler(429)
    def _429(_e):
        return error_response("rate_limited", "Too many attempts. Please wait a bit and try again.", 429)

    @app.errorhandler(500)
    def _500(_e):
        return error_response("server_error", "Something went wrong on our side.", 500)
