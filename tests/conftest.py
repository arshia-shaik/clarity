import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from streamlit import config  # noqa: E402

from clarity.data import build_database  # noqa: E402

os.environ["CLARITY_DEBUG"] = "1"  # page errors reach the tests instead of a friendly message
# Tests must never use the real keys in .streamlit/secrets.toml
config.set_option("secrets.files", [str(Path(__file__).parent / "no-secrets.toml")])


@pytest.fixture(scope="session")
def con():
    return build_database()
