"""Unit tests for the hosts' authorized_keys."""

from pathlib import Path

import pytest

CONFIG = Path(__file__).parents[3] / "config"
KEYS = [line for path in sorted(CONFIG.glob("*/authorized_keys")) for line in path.read_text().splitlines() if line]


@pytest.mark.parametrize("line", KEYS)
def test_authorized_key_is_restricted_to_its_host(line):
    """Each key should only run borg serve, append-only, on its host's repositories."""
    host = line.split()[-1]

    assert line.startswith(f'restrict,command="borg serve --append-only --restrict-to-path /repos/{host}" ')
