"""Test setup. The tests use their own database, quickmart_test, built from schema.sql and
seed.sql, so your quickmart database is never touched. They log in with the user and
password in webapp/.env; that user must be allowed to create quickmart_test.

Run from the webapp folder:   python -m pytest
"""
import os
import sys
from pathlib import Path

import pytest

WEBAPP_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WEBAPP_DIR))

TEST_DB = "quickmart_test"
os.environ["DB_NAME"] = TEST_DB          # set before db.py reads .env, so .env can't override it
os.environ["APP_TODAY"] = "2026-11-30"

import db  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _check_mysql():
    try:
        db.connect(database="").close()
    except Exception as e:  # noqa: BLE001
        pytest.exit(f"Can't connect to MySQL with the settings in webapp/.env: {e}", returncode=1)


@pytest.fixture(scope="session")
def fresh_db():
    """Load the sample data once for the read-only report tests."""
    db.reset_database(TEST_DB)


@pytest.fixture
def reset_db():
    """Reload the sample data before a test that changes it (checkout tests)."""
    db.reset_database(TEST_DB)


@pytest.fixture
def conn():
    c = db.connect()
    yield c
    c.close()


@pytest.fixture
def client():
    from app import app
    app.config["TESTING"] = True
    return app.test_client()
