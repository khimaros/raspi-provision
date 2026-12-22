# raspi-provision

single Linux binary that builds offline-provisioned, power-safe Raspberry Pi OS images from an unmodified upstream image and project overlays.

![raspi-provision CLI demo](docs/media/hero.png)

status: active | tags: hardware, linux, cli

provisioning headless Raspberry Pi appliances usually means booting a fresh card, wiring a keyboard or monitor, clicking through setup wizards, and repeating fragile manual steps per board. `raspi-provision` carries its base overlay inside one static binary, builds ready-to-boot images offline without `sudo`, and keeps project deltas separate so you never fork the framework.

## features

- **offline root-free image builds**: patches upstream Raspberry Pi OS via `guestfish` with no loop-mounts, `sudo`, or on-device first-boot setup
- **first-boot connectivity**: bakes SSH access plus three coexisting NetworkManager shared subnets -- `shared-rndis` (`10.55.0.1/24` over USB-C), `shared-ethernet` (`10.55.1.1/24`), and `shared-hotspot` (`10.55.2.1/24`)
- **power-loss resilience**: disables swap/zram and periodic disk timers, mounts root read-only behind overlayfs (`OVERLAY=persist` or `OVERLAY=tmpfs`), and supports headless factory reset (SSH, boot flag, or GPIO button)
- **safe upgrades and OTA**: `flash` and `ota` keep the `persist` partition (`/home`, SSH host keys, `machine-id`, saved networks, `/etc/persist.d/*`) across image upgrades unless `--wipe` is passed
- **reusable project layering**: drop runtime files in `overlay/` and package lists in `depends/` (or pass repeatable `--overlay`/`--depends` flags) to layer on top of the embedded base

## quick start

install the prebuilt static Linux binary with `reap` (or download a release archive and `SHA256SUMS` from [GitHub Releases](https://github.com/khimaros/raspi-provision/releases)):

```sh
reap install github.com/khimaros/raspi-provision
raspi-provision init my-appliance && cd my-appliance
raspi-provision download
raspi-provision image && raspi-provision flash
```

insert the card into the Raspberry Pi, connect via USB-C for power and RNDIS networking, and shell in with `raspi-provision ssh` once first-boot partition expansion finishes.

## usage

configure overrides in `customize.env` (default hostname/user `empusa`, default `OVERLAY` unset; pass `-C DIR` to run against another project directory):

```sh
raspi-provision authorize            # bake your ssh public key into ./overlay
raspi-provision image                # build images/<hostname>.img.gz (or pass a path)
raspi-provision flash                # write image to MOUNT_DEVICE (keeps persist; --wipe resets)
raspi-provision ssh                  # open ssh session (add --root for root)
raspi-provision update               # push ./overlay + install depends/ + apt full-upgrade
raspi-provision ota                  # stream image over ssh to a running device and restart
raspi-provision network hotspot      # bring up shared-hotspot (or ethernet, rndis)
raspi-provision overlay-commit       # commit tmpfs overlay changes to persist
raspi-provision factory-reset        # restore provisioned state on next boot
```

see [docs/reference.md](docs/reference.md) for all `customize.env` keys, shared network details, persist-partition rules, and `--overlay`/`--depends` layering.

## architecture

```text
raspi-provision (Rust CLI + embedded base tar)
  -> toolbox/bake-depends (host apt-get + one-off QEMU arm64 dpkg pass)
  -> toolbox/build-image  (libguestfs overlay merge + initramfs patch -> .img.gz)
  -> toolbox/write-image  (host flash or in-RAM device ota, keeping persist)
```

the Rust binary extracts its compiled-in base framework (`overlay/`, `depends/`, `toolbox/`) per run, merges the project's layers on top, and delegates image manipulation to `libguestfs` (`guestfish`) and optional QEMU arm64 package baking.

caveats:
- Linux host required; image builds shell out to `libguestfs-tools`, `xz-utils`, `curl`, plus `apt-get`, `qemu-system-aarch64` (>= 11), and `dtc` when `BAKE_DEPENDS=1` (`BAKE_DEPENDS=0` defers packages to `update`)
- `sudo` is required only for `flash` (writing the raw block device)
- first boot on a fresh card takes a few minutes while the partition grows; power loss mid-`ota` write requires reflashing the card in a reader

## development

toolchains are pinned in [.mise.toml](.mise.toml):

```sh
mise install
make            # build target/release/raspi-provision (--locked)
make lint       # cargo clippy -D warnings
make test       # release workflow + device-free + qemu e2e + usb-host tests
make test-e2e   # root-free qemu raspi4b boot test (MODE=plain|persist|tmpfs)
make precommit  # full pre-commit gate (lint + build + test)
make release    # package dist/ tar.gz + SHA256SUMS
make media      # regenerate docs/media/hero.png via vhs
make bump       # file-only version bump (default LEVEL=minor)
```

see [REQUIREMENTS.md](REQUIREMENTS.md), [DESIGN.md](DESIGN.md), [ROADMAP.md](ROADMAP.md), [CONTRIBUTING.md](CONTRIBUTING.md), and [docs/reference.md](docs/reference.md).
