"""Serve the replacement listening frontend and bounded local summaries."""

from pathlib import Path
from collections.abc import Callable
from threading import Lock

from flask import Flask, abort, jsonify, request, send_from_directory
from werkzeug.exceptions import Forbidden
from werkzeug.middleware.dispatcher import DispatcherMiddleware

from src.dashboard.experience_coverage import coverage
from src.dashboard.experience_history import history
from src.dashboard.experience_library import Library
from src.dashboard.experience_taste import taste

_ASSETS = Path(__file__).with_name("experience")
_FILES = {"index.html", "shell.js", "library.js", "history.js", "taste.js", "style.css"}


def create_experience(
    data: dict, port: int, classic_factory: Callable[[set[str]], Flask] | None = None
) -> Flask:
    """Build the offline preview without initialising Classic or artwork.

    :param data: The same local pipeline results used by Classic
    :param port: The loopback port to allow in request authorities
    :param classic_factory: Optional lazy factory for the Classic app at /classic/
    :return: Flask application with local pages and read-only summary routes
    """
    app = Flask(__name__, static_folder=None)
    allowed = {f"{host}:{port}" for host in ("127.0.0.1", "localhost")}
    if port == 80:
        allowed.update(("127.0.0.1", "localhost"))
    library = Library(data)

    @app.before_request
    def local_only():
        host = request.headers.get("Host", "").lower()
        origin = request.headers.get("Origin")
        if (
            host not in allowed
            or (origin is not None and origin.lower() != f"http://{host}")
            or request.headers.get("Sec-Fetch-Site", "same-origin")
            not in {"same-origin", "none"}
        ):
            abort(403)

    @app.after_request
    def private_response(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
        )
        return response

    @app.get("/")
    def index():
        return send_from_directory(_ASSETS, "index.html")

    if classic_factory is not None:
        classic = None
        lock = Lock()

        def classic_wsgi(environ, start_response):
            nonlocal classic
            # Validate before initialising the old app and its local services.
            with app.request_context(environ):
                try:
                    local_only()
                except Forbidden as error:
                    return error(environ, start_response)
            if classic is None:
                with lock:
                    if classic is None:
                        classic = classic_factory(allowed.copy())
            return classic(environ, start_response)

        app.wsgi_app = DispatcherMiddleware(app.wsgi_app, {"/classic": classic_wsgi})

    @app.get("/ui/<name>")
    def asset(name: str):
        if name not in _FILES:
            abort(404)
        return send_from_directory(_ASSETS, name)

    @app.get("/api/<name>")
    def summary(name: str):
        if name not in {"history", "taste", "coverage", "library", "profile"}:
            abort(404)
        params = request.args
        try:
            if name == "history":
                result = history(data, params)
            elif name == "taste":
                result = taste(data, params)
            elif name == "coverage":
                result = coverage(data, params)
            else:
                result = (library.search if name == "library" else library.profile)(
                    params
                )
        except ValueError:
            return jsonify(error="That listening selection is unavailable."), 400
        except LookupError:
            return jsonify(error="No profile was found in the loaded history."), 404
        return jsonify(result)

    return app
