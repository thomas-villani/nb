"""Tests for nb.cli.ai module."""

from __future__ import annotations

import pytest
from click.testing import CliRunner


@pytest.fixture
def runner():
    """Create a Click CLI runner."""
    return CliRunner()
