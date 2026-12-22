# raspi-provision is a rust binary (src/, built with cargo); this makefile builds
# and tests it. end users run `raspi-provision <cmd>`, not make -- see README.md.

MISE := MISE_AUTO_INSTALL=0 mise exec --
CARGO := $(MISE) cargo
PYTHON := $(MISE) python3
BIN := target/release/raspi-provision
TEST_BIN := BIN=$(CURDIR)/$(BIN)

# `make clean-build`: cargo's target/ (cargo clean), dist/, and the scratch
# disks a test run leaves in tests/.work, which the next run makes again offline.
CLEAN_BUILD := tests/.work dist
# `make clean-intermediates`: target less the files at the top of each
# release/ dir, where $(BIN) is. the next build compiles every crate again
CLEAN_INTERMEDIATES := target
# `make clean-deps`: the debs and lists bake-depends fetches with the host's
# apt-get. the next image build downloads them again.
CLEAN_DEPS := images/.apt-cache
# `make clean-fetched`: the pinned upstream raspios image (`raspi-provision
# download`) and the sha-pinned kernel debs test-kernel-update fetches.
# images/*.img stay in every tier: they are the images built for a device.
CLEAN_FETCHED := images/raspios-lite.img.xz images/linux-base-*.deb images/linux-image-*.deb

build:
	$(CARGO) build --release --locked
.PHONY: build

build-release: build
.PHONY: build-release

# install the optimized binary onto PATH for local use.
install: build
	install -Dm755 $(BIN) $(HOME)/.local/bin/raspi-provision
.PHONY: install

# file-only version bump (no git mutations); defaults to minor (patch -> 0).
# override with LEVEL=patch|minor|major or VERSION=X.Y.Z.
LEVEL := minor
bump:
	$(PYTHON) scripts/bump.py --level "$(LEVEL)" $(if $(VERSION),--version "$(VERSION)")
.PHONY: bump

# forge-portable local release archive + SHA256SUMS into dist/.
release: build
	@set -eu; \
	ver="$$($(PYTHON) -c 'import tomllib; print(tomllib.load(open("Cargo.toml","rb"))["package"]["version"])')"; \
	target="$${TARGET:-$$($(MISE) rustc -vV | awk '/^host:/{print $$2}')}"; \
	name="raspi-provision-v$${ver}-$${target}"; \
	rm -rf "dist/$${name}" "dist/$${name}.tar.gz"; \
	mkdir -p "dist/$${name}"; \
	cp "$(BIN)" "dist/$${name}/raspi-provision"; \
	for f in LICENSE README.md; do [ -f "$$f" ] && cp "$$f" "dist/$${name}/"; done; \
	tar -C dist -czf "dist/$${name}.tar.gz" "$${name}"; \
	rm -rf "dist/$${name}"; \
	(cd dist && LC_ALL=C sha256sum raspi-provision-*.tar.gz > SHA256SUMS)
.PHONY: release

# capture deterministic dark OLED CLI hero image into docs/media/hero.png.
media: build
	mkdir -p docs/media
	env -u WAYLAND_DISPLAY -u WAYLAND_SOCKET $(MISE) vhs docs/media/hero.tape
.PHONY: media

clean-build:
	$(CARGO) clean
	rm -rf $(CLEAN_BUILD)
.PHONY: clean-build

clean-intermediates:
	for t in $(CLEAN_INTERMEDIATES); do [ ! -d $$t ] || { \
		find $$t -regextype posix-extended ! -type d ! -name CACHEDIR.TAG \
			\( -name '*.d' -o ! -regex "$$t/([^/]+/)?release/[^/]+" \) -delete && \
		find $$t -mindepth 1 -type d -empty -delete; } || exit 1; done
	find scripts tests -type d -name __pycache__ -exec rm -rf {} +
.PHONY: clean-intermediates

clean-deps:
	rm -rf $(CLEAN_DEPS)
.PHONY: clean-deps

clean: clean-build clean-deps
.PHONY: clean

clean-fetched:
	rm -f $(CLEAN_FETCHED)
.PHONY: clean-fetched

null:
	@echo "see README for instructions; end users run 'raspi-provision <cmd>'"
.PHONY: null

##########
## TEST ##
##########

# the virtual test environment builds the real image THROUGH the binary and boots
# the artifact on qemu raspi4b, fully root-free (no loop-mount, no sudo). the
# scenarios read CUSTOM_* from the environment, so e.g. `CUSTOM_HOSTNAME=foo make
# test-e2e` works. see tests/README.md.

# root-free end-to-end test: build an image and boot it, asserting provisioning.
# MODE selects the shape -- plain, persist (default), or tmpfs.
MODE := persist
test-e2e: build
	$(TEST_BIN) tests/scenarios/image-e2e.sh $(MODE)
.PHONY: test-e2e

test-usb-host: build
	$(TEST_BIN) tests/scenarios/usb-host.sh
.PHONY: test-usb-host

# multi-boot: write a change, set the reset flag, reboot, assert it reverted.
test-factory-reset: build
	$(TEST_BIN) tests/scenarios/factory-reset.sh
.PHONY: test-factory-reset

# multi-boot: commit replaced/deleted/new files on tmpfs, assert the fold kept them.
test-overlay-commit: build
	$(TEST_BIN) tests/scenarios/overlay-commit.sh
.PHONY: test-overlay-commit

# multi-boot: install a newer kernel, commit, boot it from FAT, reset to the base.
test-kernel-update: build
	$(TEST_BIN) tests/scenarios/kernel-update.sh
.PHONY: test-kernel-update

# build a project whose depends/ adds a package, boot offline, assert it is installed.
test-bake-depends: build
	$(TEST_BIN) tests/scenarios/bake-depends.sh
.PHONY: test-bake-depends

# build a project whose overlay outgrows the stock root, assert it landed whole.
test-large-overlay: build
	$(TEST_BIN) tests/scenarios/large-overlay.sh
.PHONY: test-large-overlay

# multi-boot: a directory the project lists in /etc/persist.d survives a power cut.
test-persist-paths: build
	$(TEST_BIN) tests/scenarios/persist-paths.sh
.PHONY: test-persist-paths

# device-free: fake ssh/rsync record the maintain `update` command sequence.
test-update: build
	$(TEST_BIN) $(PYTHON) tests/scenarios/maintain-update.py
.PHONY: test-update

# guestfish-only: verify --overlay/--depends layering, home merge, and hotspot overrides.
test-image-layers: build
	$(TEST_BIN) $(PYTHON) tests/scenarios/image-layers.py
.PHONY: test-image-layers

# device-free: a fake sudo lets dd write gzip and raw images to a file standing in for the card.
test-flash: build
	$(TEST_BIN) $(PYTHON) tests/scenarios/flash-image.py
.PHONY: test-flash

# device-free: a fake ssh records what `ota` hands a running device.
test-ota: build
	$(TEST_BIN) $(PYTHON) tests/scenarios/ota-image.py
.PHONY: test-ota

# multi-boot: the writer `ota` runs on the device replaces the card it booted
# from. OTA=keep (default) leaves the persist partition, OTA=wipe replaces it.
OTA := keep
test-ota-write: build
	$(TEST_BIN) tests/scenarios/ota-write.sh $(OTA)
.PHONY: test-ota-write

# device-free: static checks on .github/workflows/release.yml.
test-release:
	$(PYTHON) tests/scenarios/release-workflow.py
.PHONY: test-release

# standard pre-commit suite: release workflow + maintain update + image layers + flash + ota + overlay provisioning (persist) + usb host mode.
test: test-release test-update test-image-layers test-flash test-ota test-e2e test-usb-host
.PHONY: test

test-clean:
	rm -rf $(CLEAN_BUILD)
.PHONY: test-clean

lint:
	$(CARGO) clippy --all-targets -- -D warnings
.PHONY: lint

precommit: lint build test
.PHONY: precommit
