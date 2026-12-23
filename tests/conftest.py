"Isolate the app factory before any test module imports the global application."

import os, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sandbox = tempfile.TemporaryDirectory(prefix="gpt-test-")
os.environ.update(
    GPT_HUB_DATA=str(Path(sandbox.name) / "data"),
    GPT_HUB_TMP=str(Path(sandbox.name) / "tmp"),
)
for key in ("GPT_HUB_WORKER", "GPT_HUB_TAILSCALE_LOGIN"):
    os.environ.pop(key, None)


def pytest_unconfigure(config):
    sandbox.cleanup()
