"""Service fixtures."""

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


def ssh_dir(request, name):
    """Cached SSH directory with its own key, to mount as /root/.ssh."""
    ssh = request.config.cache.mkdir("tararchive") / name
    if not ssh.exists():
        ssh.mkdir()
        run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", ssh / "id_ed25519"], check=True)  # noqa: S603, S607
    return ssh


@pytest.fixture(scope="session")
def source_ssh(request):
    """SSH directory of a project that backs up to the borg-server."""
    return ssh_dir(request, "ssh")


@pytest.fixture(scope="session")
def host_ssh(request):
    """SSH directory of the host's borgmatic."""
    return ssh_dir(request, "host-ssh")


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
def authorized_keys(source_ssh, host_ssh, request):
    """Authorized keys of the borg-server, allowing the source and the host only their own repositories."""
    path = request.config.cache.mkdir("tararchive") / "authorized_keys"
    source_key = (source_ssh / "id_ed25519.pub").read_text()
    host_key = (host_ssh / "id_ed25519.pub").read_text()
    path.write_text(
        f'restrict,command="borg serve --append-only --restrict-to-path /repositories/source" {source_key}'
        f'restrict,command="borg serve --append-only --restrict-to-path /repositories/host --restrict-to-path /repositories/host-offsite" {host_key}'
    )
    return path


@pytest.fixture(scope="session")
def env_vars(authorized_keys, host_ssh, host_root):
    """Environment variables for the services."""
    return {
        "AUTHORIZED_KEYS": str(authorized_keys),
        # A host port of its own, so the tests don't clash with a deployed borg-server.
        "BORG_SERVER_PORT": "12222",
        "BORG_PASSPHRASE": "test",
        "BORGMATIC_SSH": str(host_ssh),
        "HOST_ROOT": str(host_root),
        "BACKUP_REPOSITORY": "ssh://root@borg-server:2222/repositories/host",
        "BACKUP_REPOSITORY_OFFSITE": "ssh://root@borg-server:2222/repositories/host-offsite",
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


@pytest.fixture(scope="session")
def borgmatic_service(compose_server, borg_server_service, host_ssh):
    """Borgmatic service fixture, trusting the borg-server, after borgmatic-init created its repositories."""
    keyscan = (
        docker.run(borg_server_service.inspect["Config"]["Image"])
        .with_remove()
        .with_optionals("--network", borg_server_service.network, "--entrypoint", "ssh-keyscan")
        .with_command("-p", "2222", "borg-server")
        .execute(capture_output=True, text=True)
    )
    (host_ssh / "known_hosts").write_text(keyscan.stdout)
    server = compose_server("crond: crond")
    server.compose(docker).run("borgmatic-init").with_remove().execute()
    with server.run("borgmatic") as service:
        yield service
