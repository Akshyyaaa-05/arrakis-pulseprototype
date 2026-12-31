"""Smoke tests for Milestone 1: foundation routes and SQLite connectivity."""

from pathlib import Path
import pytest

from app import create_app
from app.database import check_db_connection
from config import Config


@pytest.fixture()
def app(tmp_path: Path):
    """Create a fresh Flask app wired to an isolated temporary SQLite database."""
    test_db_path = tmp_path / "test_arrakis_pulse.db"
    application = create_app(
        "testing",
        config_overrides={"DATABASE_PATH": str(test_db_path)},
    )
    yield application


@pytest.fixture()
def client(app):
    """Return a Flask test client for sending HTTP requests without a live server."""
    return app.test_client()


def test_index_returns_200(client):
    response = client.get("/")

    assert response.status_code == 200
    assert b"Arrakis Pulse" in response.data


def test_health_returns_200_and_expected_json(client):
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.is_json

    payload = response.get_json()
    assert payload["status"] == "ok"
    assert payload["service"] == "Arrakis Pulse"
    assert payload["database"] == "connected"
    assert isinstance(payload["timestamp"], str)
    assert payload["timestamp"]


def test_database_connection_works_with_separate_test_db(app):
    assert app.config["DATABASE_PATH"] != Config.DATABASE_PATH
    assert Path(app.config["DATABASE_PATH"]).exists()

    with app.app_context():
        assert check_db_connection() is True
