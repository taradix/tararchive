FROM ghcr.io/borgmatic-collective/borgmatic:2.2.3@sha256:706e759901ffe740e374ebc5d5cc9fcb6629e63b56cc845ad88097c45e00ee1e
RUN apk upgrade --no-cache \
    && pip uninstall -y pip
COPY defaults.yaml /etc/taradix/borgmatic/
COPY repositories.sh /custom-cont-init.d/
COPY borgmatic-init /usr/local/bin/
ENV CRON_COMMAND="borgmatic-start repo-create --encryption repokey-blake2 --make-parent-dirs 2>&1; borgmatic-start --stats -v 0 2>&1"
