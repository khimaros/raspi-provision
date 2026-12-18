#!/usr/bin/env python3
# verify `raspi-provision image` with repeatable --overlay and --depends dirs,
# preserved file modes, merged home/user + home/<custom_user> trees, and
# independent HOTSPOT_SSID / HOTSPOT_PSK overrides.

import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
BIN = os.environ.get("BIN", str(REPO / "target/debug/raspi-provision"))
SRC_IMAGE = REPO / "images/raspios-lite.img.xz"


def guestfish_inspect(img: Path, commands: list[str]) -> str:
    script = "\n".join(["run", "mount /dev/sda2 /", *commands, "umount-all"]) + "\n"
    proc = subprocess.run(
        ["guestfish", "--ro", "-a", str(img)],
        input=script,
        text=True,
        capture_output=True,
        check=True,
    )
    return proc.stdout


def main() -> None:
    if not SRC_IMAGE.is_file():
        sys.exit(f"[test] ERROR: upstream image not found: {SRC_IMAGE}")

    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        project = tmp / "project"
        (project / "overlay/etc").mkdir(parents=True)
        (project / "overlay/etc/layered.conf").write_text("from-project\n")

        ov1 = tmp / "ov1"
        (ov1 / "etc").mkdir(parents=True)
        (ov1 / "etc/layered.conf").write_text("from-ov1\n")
        (ov1 / "etc/secret.conf").write_text("topsecret\n")
        (ov1 / "etc/secret.conf").chmod(0o600)
        (ov1 / "home/customuser/.config/app").mkdir(parents=True)
        (ov1 / "home/customuser/.config/app/conf").write_text("user-cfg\n")

        ov2 = tmp / "ov2"
        (ov2 / "etc").mkdir(parents=True)
        (ov2 / "etc/layered.conf").write_text("from-ov2\n")

        dep1 = tmp / "dep1"
        dep1.mkdir()
        (dep1 / "extra").write_text("jq\n")

        out_img = tmp / "layered.img"
        env = dict(
            os.environ,
            IMAGE_RASPIOS=str(SRC_IMAGE),
            CUSTOM_HOSTNAME="testbox",
            CUSTOM_USERNAME="customuser",
            CUSTOM_PASSWORD="loginpass123",
            HOTSPOT_SSID="TESTBOX-AP",
            HOTSPOT_PSK="wifipass123",
            HOTSPOT_ADDRESS="192.168.42.1/24",
            BAKE_DEPENDS="0",
            OVERLAY="",
        )

        # missing explicit --overlay fails fast
        bad = subprocess.run(
            [BIN, "-C", str(project), "image", "--overlay", str(tmp / "missing"), str(out_img)],
            env=env,
            capture_output=True,
            text=True,
        )
        if bad.returncode == 0:
            sys.exit("[test] ERROR: expected failure for missing --overlay")

        # build image with repeatable --overlay and --depends
        subprocess.run(
            [
                BIN,
                "-C",
                str(project),
                "image",
                "--overlay",
                str(ov1),
                "--overlay",
                str(ov2),
                "--depends",
                str(dep1),
                str(out_img),
            ],
            env=env,
            check=True,
        )

        out = guestfish_inspect(
            out_img,
            [
                "echo ==LAYERED==",
                "cat /etc/layered.conf",
                "echo ==SECRET_MODE==",
                "stat /etc/secret.conf",
                "echo ==HOTSPOT==",
                "cat /etc/NetworkManager/system-connections/shared-hotspot.nmconnection",
                "echo ==HOME_USER_CFG==",
                "cat /home/customuser/.config/app/conf",
                "echo ==HOME_SSH==",
                "is-file /home/customuser/.ssh/authorized_keys",
                "echo ==HOME_STAT==",
                "stat /home/customuser/.config/app/conf",
            ],
        )

        def section(name: str) -> str:
            marker = f"=={name}==\n"
            part = out.split(marker, 1)[1]
            return part.split("\n==", 1)[0].strip()

        if section("LAYERED") != "from-ov2":
            sys.exit(f"[test] ERROR: layered.conf want 'from-ov2', got {section('LAYERED')!r}")
        if "mode: 33152" not in section("SECRET_MODE"):  # 0100600 == 33152
            sys.exit(f"[test] ERROR: secret.conf mode not 0600:\n{section('SECRET_MODE')}")
        hotspot = section("HOTSPOT")
        if (
            "ssid=TESTBOX-AP" not in hotspot
            or "psk=wifipass123" not in hotspot
            or "address1=192.168.42.1/24" not in hotspot
        ):
            sys.exit(f"[test] ERROR: hotspot SSID/PSK/address override missing:\n{hotspot}")
        if section("HOME_USER_CFG") != "user-cfg":
            sys.exit(f"[test] ERROR: customuser config missing: {section('HOME_USER_CFG')!r}")
        if section("HOME_SSH") != "true":
            sys.exit("[test] ERROR: base home/user/.ssh/authorized_keys lost when merging home/customuser")
        home_stat = section("HOME_STAT")
        if "uid: 1000" not in home_stat or "gid: 1000" not in home_stat:
            sys.exit(f"[test] ERROR: customuser file not owned by 1000:1000:\n{home_stat}")

        # free the first raw image before building the second one
        out_img.unlink()

        # empty CUSTOM_PASSWORD: require HOTSPOT_PSK and at least one ssh authorized_keys
        keyonly_img = tmp / "keyonly.img"
        no_psk_env = dict(env, CUSTOM_PASSWORD="", HOTSPOT_PSK="")
        res = subprocess.run(
            [BIN, "-C", str(project), "image", str(keyonly_img)],
            env=no_psk_env,
            capture_output=True,
            text=True,
        )
        if res.returncode == 0 or "HOTSPOT_PSK" not in res.stderr:
            sys.exit(f"[test] ERROR: expected HOTSPOT_PSK error when password+psk empty:\n{res.stderr}")

        empty_keys = tmp / "empty-keys"
        (empty_keys / "root/.ssh").mkdir(parents=True)
        (empty_keys / "root/.ssh/authorized_keys").write_text("# empty\n")
        (empty_keys / "home/user/.ssh").mkdir(parents=True)
        (empty_keys / "home/user/.ssh/authorized_keys").write_text("")
        no_key_env = dict(env, CUSTOM_PASSWORD="", HOTSPOT_PSK="wifipass123")
        res = subprocess.run(
            [BIN, "-C", str(project), "image", "--overlay", str(empty_keys), str(keyonly_img)],
            env=no_key_env,
            capture_output=True,
            text=True,
        )
        if res.returncode == 0 or "authorized_keys" not in res.stderr:
            sys.exit(f"[test] ERROR: expected authorized_keys error when password empty:\n{res.stderr}")

        (ov2 / "root/.ssh").mkdir(parents=True)
        (ov2 / "root/.ssh/authorized_keys").write_text("ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAItest test@host\n")
        subprocess.run(
            [BIN, "-C", str(project), "image", "--overlay", str(ov2), str(keyonly_img)],
            env=no_key_env,
            check=True,
        )
        ko = guestfish_inspect(
            keyonly_img,
            [
                "echo ==SHADOW==",
                "cat /etc/shadow",
                "echo ==SSHD_KEYONLY==",
                "cat /etc/ssh/sshd_config.d/90-key-only.conf",
                "echo ==HOTSPOT==",
                "cat /etc/NetworkManager/system-connections/shared-hotspot.nmconnection",
            ],
        )

        def ko_section(name: str) -> str:
            marker = f"=={name}==\n"
            part = ko.split(marker, 1)[1]
            return part.split("\n==", 1)[0].strip()

        shadow_lines = [l for l in ko_section("SHADOW").splitlines() if l.startswith("customuser:")]
        if not shadow_lines or shadow_lines[0].split(":")[1] != "*":
            sys.exit(f"[test] ERROR: expected locked '*' shadow hash for customuser:\n{shadow_lines}")
        sshd_ko = ko_section("SSHD_KEYONLY")
        if "PasswordAuthentication no" not in sshd_ko or "KbdInteractiveAuthentication no" not in sshd_ko:
            sys.exit(f"[test] ERROR: unexpected 90-key-only.conf:\n{sshd_ko}")
        if "psk=wifipass123" not in ko_section("HOTSPOT"):
            sys.exit("[test] ERROR: hotspot PSK missing in key-only image")

    print("[test] image-layers scenario PASSED", file=sys.stderr)


if __name__ == "__main__":
    main()
