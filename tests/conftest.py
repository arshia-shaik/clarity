import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from clarity.data import build_database  # noqa: E402


@pytest.fixture(scope="session")
def con():
    return build_database()
