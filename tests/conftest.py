import os
import tempfile

# Point the app at a throwaway SQLite file and force simulation BEFORE backend.config is imported.
_tmpdir = tempfile.mkdtemp(prefix="polyarb-test-")
os.environ["DATABASE_URL"] = f"sqlite:///{_tmpdir}/test.db"
os.environ["SIMULATION"] = "true"
os.environ.pop("TELEGRAM_BOT_TOKEN", None)
