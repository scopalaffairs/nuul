import os
import subprocess
import sys

# A fresh interpreter, because main.py reads CORS_ORIGINS once at import time
# and the ambient environment (a real .env says "*") must not leak in.
_PROBE = """
from fastapi.testclient import TestClient
import main
c = TestClient(main.app)
for origin in ("https://evil.example", "http://localhost:5173"):
    print(c.get("/health", headers={"Origin": origin}).headers.get("access-control-allow-origin"))
"""


def test_default_cors_allows_only_the_local_frontend():
    env = {k: v for k, v in os.environ.items() if k != "CORS_ORIGINS"}
    out = subprocess.run(
        [sys.executable, "-c", _PROBE], env=env, capture_output=True, text=True, timeout=120, check=True
    ).stdout.split()
    assert out[-2:] == ["None", "http://localhost:5173"]
