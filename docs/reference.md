# raspi-provision reference

detailed configuration keys, network defaults, persist-partition rules, and
project layering behavior for `raspi-provision`. for architecture and boot
internals, see [DESIGN.md](../DESIGN.md).

## customize.env

create a `customize.env` (gitignored) in your project directory, or pass `-C DIR`
(for example `raspi-provision -C ./my-appliance image`). all keys are optional
and can also be set in the process environment:

```sh
CUSTOM_HOSTNAME=myhost            # default: empusa
CUSTOM_USERNAME=myuser            # default: empusa
CUSTOM_PASSWORD=mypassword        # default: empusa05; >= 8 bytes, or empty for ssh-key-only
HOTSPOT_SSID=myhost-ap            # optional; defaults to CUSTOM_HOSTNAME
HOTSPOT_PSK=mywifipassword        # optional; defaults to CUSTOM_PASSWORD (required if empty)
HOTSPOT_ADDRESS=192.0.2.1/24      # optional; defaults to 10.55.2.1/24
OVERLAY=tmpfs                     # persist | tmpfs; unset builds a plain writable image
BAKE_DEPENDS=1                    # 1 installs depends/ offline via qemu; 0 leaves them to update
PERSIST_SIZE_MIB=128              # minimum persist partition size before first-boot grow
PERSIST_ALIGN_MIB=1024            # alignment boundary for persist partition start
MOUNT_DEVICE=/dev/sdb             # sdcard device for flash (default /dev/sda -- destructive)
ADDRESS=10.55.0.1                 # running device address for maintain commands
OTA_WAIT_SECONDS=60               # seconds ota waits for ssh before aborting
CMDLINE_EXTRA=psi=1               # extra kernel cmdline tokens, space-separated, unquoted
IMAGE_RASPIOS_SOURCE=...          # optional override for upstream raspios image URL
```

WARNING: if `MOUNT_DEVICE` points to the wrong block device, `raspi-provision flash`
will overwrite data on that device.

## shared networks

each built-in NetworkManager shared connection uses its own subnet so all three
can coexist:

- `shared-rndis`:    `10.55.0.1/24` (USB-C gadget, default first-boot path)
- `shared-ethernet`: `10.55.1.1/24`
- `shared-hotspot`:  `10.55.2.1/24` (default SSID/PSK matches hostname/password)

select an address for maintain commands with `ADDRESS` (for example
`ADDRESS=10.55.1.1 raspi-provision ssh`).

activate the shared WiFi hotspot with `raspi-provision network hotspot`.
connecting to a client WiFi network deactivates the shared hotspot and (when
autoconnect is enabled) can prevent it from starting on boot.

## images, flashing, and OTA

`raspi-provision image` writes `images/<hostname>.img.gz` by default, and
`flash` / `ota` decompress on the fly. pass an explicit relative path to either
command to keep multiple images side by side (paths without `.gz` write/read a
raw sparse image).

both `flash` and `ota` preserve an existing `persist` partition by default:
`/home`, SSH host keys, `machine-id`, saved NetworkManager connections, and
paths listed in `/etc/persist.d/` carry over across image upgrades, while
overlay changes recorded against the old root are dropped on first boot. pass
`--wipe` to replace the entire card and start over.

keeping `persist` requires the card's `persist` partition to start at the exact
sector where the new image places its own (aligned to `PERSIST_ALIGN_MIB`);
otherwise `flash` and `ota` report the mismatch and write the whole card.

after any whole-card write (new card or `--wipe`), saved `known_hosts` entries
for `ADDRESS`, `<hostname>`, `<hostname>.local`, and the three shared addresses
are cleared via `ssh-keygen -R`, and commands connect with
`StrictHostKeyChecking=accept-new`. unexpected host key changes at any other
time are still refused.

`ota` waits up to `OTA_WAIT_SECONDS` for SSH on `ADDRESS`, streams the gzipped
image to the device while it runs from RAM, writes the card, and restarts it. a
broken stream fails before restart so the device stays reachable for retry;
power loss mid-write requires flashing the card in a reader.

## resilience and factory reset

write reduction (volatile journald, `noatime`, no swap/zram, masked apt/man-db
timers) is enabled on every image. set `OVERLAY` in `customize.env` for a
read-only root behind overlayfs:

- `OVERLAY=persist`: all writes persist across reboots; `persist` grows online
  on first boot to fill the card.
- `OVERLAY=tmpfs`: every reboot returns to a clean slate while identity and
  `/etc/persist.d/*` paths persist. run `raspi-provision overlay-commit` to
  commit live changes to `persist` and reboot into them.

on overlay images, the FAT boot partition mounts at `/boot/bootfs` and
`/boot/firmware` is the root's managed copy. kernel and firmware upgrades sync
to FAT only once durable (immediately on `persist`, after `overlay-commit` on
`tmpfs`), and a factory reset restores the image's original kernel.

trigger a headless factory reset in any of three ways:

- run `raspi-provision factory-reset` over SSH
- create a file named `factory-reset` on the FAT boot partition from any host
- hold a reset button (GPIO `21` to ground by default) during boot after
  enabling `systemctl enable factory-reset-button` (override pin with
  `RESET_GPIO_LINE`)

## project layering

`raspi-provision` embeds the base framework tree inside the binary, so a
project directory only holds its own deltas:

- `overlay/`: runtime paths layered on top of the base (last-writer-wins).
  files under `overlay/boot/firmware/` land on the FAT partition; everything
  else lands on ext4 root (the root grows automatically to fit).
- `depends/`: package lists (one package per line, `#` comments) installed
  offline during `image` (cached under `images/.apt-cache`) and updated by
  `update`. add custom apt sources under `overlay/etc/apt/sources.list.d/`.
- pass repeatable `--overlay DIR` and `--depends DIR` flags to `image` and
  `update` to layer externally staged trees on top.
