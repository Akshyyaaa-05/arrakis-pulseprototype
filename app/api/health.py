"""Health check endpoint for verifying the Flask app and SQLite connection."""

from datetime import datetime, timezone
import sqlite3
from flask import Blueprint, current_app, jsonify

from app.database import check_db_connection

health_bp = Blueprint("health", __name__, url_prefix="/api")


@health_bp.get("/health")
def health_check():
    """Return service status and SQLite connectivity information."""
    timestamp = datetime.now(timezone.utc).isoformat()
    service_name = current_app.config["APP_NAME"]

    try:
        db_ok = check_db_connection()
    except sqlite3.Error:
        current_app.logger.exception("Database health check failed.")
        return (
            jsonify(
                {
                    "status": "error",
                    "service": service_name,
                    "database": "unavailable",
                    "error": "Database connectivity check failed.",
                    "timestamp": timestamp,
                }
            ),
            503,
        )

    if not db_ok:
        return (
            jsonify(
                {
                    "status": "error",
                    "service": service_name,
                    "database": "unavailable",
                    "error": "Database returned an unexpected response.",
                    "timestamp": timestamp,
                }
            ),
            503,
        )

    return (
        jsonify(
            {
                "status": "ok",
                "service": service_name,
                "database": "connected",
                "timestamp": timestamp,
            }
        ),
        200,
    )
