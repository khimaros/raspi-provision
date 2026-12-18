#!/usr/bin/env python3
# device-free test of `raspi-provision update`: fake ssh/rsync on PATH record each
# remote command, then assert the order. apt lists must be refreshed before the
# depends install, or install fails against stale lists on a long-idle device.

import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
BIN = os.environ.get("BIN", str(REPO / "target/debug/raspi-provision"))
FAKE = '#!/bin/sh\necho "$(basename "$0") $*" >> "$CALL_LOG"\n'


def run_update(tmp: Path, extra_args: list[str] | None = None, check: bool = True) -> tuple[subprocess.CompletedProcess, list[str]]:
    fakebin, project, log = tmp / "bin", tmp / "project", tmp / "calls.log"
    for d in (fakebin, project / "depends", project / "overlay/etc"):
        d.mkdir(parents=True, exist_ok=True)
    for name in ("ssh", "rsync"):
        (fakebin / name).write_text(FAKE)
        (fakebin / name).chmod(0o755)
    (project / "depends/extra").write_text("testpkg\n")
    (project / "overlay/etc/marker").write_text("x\n")
    if log.exists():
        log.unlink()
    env = dict(os.environ, PATH=f"{fakebin}:{os.environ['PATH']}", CALL_LOG=str(log), ADDRESS="192.0.2.1")
    proc = subprocess.run(
        [BIN, "-C", str(project), "update", *(extra_args or [])],
        env=env,
        check=check,
        cwd=tmp,
        capture_output=True,
        text=True,
    )
    calls = log.read_text().splitlines() if log.exists() else []
    return proc, calls


def index_of(calls: list[str], needle: str) -> int:
    for i, c in enumerate(calls):
        if needle in c:
            return i
    sys.exit(f"[test] ERROR: no call matching '{needle}' in:\n" + "\n".join(calls))


def main() -> None:
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        _, calls = run_update(tmp)
        print("\n".join(f"[test] call: {c}" for c in calls), file=sys.stderr)
        order = [index_of(calls, n) for n in ("rsync ", "apt-get update", "apt-get -y install", "apt-get -y full-upgrade")]
        if order != sorted(order):
            sys.exit("[test] ERROR: maintain-update scenario FAILED: want rsync, update, install, full-upgrade")
        if "testpkg" not in calls[order[2]]:
            sys.exit("[test] ERROR: maintain-update scenario FAILED: project depends not installed")

        # extra --overlay and --depends layers are pushed in order and merged into apt install
        extra_ov = tmp / "stage/files"
        extra_dep = tmp / "stage/depends"
        (extra_ov / "etc").mkdir(parents=True)
        extra_dep.mkdir(parents=True)
        (extra_ov / "etc/extra").write_text("y\n")
        (extra_dep / "stage").write_text("stagepkg\n")
        _, calls2 = run_update(tmp, ["--overlay", str(extra_ov), "--depends", str(extra_dep)])
        rsync_calls = [c for c in calls2 if c.startswith("rsync ")]
        if len(rsync_calls) != 2 or "overlay/" not in rsync_calls[0] or f"{extra_ov}/" not in rsync_calls[1]:
            sys.exit(f"[test] ERROR: expected project overlay then extra --overlay rsync, got: {rsync_calls}")
        install_call = calls2[index_of(calls2, "apt-get -y install")]
        if "testpkg" not in install_call or "stagepkg" not in install_call:
            sys.exit(f"[test] ERROR: expected both testpkg and stagepkg in install call: {install_call}")

        # missing explicit --overlay or --depends fails cleanly before any remote call
        bad_ov, bad_calls = run_update(tmp, ["--overlay", str(tmp / "nope")], check=False)
        if bad_ov.returncode == 0 or bad_calls:
            sys.exit(f"[test] ERROR: expected failure for missing --overlay, rc={bad_ov.returncode}, calls={bad_calls}")
        bad_dep, bad_calls2 = run_update(tmp, ["--depends", str(tmp / "nope")], check=False)
        if bad_dep.returncode == 0 or bad_calls2:
            sys.exit(f"[test] ERROR: expected failure for missing --depends, rc={bad_dep.returncode}, calls={bad_calls2}")
    print("[test] maintain-update scenario PASSED", file=sys.stderr)


if __name__ == "__main__":
    main()
