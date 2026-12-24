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

   cp .env.example .env    # set AUTHORIZED_KEYS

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

Nothing changes here. The project's ``compose.prod.yml`` mounts the host's key,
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
``BORGMATIC_HOUR`` (01:00 by default) in ``TZ``, to the same targets as the
host's projects. It keeps what the projects' backups can't:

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

Restore drill
-------------

Once a quarter, and after changing what a project backs up, restore one
project from its offsite repository, taking turns between the projects. It
proves what ``BackupMissing`` and the monthly checks don't: that the password
manager's passphrase opens the archives, that every chunk reads back, and that
the dumps load.

Run it on the project's host, which already holds the passphrases, so the
targets keep only ciphertext, and outside ``BORGMATIC_HOUR``. Never restore
into the project's own database, or extract without ``--destination``: both
overwrite production. That includes ``borgmatic restore`` of a SQLite
database, like tarameteo's, which writes back to its file.

1. Check the password manager's copy of the host's ``BORG_PASSPHRASE``. In
   ``/srv/tararchive``, in bash, paste it when ``read`` waits, then find the
   project's ``.env`` in the latest host archive:

   .. code-block:: sh

      read -rs BORG_PASSPHRASE && export BORG_PASSPHRASE
      docker compose run --rm -e BORG_PASSPHRASE borgmatic \
        borgmatic list --repository offsite --archive latest --find srv/<project>/.env
      unset BORG_PASSPHRASE

2. In ``/srv/<project>``, check the date of the latest offsite archive, then
   read back every chunk of the repository, which takes longer the larger it
   is:

   .. code-block:: sh

      docker compose exec borgmatic borgmatic list --repository offsite --last 1
      docker compose exec borgmatic borgmatic check --repository offsite --only data --force

3. Restore a Postgres project's databases into a throwaway server on its
   network, with the same major version as its ``database`` service, and as
   the ``username`` in its ``borgmatic/config.yaml``. Create each database
   first, and any other role that owns objects, like taramid's ``taramid``:

   .. code-block:: sh

      docker run -d --rm --name drill-db --network <project>_default \
        -e POSTGRES_USER=<user> -e POSTGRES_PASSWORD=drill postgres:19-alpine
      docker exec drill-db createdb -U <user> <database>
      docker compose exec borgmatic borgmatic restore --repository offsite --archive latest \
        --hostname drill-db --username <user> --password drill

   Then compare a query on recent rows, like a count or the latest date, with
   the same query on the project's database:

   .. code-block:: sh

      docker exec drill-db psql -U <user> -d <database> -c '<query>'

   For other databases, extract the dumps instead and check them by hand:

   .. code-block:: sh

      docker compose exec borgmatic borgmatic extract --repository offsite --archive latest \
        --path borgmatic --destination /tmp/drill

4. Extract a volume and compare its number of files with the live one's,
   which may have changed since the backup:

   .. code-block:: sh

      docker compose exec borgmatic borgmatic extract --repository offsite --archive latest \
        --path backup/<volume> --destination /tmp/drill
      docker compose exec borgmatic sh -c \
        'find /tmp/drill/backup/<volume> -type f | wc -l; find /backup/<volume> -type f | wc -l'

5. Clean up the decrypted copies:

   .. code-block:: sh

      docker rm -f drill-db
      docker compose exec borgmatic rm -rf /tmp/drill

6. Open an issue here, titled "Restore drill: <project>, <date>", with how
   long the check took, the queries' results, and anything that failed. Close
   it once that's fixed.

Monitoring
----------

``borg-exporter`` serves Prometheus metrics for every repository the host
receives, at ``http://tararchive-borg-exporter:9996/metrics`` on tararchive's
network:

* ``borg_last_backup_timestamp{source,project}``: the repository's last
  commit, from its ``transactions`` log.
* ``borg_repository_size_bytes{source,project}``: the size of its data.

It only reads the repositories' files, without their passphrases or locks, so
new projects show up on their first backup.

``prometheus`` scrapes it, with the ``cluster="archive"`` label, for a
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
