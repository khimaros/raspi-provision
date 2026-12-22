## install

### linux (reap)

```sh
reap install github.com/khimaros/raspi-provision
```

### manual

download the archive for your architecture from the assets below, verify checksums, and extract:

```sh
sha256sum -c SHA256SUMS --ignore-missing
tar -xzf raspi-provision-<version>-<target>.tar.gz
```

## quick start

```sh
raspi-provision --version
raspi-provision init my-appliance
cd my-appliance
raspi-provision download && raspi-provision image
```
