TarArchive
==========

.. image:: https://github.com/taradix/tararchive/actions/workflows/test.yml/badge.svg
   :target: https://github.com/taradix/tararchive/actions/workflows/test.yml
   :alt: Test

Backups of the taradix hosts, with `borgmatic <https://torsion.org/borgmatic/>`_.
The hosts only need Docker.

Each host runs up to two services:

- ``borg-server`` receives the other hosts' backups, on port 2222, into the
  ``repos`` volume. Every host runs it.
- ``borgmatic`` backs up the stacks in ``config/<host>/``, one file per stack,
  every night at 01:00. Its ``init`` service creates the repositories on each
  deploy, and skips the ones that already exist. Only hosts with stacks to back
  up run these, by adding ``compose.backup.yml`` to ``COMPOSE_FILE``.

=========  ===========  ============
Host       Local copy   Offsite copy
=========  ===========  ============
bender     nibbler      mx
nibbler    bender       mx
=========  ===========  ============

Borg encrypts on the source host, so the targets only hold ciphertext. Each
source host's key, in the target's ``config/<host>/authorized_keys``, can only
run ``borg serve --append-only`` on its own repository. So a source can add
archives but can't delete history, open a shell, or reach another host's
repository.

What a stack's file backs up
----------------------------

- **Files:** its ``.env`` and any other gitignored files in ``/srv/<stack>``,
  and its Docker volumes, at ``/volumes/<project>_<volume>/_data``.
  ``source_directories_must_exist`` fails the backup if one is missing.
- **Databases:** a ``before`` command dumps each database with ``docker exec``
  into ``/staging/<stack>``. It uses the client and the password of the stack's
  own container, so no stack secret is copied here.
- **Freshness:** when the backup succeeds, it writes
  ``backup_last_success_timestamp_seconds{stack="<stack>"}`` to
  ``/var/lib/node_exporter/tararchive-<stack>.prom``, for node-exporter's
  textfile collector.

Setting up a host
-----------------

On the host, in ``/srv/tararchive``:

.. code-block:: sh

   cp .env.example .env    # set BACKUP_HOST; mx also drops COMPOSE_FILE

On a host that backs up its stacks, also set ``BORG_PASSPHRASE``, then create
its key and trust its targets once their ``borg-server`` runs:

.. code-block:: sh

   mkdir -m 700 ssh
   ssh-keygen -t ed25519 -N '' -C tararchive-<host> -f ssh/id_ed25519
   ssh-keyscan -p 2222 <each target> > ssh/known_hosts

Then add the key to each target's ``config/<target>/authorized_keys``:

.. code-block::

   restrict,command="borg serve --append-only --restrict-to-path /repos/<host>" ssh-ed25519 AAAA... tararchive-<host>

Deploying
---------

A push to main deploys to mx, nibbler and bender in that order, so the
targets are up before bender's ``init`` runs. Each host has a GitHub
environment of the same name with the ``SSH_HOST``, ``SSH_USER``,
``SSH_PRIVATE_KEY`` and ``SSH_PORT`` secrets, and a deploy key for
``/usr/local/bin/deploy /srv/tararchive``.

After the first deploy, export the repository keys and keep them offline with
the passphrase:

.. code-block:: sh

   docker compose exec borgmatic sh -c 'for r in <each repository path>; do borg key export "$r"; done'

Running and checking
--------------------

.. code-block:: sh

   docker compose exec borgmatic borgmatic --verbosity 1 --list --stats   # a backup now
   docker compose exec borgmatic borgmatic repo-list                     # the archives

Pruning
-------

With append-only keys, ``prune`` and ``delete`` only mark archives as deleted;
the data stays, and borg can roll the change back. Once a month, on each
target, check the archive list, then free the space:

.. code-block:: sh

   docker compose exec borg-server borg list /repos/<source>      # asks for the source's passphrase
   docker compose exec borg-server borg compact /repos/<source>

Restoring a stack
-----------------

Restore into a scratch project, ``restore-<stack>``, then start it and check it
works before touching production:

.. code-block:: sh

   docker compose run --rm --entrypoint borgmatic -v /tmp/restore:/restore borgmatic \
       extract --repository nibbler --archive latest --destination /restore

The archive holds the paths as the container saw them: ``volumes/<volume>/_data``,
``srv/<stack>/...`` and ``staging/<stack>/``. Copy the volumes into the scratch
project's volumes, then load the dumps:

.. code-block:: sh

   docker exec -i restore-taramail-mysql-1 sh -c 'MYSQL_PWD="$MARIADB_ROOT_PASSWORD" exec mariadb -uroot' \
       < /tmp/restore/staging/taramail/mysql.sql

If the source host is gone, set up a new one with the same ``BACKUP_HOST`` and
``BORG_PASSPHRASE``, then restore from there.

Adding a stack
--------------

Copy ``config/bender/taramail.yaml`` to ``config/<host>/<stack>.yaml``, and
change the sources, the dump command, and the stack name in
``archive_name_format``, ``match_archives`` and the metric.
