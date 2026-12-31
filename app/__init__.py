"""Flask application factory for Arrakis Pulse."""

from flask import Flask, jsonify, render_template, request
from werkzeug.exceptions import HTTPException

from app import database
from app.api.extraction import extraction_bp
from app.api.health import health_bp
from app.api.scenarios import scenarios_bp
from app.api.survival import survival_bp
from app.api.terrain import terrain_bp
from app.api.threat import threat_bp
from config import CONFIG_MAP


def create_app(config_name: str = "default", config_overrides: dict | None = None) -> Flask:
    """Create and configure a Flask application instance.

    Using a factory function makes it easy to create separate app instances
    for development and automated testing (with different SQLite databases).
    """
    if config_name not in CONFIG_MAP:
        valid_names = ", ".join(sorted(CONFIG_MAP))
        raise ValueError(f"Unknown config '{config_name}'. Expected one of: {valid_names}.")

    app = Flask(__name__)
    app.config.from_object(CONFIG_MAP[config_name])

    if config_overrides:
        app.config.update(config_overrides)

    # Keep JSON key order readable in API responses.
    app.json.sort_keys = False

    # Initialize SQLite connection teardown and schema once for this app.
    database.init_app(app)

    # Register API blueprints.
    app.register_blueprint(health_bp)
    app.register_blueprint(terrain_bp)
    app.register_blueprint(threat_bp)
    app.register_blueprint(extraction_bp)
    app.register_blueprint(scenarios_bp)
    app.register_blueprint(survival_bp)

    @app.get("/")
    def index():
        """Serve the minimal Arrakis Pulse frontend shell."""
        return render_template("index.html", app_name=app.config["APP_NAME"])

    _register_error_handlers(app)
    return app


def _register_error_handlers(app: Flask) -> None:
    """Register clean error handlers that avoid exposing internal tracebacks."""

    def _error_response(message: str, status_code: int):
        if request.path.startswith("/api/"):
            return jsonify({"error": message, "status_code": status_code}), status_code
        return render_template("index.html", app_name=app.config["APP_NAME"], error_message=message), status_code

    @app.errorhandler(404)
    def handle_not_found(error: HTTPException):
        return _error_response("Resource not found.", 404)

    @app.errorhandler(405)
    def handle_method_not_allowed(error: HTTPException):
        return _error_response("Method not allowed.", 405)

    @app.errorhandler(500)
    def handle_internal_error(error):
        app.logger.exception("Unhandled internal server error.")
        return _error_response("Internal server error.", 500)
