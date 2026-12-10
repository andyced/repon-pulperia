import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.libro import plantilla_ejemplo  # noqa: E402


@pytest.fixture(scope="session")
def pack():
    return plantilla_ejemplo()
