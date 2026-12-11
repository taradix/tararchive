TarArchive
==========

.. image:: https://github.com/taradix/tararchive/actions/workflows/test.yml/badge.svg
   :target: https://github.com/taradix/tararchive/actions/workflows/test.yml
   :alt: Test

Backups of the taradix hosts, with `borgmatic <https://torsion.org/borgmatic/>`_.

Each host runs one borgmatic. Every night at 01:00 it backs up the stacks in
``config/<host>/``, one file per stack, to the other hosts:

=========  ===========  ============
Host       Local copy   Offsite copy
=========  ===========  ============
bender     nibbler      mx
nibbler    bender       mx
=========  ===========  ============

Borg encrypts on the source host, so the targets only hold ciphertext. Each
source host has an append-only key on each target, so it can add archives but
can't delete history.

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

Setting up a target
-------------------

On each target host, as root, for each source host:

.. code-block:: sh

   apt install borgbackup
   useradd --system --create-home --shell /bin/sh borg
   install -d -o borg -g borg -m 700 /srv/borg/<source> ~borg/.ssh

Then add one line per source host to ``~borg/.ssh/authorized_keys``, with the
public key from that host's ``ssh/id_ed25519.pub``:

.. code-block::

   restrict,command="borg serve --append-only --restrict-to-path /srv/borg/<source>" ssh-ed25519 AAAA... tararchive-<source>

Setting up a source
-------------------

On the source host, in ``/srv/tararchive``:

.. code-block:: sh

   cp .env.example .env                       # set BACKUP_HOST and BORG_PASSPHRASE
   mkdir -m 700 ssh
   ssh-keygen -t ed25519 -N '' -C tararchive-<host> -f ssh/id_ed25519
   ssh-keyscan <each target> > ssh/known_hosts
   make deploy

Create the repositories once, then export their keys and keep them offline
with the passphrase:

.. code-block:: sh

   docker compose exec borgmatic borgmatic repo-create --encryption repokey-blake2
   docker compose exec borgmatic sh -c 'for r in <each repository path>; do borg key export "$r"; done'

Running and checking
--------------------

.. code-block:: sh

   docker compose exec borgmatic borgmatic --verbosity 1 --list --stats   # a backup now
   docker compose exec borgmatic borgmatic repo-list                     # the archives

Pruning
-------

With append-only keys, ``prune`` only marks old archives as deleted. Once a
month, on each target, check the archive list, then free the space:

.. code-block:: sh

   sudo -u borg borg list /srv/borg/<source>
   sudo -u borg borg compact /srv/borg/<source>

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

Adding a stack
--------------

Copy ``config/bender/taramail.yaml`` to ``config/<host>/<stack>.yaml``, and
change the sources, the dump command, and the stack name in
``archive_name_format``, ``match_archives`` and the metric.
