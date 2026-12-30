from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def today() -> date:
    """Fixed date so date validation and experience calculations are deterministic."""
    return date(2026, 12, 30)


@pytest.fixture
def resume_fixture():
    def load(name: str) -> bytes:
        return (FIXTURES / "resumes" / name).read_bytes()

    return load
