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
def _test_database():
    """Load the sample data once, before the first test. Every test starts from it."""
    try:
        db.connect(database="").close()
    except Exception as e:  # noqa: BLE001
        pytest.exit(f"Can't connect to MySQL with the settings in webapp/.env: {e}", returncode=1)
    db.reset_database(TEST_DB)


@pytest.fixture
def reset_db():
    """For a test that changes the data (a checkout): reload the sample data afterwards,
    so the tests after it still start from the sample data."""
    yield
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
