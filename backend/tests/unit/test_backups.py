"""Unit tests for the hosts' expected backups."""


def test_expected_backups_come_from_sources_with_a_key(request):
    """Each source a target expects backups from should have a key in that target's authorized_keys."""
    without_key = []
    for path in (request.config.rootpath.parent / "config").glob("*/backups"):
        keys = (path.parent / "authorized_keys").read_text().splitlines()
        sources = {line.split()[-1] for line in keys if line}
        without_key += [(path.parent.name, line) for line in path.read_text().splitlines() if line and line.split("/")[0] not in sources]

    assert not without_key
