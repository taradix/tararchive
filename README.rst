TarArchive
==========

.. image:: https://github.com/taradix/tararchive/actions/workflows/test.yml/badge.svg
   :target: https://github.com/taradix/tararchive/actions/workflows/test.yml
   :alt: Test

Where the taradix projects store their backups.

Each project backs itself up with its own ``borgmatic`` service, which knows
the project's volumes and databases. tararchive only knows the projects and
the hosts. Every host runs ``borg-server``: it receives the projects' archives
from the other hosts, on port 2222, into the ``repos`` volume. The hosts only
need Docker.

=========  ===========  ============
Projects   Local copy   Offsite copy
=========  ===========  ============
bender     nibbler      mx
nibbler    bender       mx
=========  ===========  ============

Each project has its own repository on each target, and its own passphrase.
Borg encrypts on the source host, so the targets only hold ciphertext.

Adding a project
----------------

The first two steps don't need ``borg-server`` running yet.

1. On the project's host, create its key, without a passphrase since
   borgmatic runs unattended. Projects keep it in ``borgmatic/ssh/``, which
   they gitignore:

   .. code-block:: sh

      cd /srv/<project>
      sudo -u deploy mkdir -p borgmatic/ssh
      sudo -u deploy ssh-keygen -t ed25519 -N '' -C <project>@<host> -f borgmatic/ssh/id_ed25519
      cat borgmatic/ssh/id_ed25519.pub

2. In this repository, add a line with that public key to
   ``config/<target>/authorized_keys``, for both of its targets in the table
   above:

   .. code-block::

      restrict,command="borg serve --append-only --restrict-to-path /repos/<project>" ssh-ed25519 AAAA... <project>@<host>

   The key can only run ``borg serve --append-only`` on that project's
   repository. So the project can add archives, but it can't delete history,
   open a shell, or reach another project's repository. ``make test`` checks
   each of these.

3. Once the targets run ``borg-server``, trust their host keys on the project's
   host, with the same names as in the repository URLs:

   .. code-block:: sh

      ssh-keyscan -p 2222 <local target> <offsite target> | sudo -u deploy tee borgmatic/ssh/known_hosts

4. Point the project's repositories at
   ``ssh://root@<target>:2222/repos/<project>``, in its ``.env``. Use the local
   target's IP address, since containers may not resolve local host names.

Setting up a host
-----------------

In ``/srv/tararchive``:

.. code-block:: sh

   cp .env.example .env    # set AUTHORIZED_KEYS

A push to main deploys to mx, nibbler and bender, one at a time. Each host has
a GitHub environment of the same name with the ``SSH_HOST``, ``SSH_USER``,
``SSH_PRIVATE_KEY`` and ``SSH_PORT`` secrets, and a deploy key for
``/usr/local/bin/deploy /srv/tararchive``.

Pruning
-------

With append-only keys, ``prune`` and ``delete`` only mark archives as deleted;
the data stays, and borg can roll the change back. Once a month, on each
target, check each archive list, then free the space:

.. code-block:: sh

   docker compose exec borg-server borg list /repos/<project>      # asks for the project's passphrase
   docker compose exec borg-server borg compact /repos/<project>
