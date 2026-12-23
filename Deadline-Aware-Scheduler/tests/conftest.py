import os
import secrets
import sys
import tempfile
from pathlib import Path

# make the project root importable (scheduler_core, sim, live)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# The auth tests import the web app: give it a throwaway database and secret.
_tmp = tempfile.mkdtemp(prefix="ds-test-")
os.environ.setdefault("SECRET_KEY", secrets.token_urlsafe(48))
os.environ["DB_PATH"] = os.path.join(_tmp, "test.db")
os.environ.setdefault("REDIS_PORT", "6390")   # nothing listens here: Redis calls fail fast in unit tests
