# raspi-provision is a rust binary (src/, built with cargo); this makefile builds
# and tests it. end users run `raspi-provision <cmd>`, not make -- see README.md.

CARGO := cargo
BIN := target/release/raspi-provision

# `make clean-build`: cargo's target/ (cargo clean) and the scratch disks a
# test run leaves in tests/.work, which the next run makes again offline.
CLEAN_BUILD := tests/.work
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
	$(CARGO) build
.PHONY: build

build-release:
	$(CARGO) build --release
.PHONY: build-release

# install the optimized binary onto PATH for local use.
install: build-release
	install -Dm755 $(BIN) $(HOME)/.local/bin/raspi-provision
.PHONY: install

# file-only version bump (no git mutations); defaults to minor (patch -> 0).
# override with LEVEL=patch|minor|major or VERSION=X.Y.Z.
LEVEL := minor
bump:
	python3 scripts/bump.py --level "$(LEVEL)" $(if $(VERSION),--version "$(VERSION)")
.PHONY: bump

clean-build:
	$(CARGO) clean
	rm -rf $(CLEAN_BUILD)
.PHONY: clean-build

clean-intermediates:
	for t in $(CLEAN_INTERMEDIATES); do [ ! -d $$t ] || { \
		find $$t -regextype posix-extended ! -type d ! -name CACHEDIR.TAG \
			\( -name '*.d' -o ! -regex "$$t/([^/]+/)?release/[^/]+" \) -delete && \
		find $$t -mindepth 1 -type d -empty -delete; } || exit 1; done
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
	tests/scenarios/image-e2e.sh $(MODE)
.PHONY: test-e2e

test-usb-host: build
	tests/scenarios/usb-host.sh
.PHONY: test-usb-host

# multi-boot: write a change, set the reset flag, reboot, assert it reverted.
test-factory-reset: build
	tests/scenarios/factory-reset.sh
.PHONY: test-factory-reset

# multi-boot: commit replaced/deleted/new files on tmpfs, assert the fold kept them.
test-overlay-commit: build
	tests/scenarios/overlay-commit.sh
.PHONY: test-overlay-commit

# multi-boot: install a newer kernel, commit, boot it from FAT, reset to the base.
test-kernel-update: build
	tests/scenarios/kernel-update.sh
.PHONY: test-kernel-update

# build a project whose depends/ adds a package, boot offline, assert it is installed.
test-bake-depends: build
	tests/scenarios/bake-depends.sh
.PHONY: test-bake-depends

# build a project whose overlay outgrows the stock root, assert it landed whole.
test-large-overlay: build
	tests/scenarios/large-overlay.sh
.PHONY: test-large-overlay

# multi-boot: a directory the project lists in /etc/persist.d survives a power cut.
test-persist-paths: build
	tests/scenarios/persist-paths.sh
.PHONY: test-persist-paths

# device-free: fake ssh/rsync record the maintain `update` command sequence.
test-update: build
	python3 tests/scenarios/maintain-update.py
.PHONY: test-update

# guestfish-only: verify --overlay/--depends layering, home merge, and hotspot overrides.
test-image-layers: build
	python3 tests/scenarios/image-layers.py
.PHONY: test-image-layers

# device-free: a fake sudo lets dd write gzip and raw images to a file standing in for the card.
test-flash: build
	python3 tests/scenarios/flash-image.py
.PHONY: test-flash

# device-free: a fake ssh records what `ota` hands a running device.
test-ota: build
	python3 tests/scenarios/ota-image.py
.PHONY: test-ota

# multi-boot: the writer `ota` runs on the device replaces the card it booted
# from. OTA=keep (default) leaves the persist partition, OTA=wipe replaces it.
OTA := keep
test-ota-write: build
	tests/scenarios/ota-write.sh $(OTA)
.PHONY: test-ota-write

# device-free: static checks on .github/workflows/release.yml.
test-release:
	python3 tests/scenarios/release-workflow.py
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

precommit: lint test
.PHONY: precommit
