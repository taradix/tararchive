ENV := .env
BORGMATIC_IMAGE := $(shell sed -n "s/^ *image: *//p" compose.yml)

-include $(ENV)

.PHONY: check
check:
	@echo "==> Validating compose file..."
	@COMPOSE_FILE=compose.yml:compose.backup.yml BACKUP_HOST=bender BORG_PASSPHRASE=check docker compose config --quiet
	@COMPOSE_FILE=compose.yml BACKUP_HOST=mx docker compose config --quiet
	@echo "==> Validating borgmatic configs..."
	@docker run --rm -v $(CURDIR)/config:/config:ro --entrypoint borgmatic $(BORGMATIC_IMAGE) \
		config validate $(addprefix -c /,$(wildcard config/*/*.yaml))

# renovate: datasource=github-releases depName=taradix/taramatic
TARAMATIC_VERSION := v0.0.17
TARAMATIC := .bin/taramatic-$(TARAMATIC_VERSION)

$(TARAMATIC):
	@echo "==> Downloading taramatic $(TARAMATIC_VERSION)..."
	@mkdir -p .bin
	@rm -f .bin/taramatic-*
	@curl -sSfL https://github.com/taradix/taramatic/releases/download/$(TARAMATIC_VERSION)/taramatic_linux_$$(uname -m | sed 's/x86_64/amd64/;s/aarch64/arm64/').tar.gz | tar -xz -C .bin taramatic
	@mv .bin/taramatic $@

.PHONY: deploy
deploy: $(TARAMATIC)
	@echo "==> Pulling images..."
	@docker compose pull --quiet
	@echo "==> Recreating changed services..."
	@$(TARAMATIC) deploy --detach --remove-orphans --wait --no-build
	@echo "==> Removing unused images older than a week..."
	@docker image prune --all --force --filter "until=168h"
	@echo "==> Deployment complete!"
	@docker compose ps

.PHONY: undeploy
undeploy:
	@echo "==> Stopping services..."
	@docker compose down
	@echo "==> Services stopped"

.PHONY: clean
clean:
	@echo "==> Cleaning ignored files..."
	@git clean -Xfd -e '!.env' -e '!ssh/'

.DEFAULT_GOAL := check
