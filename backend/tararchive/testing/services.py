"""Service fixtures."""

import os
from functools import partial
from subprocess import run

import pytest
from pytest_xdocker.compose import ComposeServer, PullPolicy
from pytest_xdocker.docker import docker

HOST_FILES = {
    "srv/app/.env": "SECRET=1\n",
    "srv/app/.bin/taramatic": "tool\n",
    "home/deploy/.ssh/authorized_keys": "deploy key\n",
    "etc/ssh/ssh_host_ed25519_key": "host key\n",
}


@pytest.fixture(scope="session")
def source_ssh(request):
    """SSH directory of a source host, with its key, to mount as /root/.ssh."""
    ssh = request.config.cache.mkdir("tararchive") / "ssh"
    if not ssh.exists():
        ssh.mkdir()
        run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", ssh / "id_ed25519"], check=True)  # noqa: S603, S607
    return ssh


@pytest.fixture(scope="session")
def host_root(request):
    """Fake root of a host, with the files that borgmatic backs up, and some it skips."""
    root = request.config.cache.mkdir("tararchive") / "host"
    for name, content in HOST_FILES.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
    return root


@pytest.fixture(scope="session")
def authorized_keys(source_ssh, request):
    """Authorized keys of the borg-server, allowing the source host only its own repositories."""
    path = request.config.cache.mkdir("tararchive") / "authorized_keys"
    key = (source_ssh / "id_ed25519.pub").read_text()
    path.write_text(f'restrict,command="borg serve --append-only --restrict-to-path /repositories/source" {key}')
    return path


@pytest.fixture(scope="session")
def env_vars(authorized_keys, source_ssh, host_root):
    """Environment variables for the services."""
    return {
        "AUTHORIZED_KEYS": str(authorized_keys),
        # A host port of its own, so the tests don't clash with a deployed borg-server.
        "BORG_SERVER_PORT": "12222",
        "BORG_PASSPHRASE": "test",
        "BORGMATIC_SSH": str(source_ssh),
        "HOST_ROOT": str(host_root),
        # Both on the one test borg-server, under the source host's path.
        "BORGMATIC_REPOSITORY_LOCAL": "ssh://root@borg-server:2222/repositories/source/host",
        "BORGMATIC_REPOSITORY_OFFSITE": "ssh://root@borg-server:2222/repositories/source/host-offsite",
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
    """Compose server in its own project, so it doesn't clash with a deployed tararchive.

    Built from source, or for the prebuilt images tagged IMAGE_TAG.
    """
    root = request.config.rootpath.parent
    image_tag = os.environ.get("IMAGE_TAG")
    return partial(
        ComposeServer,
        project="tararchive-test",
        env_file=env_file,
        compose_files=[root / "compose.yml"],
        build=not image_tag,
        pull=PullPolicy.MISSING,
        process=process,
    )


@pytest.fixture(scope="session")
def borg_exporter_service(compose_server):
    """Borg exporter service fixture."""
    server = compose_server("Listening on port")
    with server.run("borg-exporter") as service:
        yield service


@pytest.fixture(scope="session")
def borg_server_service(compose_server, authorized_keys, request):
    """Borg server service fixture, restarted when `authorized_keys` changed since it started."""
    keys = authorized_keys.read_text()
    restart = request.config.cache.get("tararchive/served-keys", None) != keys
    server = compose_server("Server listening")
    with server.run("borg-server", restart=restart or None) as service:
        request.config.cache.set("tararchive/served-keys", keys)
        yield service


@pytest.fixture(scope="session")
def borgmatic_service(compose_server, borg_server, source_ssh):
    """Borgmatic service fixture, trusting the borg-server, with its repositories created as the nightly backup does."""
    (source_ssh / "known_hosts").write_text(borg_server.known_hosts())
    server = compose_server("crond: crond")
    with server.run("borgmatic") as service:
        command = ["borgmatic", "repo-create", "--encryption", "repokey-blake2", "--make-parent-dirs"]
        docker.exec_(service.name).with_command(*command).execute()
        yield service


@pytest.fixture(scope="session")
def prometheus_service(compose_server, borg_exporter_service):
    """Prometheus service fixture, with the exporter it scrapes."""
    server = compose_server("Server is ready to receive web requests.")
    with server.run("prometheus") as service:
        yield service
