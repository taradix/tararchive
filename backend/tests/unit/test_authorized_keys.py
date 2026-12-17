"""Unit tests for the hosts' authorized_keys."""


def test_authorized_keys_are_restricted_to_their_host(request):
    """Each key should only run borg serve, append-only, on its host's repositories."""
    paths = (request.config.rootpath.parent / "config").glob("*/authorized_keys")
    lines = [line for path in paths for line in path.read_text().splitlines() if line]

    unrestricted = [
        line
        for line in lines
        if not line.startswith(
            f'restrict,command="borg serve --append-only --restrict-to-path /repositories/{line.split()[-1]}" '
        )
    ]

    assert lines
    assert not unrestricted
