"""Every test file shares one throwaway state folder. PostgreSQL and MySQL join in when they are running.

The tests use the organisers' nine sample people (data/users.csv), not the real staff file, so each rule can be checked
against several people of one role."""
import os
import tempfile
from pathlib import Path

import pytest

os.environ.setdefault("KAVACH_BACKENDS", "sqlite,postgres,mysql")
os.environ["KAVACH_STATE_DIR"] = tempfile.mkdtemp(prefix="kavach-test-")
os.environ["KAVACH_SECRET"] = "test-secret-only-for-tests"
os.environ["KAVACH_USERS_CSV"] = str(Path(__file__).resolve().parents[2] / "data" / "users.csv")
os.environ.setdefault("KAVACH_STATEMENT_TIMEOUT_MS", "3000")


@pytest.fixture(autouse=True)
def whole_tables(monkeypatch):
    """Most tests are about masking, which works the same on every row, so Support reads whole tables there. The tests
    in test_hardening.py that are about assignments switch the per-customer limit back on."""
    from kavach import scope
    monkeypatch.setattr(scope, "ROLES", set())
