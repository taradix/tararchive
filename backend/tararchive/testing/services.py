"""Service fixtures."""

from functools import partial
from subprocess import run

import pytest
from pytest_xdocker.compose import ComposeServer, PullPolicy


@pytest.fixture(scope="session")
def source_ssh(request):
    """SSH directory of a source, with its key, to mount as /root/.ssh."""
    ssh = request.config.cache.mkdir("tararchive") / "ssh"
    if not ssh.exists():
        ssh.mkdir()
        run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", ssh / "id_ed25519"], check=True)  # noqa: S603, S607
    return ssh


@pytest.fixture(scope="session")
def authorized_keys(source_ssh, request):
    """Authorized keys of the borg-server, allowing the source only its own repositories."""
    path = request.config.rootpath.parent / "config" / "test" / "authorized_keys"
    path.parent.mkdir(exist_ok=True)
    key = (source_ssh / "id_ed25519.pub").read_text()
    path.write_text(f'restrict,command="borg serve --append-only --restrict-to-path /repos/source" {key}')
    return path


@pytest.fixture(scope="session")
def env_vars():
    """Environment variables for the services."""
    return {
        "BACKUP_HOST": "test",
        # A host port of its own, so the tests don't clash with a deployed borg-server.
        "BORG_SERVER_PORT": "12222",
    }


@pytest.fixture(scope="session")
def env_file(env_vars, request):
    """Environment file containing `env_vars`.

    Cached for troubleshooting purposes.
    """
    env_file = request.config.cache.makedir("tararchive") / "env"
    with env_file.open("w") as f:
        for k, v in env_vars.items():
            f.write(f"{k}={v}\n")

    return env_file


@pytest.fixture(scope="session")
def compose_server(env_file, process, request):
    """Compose server in its own project, so it doesn't clash with a deployed tararchive."""
    root = request.config.rootpath.parent
    return partial(
        ComposeServer,
        project="tararchive-test",
        env_file=env_file,
        compose_files=[root / "compose.yml"],
        pull=PullPolicy.MISSING,
        process=process,
    )


@pytest.fixture(scope="session")
def borg_server_service(compose_server, authorized_keys, request):
    """Borg server service fixture, restarted when `authorized_keys` changed since it started."""
    keys = authorized_keys.read_text()
    restart = request.config.cache.get("tararchive/served-keys", None) != keys
    server = compose_server("Server listening")
    with server.run("borg-server", restart=restart or None) as service:
        request.config.cache.set("tararchive/served-keys", keys)
        yield service
