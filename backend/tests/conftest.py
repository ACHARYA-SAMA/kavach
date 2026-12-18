"""Every test file shares one throwaway state folder. PostgreSQL and MySQL join in when they are running."""
import os
import tempfile

os.environ.setdefault("KAVACH_BACKENDS", "sqlite,postgres,mysql")
os.environ["KAVACH_STATE_DIR"] = tempfile.mkdtemp(prefix="kavach-test-")
os.environ["KAVACH_SECRET"] = "test-secret"
os.environ["KAVACH_DEMO"] = "1"      # the suite starts in demo mode; tests that need it switch demo mode off
os.environ.setdefault("KAVACH_STATEMENT_TIMEOUT_MS", "3000")
