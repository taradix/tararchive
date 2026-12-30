TarArchive
==========

.. image:: https://github.com/taradix/tararchive/actions/workflows/test.yml/badge.svg
   :target: https://github.com/taradix/tararchive/actions/workflows/test.yml
   :alt: Test

Where the taradix projects store their backups.

Each project backs itself up with its own ``borgmatic`` service, which knows
the project's volumes and databases. tararchive only knows the projects and
the hosts. Every host runs ``borg-server``: it receives the projects' archives
from the other hosts, on port 2222, into the ``borg-server-repositories``
volume. The hosts only need Docker.

=========  ===========  ============
Host       Local copy   Offsite copy
=========  ===========  ============
bender     nibbler      morbo
nibbler    bender       morbo
morbo      bender       nibbler
=========  ===========  ============

Each project has its own repository on each target, and its own passphrase.
Borg encrypts on the source host, so the targets only hold ciphertext.

Setup
-----

In ``/srv/tararchive``:

.. code-block:: sh

   cp .env.example .env    # set AUTHORIZED_KEYS and EXPECTED_BACKUPS

A push to main deploys to morbo, nibbler and bender, one at a time. Each host has
a GitHub environment of the same name with the ``SSH_HOST``, ``SSH_USER``,
``SSH_PRIVATE_KEY`` and ``SSH_PORT`` secrets, and a deploy key for
``/usr/local/bin/deploy /srv/tararchive``.

Each host has one SSH key, which all its projects use to reach their targets.
The first two steps don't need ``borg-server`` running yet.

1. On the host, create its key in ``borgmatic/ssh/``, which is gitignored,
   without a passphrase since borgmatic runs unattended:

   .. code-block:: sh

      sudo -u deploy mkdir -p borgmatic/ssh
      sudo -u deploy ssh-keygen -t ed25519 -N '' -C <host> -f borgmatic/ssh/id_ed25519
      cat borgmatic/ssh/id_ed25519.pub

2. In this repository, add a line with that public key to
   ``config/<target>/authorized_keys``, for both of the host's targets in the
   table above:

   .. code-block::

      restrict,command="borg serve --append-only --restrict-to-path /repositories/<host>" ssh-ed25519 AAAA... <host>

   The key can only run ``borg serve --append-only`` on the host's
   repositories. So the host can add archives, but it can't delete history,
   open a shell, or reach another host's repositories. ``make test`` checks
   each of these. Each repository is still encrypted with its own project's
   passphrase.

3. Once the targets run ``borg-server``, trust their host keys, once per
   target, with the same address and port as in the repository URLs. The port
   is 2222, or for a target behind a NAT gateway, the gateway's address and the
   port it forwards to the target's 2222:

   .. code-block:: sh

      ssh-keyscan -t ed25519 -p <port> <target> | sudo -u deploy tee -a borgmatic/ssh/known_hosts

Adding a project
----------------

Add a ``<host>/<project>`` line to ``config/<target>/backups``, for both of
the host's targets, so they alert if the project's first backup never comes.

The project's ``borgmatic`` uses
``ghcr.io/taradix/borgmatic:main``, pinned by digest, which tararchive builds
from ``borgmatic`` and tags ``main`` once it's deployed on every host.
The project's ``config.yaml``, mounted at ``/etc/borgmatic``, includes the
retention and checks every backup shares, and backs up to its ``/repository``
volume:

.. code-block:: yaml

   <<: !include /etc/taradix/borgmatic/defaults.yaml

   repositories:
     - path: /repository
       label: volume

The image also backs up to each target whose repository is set, in
``BORGMATIC_REPOSITORY_LOCAL`` or ``BORGMATIC_REPOSITORY_OFFSITE``, with the
label ``local`` or ``offsite``. Its ``borgmatic-init`` creates the volume's
repository and a first archive, and its cron creates the targets' repositories
before each nightly backup.

The project's ``compose.prod.yml`` mounts the host's key,
``/srv/tararchive/borgmatic/ssh``, at ``/root/.ssh``, and its ``.env`` points
its repositories at
``ssh://root@<target>:<port>/repositories/<host>/<project>``, with the address
and port from step 3 of "Setup". Use the local target's IP address, since
containers may not resolve local host names.
The project creates its repositories with ``--make-parent-dirs``, since
``/repositories/<host>`` doesn't exist until the host's first one.

Backing up the host
-------------------

tararchive's own ``borgmatic`` backs up its host nightly at
``BORGMATIC_HOUR`` (01:00 by default) in ``TZ``, with the projects' image, to
its volume and the same targets as the host's projects. It keeps what the
projects' backups can't:

* ``/srv``, with each project's ``.env`` and other files it ignores in git, but
  not ``.bin/`` or lesjardinsdudore's ``data/``.
* The deploy user's ``~/.ssh``, so the projects' deploy keys keep working
  after a reinstall.
* ``/etc/ssh``, so the host keeps its SSH host keys.

It uses the host's key, like the projects, with its repositories at
``ssh://root@<target>:<port>/repositories/<host>/host``. The nightly backup
creates them if they're missing.

Keep a copy of ``/srv/tararchive/.env`` in a password manager. Its
``BORG_PASSPHRASE`` is the only key to the archives, and to every project's
``.env`` inside them.

To restore a reinstalled host, clone tararchive into ``/srv/tararchive``, put
its ``.env`` back, and create a temporary key as in step 1 of "Setup". Add its
line next to the old one in the targets' ``authorized_keys``: append-only keys
can still read. Once that's deployed, trust the targets as in step 3, and
extract the latest archive into the host:

.. code-block:: sh

   docker compose run --rm -v /:/restore borgmatic \
     borgmatic extract --repository local --archive latest --destination /restore

The archive brings back the host's old key and ``known_hosts``, so remove the
temporary key's lines afterwards. If the host was compromised, replace the old
key's lines instead.

Monitoring
----------

``borg-exporter`` serves Prometheus metrics for every repository the host
receives, at ``http://tararchive-borg-exporter:9996/metrics`` on tararchive's
network:

* ``borg_last_backup_timestamp{source,project}``: the repository's last
  commit, from its ``transactions`` log.
* ``borg_repository_size_bytes{source,project}``: the size of its data.
* ``borg_expected_backup{source,project}``: 1 for each ``<source>/<project>``
  line of ``EXPECTED_BACKUPS``, like ``config/<target>/backups``.

It only reads the repositories' files, without their passphrases or locks, so
new projects show up on their first backup. ``BackupMissing`` alerts when a
repository hasn't changed for 26h, and ``BackupNeverReceived`` when an expected
one hasn't existed for 26h.

``prometheus`` scrapes it, with the ``cluster="tararchive"`` label, for a
Prometheus on the same host to federate at ``http://tararchive-prometheus:9090``
on tararchive's network. Its port isn't published.

Pruning
-------

With append-only keys, ``prune`` and ``delete`` only mark archives as deleted;
the data stays, and borg can roll the change back. Once a month, on each
target, check each archive list, then free the space:

.. code-block:: sh

   docker compose exec borg-server borg list /repositories/<host>/<project>      # asks for the project's passphrase
   docker compose exec borg-server borg compact /repositories/<host>/<project>
