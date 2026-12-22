#!/usr/bin/env python3
"""static checks on .github/workflows/release.yml to catch release bugs precommit."""

import os
import pathlib
import re
import shutil
import subprocess
import tempfile
import unittest

REPO = pathlib.Path(__file__).resolve().parents[2]
WORKFLOW = REPO / ".github/workflows/release.yml"
RELEASE_NOTES = REPO / ".github/release-notes.md"
MISE_CONFIG = REPO / ".mise.toml"
BUILD_RS = REPO / "build.rs"
MAIN_RS = REPO / "src/main.rs"
MAKEFILE = REPO / "Makefile"
BUMP_SCRIPT = REPO / "scripts/bump.py"
SHA_USES = re.compile(r"^\s*-?\s*uses:\s*([^\s#]+)")
FULL_SHA = re.compile(r"^[^@]+@[0-9a-f]{40}$")
BAD_TAG_GLOB = re.compile(r"v\[0-9\]\+")
LOCAL_PATH = re.compile(r"/(?:home|Users)/[A-Za-z0-9._-]+")
MAKE_TARGET_RE = re.compile(r"^([A-Za-z0-9_.-]+)\s*:(?!=)")
CORE_MAKE_TARGETS = (
    "build",
    "lint",
    "test",
    "test-e2e",
    "precommit",
    "bump",
    "release",
    "clean",
    "clean-intermediates",
)


class ReleaseWorkflowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = WORKFLOW.read_text(encoding="utf-8")

    def test_exists_and_ascii(self):
        self.assertTrue(WORKFLOW.is_file())
        self.assertTrue(self.text.isascii(), "workflow must be ASCII only")
        self.assertIsNone(LOCAL_PATH.search(self.text), "workflow must not contain local home paths")

    def test_tag_glob_has_no_regex_plus(self):
        top = self.text.split("\njobs:", 1)[0]
        self.assertIsNone(
            BAD_TAG_GLOB.search(top),
            "github actions tag filters use glob syntax, not regex '+'",
        )
        self.assertIn("v[0-9]*.[0-9]*.[0-9]*", top)

    def test_actions_pinned_to_full_sha(self):
        uses = [
            m.group(1)
            for line in self.text.splitlines()
            if (m := SHA_USES.match(line))
        ]
        self.assertTrue(uses, "expected at least one uses: step")
        for ref in uses:
            self.assertRegex(ref, FULL_SHA, f"action not pinned to 40-char sha: {ref}")

    def test_concurrency_and_least_privilege(self):
        self.assertIn("cancel-in-progress: false", self.text)
        # top-level permissions must be read-only (write belongs only on publish)
        top = self.text.split("\njobs:", 1)[0]
        self.assertIn("contents: read", top)
        self.assertNotIn("contents: write", top)

    def test_no_workflow_level_secrets(self):
        top = self.text.split("\njobs:", 1)[0]
        self.assertNotIn("secrets.", top, "scope secrets to individual steps, not workflow env")

    def test_uses_gh_release_and_checksums(self):
        self.assertNotIn("softprops/action-gh-release", self.text)
        self.assertIn("gh release create", self.text)
        self.assertIn("--verify-tag", self.text)
        self.assertIn("--generate-notes", self.text)
        self.assertIn("SHA256SUMS", self.text)

    def test_release_notes_and_reap_installability(self):
        self.assertTrue(RELEASE_NOTES.is_file(), ".github/release-notes.md must exist")
        notes = RELEASE_NOTES.read_text(encoding="utf-8")
        self.assertTrue(notes.isascii(), "release notes must be ASCII only")
        self.assertIsNone(LOCAL_PATH.search(notes), "release notes must not contain local home paths")
        self.assertIn("## install", notes)
        self.assertIn("reap install github.com/khimaros/raspi-provision", notes)
        self.assertIn("SHA256SUMS", notes)
        self.assertIn("## quick start", notes)
        # publish job must checkout repo and prepend .github/release-notes.md above --generate-notes
        publish = self.text.split("\n  publish:", 1)[1]
        self.assertIn("actions/checkout@", publish)
        self.assertIn(".github/release-notes.md", publish)
        self.assertIn('--notes "$(cat .github/release-notes.md)" --generate-notes', publish)
        # reap-compatible linux tar.gz asset naming
        self.assertIn('name="raspi-provision-${GITHUB_REF_NAME}-${{ matrix.target }}"', self.text)
        self.assertIn('tar -C dist -czf "dist/${name}.tar.gz" "${name}"', self.text)

    def test_canonical_makefile_targets_and_mise_pins(self):
        mf_text = MAKEFILE.read_text(encoding="utf-8")
        targets = {
            m.group(1)
            for line in mf_text.splitlines()
            if (m := MAKE_TARGET_RE.match(line))
        }
        missing = [t for t in CORE_MAKE_TARGETS if t not in targets]
        self.assertFalse(missing, f"Makefile missing canonical targets: {missing}")
        self.assertRegex(mf_text, r"(?m)^release:\s*build\b", "release must depend on build")
        self.assertRegex(mf_text, r"(?m)^precommit:\s*.*\blint\b.*\btest\b", "precommit must run lint and test")
        mise_text = MISE_CONFIG.read_text(encoding="utf-8")
        self.assertRegex(mise_text, r'(?m)^rust\s*=\s*"[0-9]+\.[0-9]+\.[0-9]+"')
        self.assertRegex(mise_text, r'(?m)^python\s*=\s*"[0-9]+\.[0-9]+\.[0-9]+"')

    def test_cargo_build_locked_remapped_and_static_musl(self):
        self.assertTrue(MISE_CONFIG.is_file(), ".mise.toml must pin rust")
        self.assertIn('MISE_AUTO_INSTALL: "0"', self.text)
        self.assertIn("install_args: rust", self.text)
        self.assertIn("x86_64-unknown-linux-musl", self.text)
        self.assertIn("aarch64-unknown-linux-musl", self.text)
        self.assertIn("rust-lld", self.text)
        self.assertIn("-C link-self-contained=yes", self.text)
        self.assertIn("--locked", self.text)
        self.assertIn("--remap-path-prefix", self.text)

    def test_manifest_version_matches_tag(self):
        self.assertIn("GITHUB_REF_NAME#v", self.text, "check job must verify manifest version == tag")
        self.assertIn("Cargo.toml", self.text, "check job must read Cargo.toml version")

    def test_no_build_rs_version_override(self):
        self.assertNotIn("APP_VERSION", BUILD_RS.read_text(encoding="utf-8"))
        self.assertNotIn("APP_VERSION", MAIN_RS.read_text(encoding="utf-8"))

    def test_bump_target_and_helper(self):
        self.assertIn("\nbump:", MAKEFILE.read_text(encoding="utf-8"))
        self.assertTrue(BUMP_SCRIPT.is_file(), "scripts/bump.py must exist")
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp) / "repo"
            root.mkdir()
            empty_cargo_home = pathlib.Path(tmp) / "empty-cargo-home"
            empty_cargo_home.mkdir()
            env = dict(os.environ, CARGO_HOME=str(empty_cargo_home))
            shutil.copy2(REPO / "Cargo.toml", root / "Cargo.toml")
            shutil.copy2(REPO / "Cargo.lock", root / "Cargo.lock")
            orig_lock = (root / "Cargo.lock").read_text(encoding="utf-8")

            # default minor bump resets patch to 0 and works with an empty CARGO_HOME
            (root / "Cargo.toml").write_text(
                (root / "Cargo.toml").read_text(encoding="utf-8").replace('version = "0.1.0"', 'version = "0.9.6"', 1),
                encoding="utf-8",
            )
            res = subprocess.run(
                ["python3", str(BUMP_SCRIPT), "--root", str(root)],
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn('version = "0.10.0"', (root / "Cargo.toml").read_text(encoding="utf-8"))
            updated_lock = (root / "Cargo.lock").read_text(encoding="utf-8")
            self.assertIn('name = "raspi-provision"\nversion = "0.10.0"', updated_lock)
            self.assertEqual(
                updated_lock,
                orig_lock.replace('name = "raspi-provision"\nversion = "0.1.0"', 'name = "raspi-provision"\nversion = "0.10.0"', 1),
                "only the local workspace [[package]] block in Cargo.lock should change",
            )
            self.assertIn('git commit -am "release v0.10.0" && git tag v0.10.0', res.stdout)

            # patch, major, and explicit version overrides
            subprocess.run(["python3", str(BUMP_SCRIPT), "--root", str(root), "--level", "patch"], env=env, check=True, stdout=subprocess.DEVNULL)
            self.assertIn('version = "0.10.1"', (root / "Cargo.toml").read_text(encoding="utf-8"))
            subprocess.run(["python3", str(BUMP_SCRIPT), "--root", str(root), "--level", "major"], env=env, check=True, stdout=subprocess.DEVNULL)
            self.assertIn('version = "1.0.0"', (root / "Cargo.toml").read_text(encoding="utf-8"))
            subprocess.run(["python3", str(BUMP_SCRIPT), "--root", str(root), "--version", "2.3.4"], env=env, check=True, stdout=subprocess.DEVNULL)
            self.assertIn('version = "2.3.4"', (root / "Cargo.toml").read_text(encoding="utf-8"))
            self.assertIn('name = "raspi-provision"\nversion = "2.3.4"', (root / "Cargo.lock").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
