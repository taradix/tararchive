"""Fixtures for the integration tests."""

from uuid import uuid4

import pytest


@pytest.fixture
def repository_path():
    """Path of a new repository allowed for the source."""
    return f"/repositories/source/{uuid4().hex}"
