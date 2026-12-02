from pathlib import Path

import pytest


@pytest.fixture
def sample_log_path() -> Path:
    return Path(__file__).parent / "fixtures" / "snapcraft-lxd-core22.log"
