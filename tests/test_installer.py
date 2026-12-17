from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import tests.context  # noqa: F401
from snowbreak_launcher.installer import setup_or_update, mod_folder_warnings, uncensor_file_status
from snowbreak_launcher.models import GitHubAsset, GitHubRelease, InstallInfo, LauncherState
from snowbreak_launcher.progress import OperationCancelled
from snowbreak_launcher.github_client import ReleaseError


def digest(value):
    return hashlib.sha256(value).hexdigest()


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        game = self.root / "game"
        paks = game / "Game" / "Content" / "Paks"
        paks.mkdir(parents=True)
        self.install = InstallInfo("Steam", game, paks, paks / "~ix", game / "localization.txt")
        self.install.localization_path.write_text("localization = 1\n")
        self.install.ix_folder.mkdir()
        (self.install.ix_folder / "one.pak").write_bytes(b"old")
        self.state = LauncherState(installed_release="old", installed_files={"one.pak": digest(b"old")})
        self.release = GitHubRelease("new", "", (GitHubAsset("one.pak", 3, digest(b"new"), "url"),))
        self.save = patch("snowbreak_launcher.installer.save_state").start()
        self.addCleanup(patch.stopall)

    def download(self, asset, target, **kwargs):
        target.write_bytes(b"new")

    def run_setup(self, release=None, **kwargs):
        with patch("snowbreak_launcher.installer.download_asset", side_effect=self.download):
            return setup_or_update(self.install, self.state, release=release or self.release, **kwargs)

    def test_update_retains_full_old_folder_in_backup(self):
        nested = self.install.ix_folder / "nested"
        nested.mkdir()
        (nested / "untracked").write_bytes(b"data")
        self.run_setup()
        self.assertEqual((self.install.ix_folder / "one.pak").read_bytes(), b"new")
        backup, = (self.root / "SBUL-Backups").glob("*/previous")
        self.assertEqual((backup / "nested" / "untracked").read_bytes(), b"data")
        self.assertEqual((backup / "one.pak").read_bytes(), b"old")
        self.assertEqual(self.state.installed_release, "new")

    def test_cleanup_only_has_no_download(self):
        (self.install.ix_folder / "one.pak").write_bytes(b"new")
        (self.install.ix_folder / "obsolete").mkdir()
        with patch("snowbreak_launcher.installer.download_asset") as download:
            setup_or_update(self.install, self.state, release=self.release)
        download.assert_not_called()
        self.assertFalse((self.install.ix_folder / "obsolete").exists())
        self.assertTrue(list((self.root / "SBUL-Backups").glob("*/previous/obsolete")))

    def test_noop_makes_no_backup(self):
        (self.install.ix_folder / "one.pak").write_bytes(b"new")
        with patch("snowbreak_launcher.installer.download_asset") as download:
            setup_or_update(self.install, self.state, release=self.release)
        download.assert_not_called()
        self.assertFalse((self.root / "SBUL-Backups").exists())

    def test_bad_release_does_not_touch_files(self):
        for release in (GitHubRelease("", "", self.release.assets), GitHubRelease("tag", "", ()),
                        GitHubRelease("tag", "", (GitHubAsset("../bad.pak", 0, digest(b"a"), ""),)),
                        GitHubRelease("tag", "", (self.release.assets[0], self.release.assets[0]))):
            with self.subTest(release=release), self.assertRaises(ReleaseError):
                self.run_setup(release)
        self.assertEqual((self.install.ix_folder / "one.pak").read_bytes(), b"old")

    def test_bad_download_and_cancel_do_not_change_live(self):
        with patch("snowbreak_launcher.installer.download_asset", side_effect=lambda a, p, **kw: p.write_bytes(b"bad")):
            with self.assertRaises(ReleaseError):
                setup_or_update(self.install, self.state, release=self.release)
        with self.assertRaises(OperationCancelled):
            self.run_setup(cancel_check=lambda: True)
        self.assertEqual((self.install.ix_folder / "one.pak").read_bytes(), b"old")
        self.assertEqual(self.state.installed_release, "old")

    def test_save_failure_rolls_back_folder_and_state(self):
        self.install.localization_path.write_bytes(b"localization = 0\r\n")
        self.save.side_effect = OSError("save failed")
        with self.assertRaises(OSError):
            self.run_setup()
        self.assertEqual((self.install.ix_folder / "one.pak").read_bytes(), b"old")
        self.assertEqual(self.state.installed_release, "old")
        self.assertEqual(self.state.installed_files, {"one.pak": digest(b"old")})
        self.assertEqual(self.install.localization_path.read_bytes(), b"localization = 0\r\n")

    def test_unchanged_and_changed_assets_and_legacy_state(self):
        (self.install.ix_folder / "keep.pak").write_bytes(b"keep")
        release = GitHubRelease("new", "", (GitHubAsset("keep.pak", 4, digest(b"keep"), "url"),
                                            self.release.assets[0]))
        self.state = LauncherState(static_asset_pack={"legacy": True})
        with patch("snowbreak_launcher.installer.download_asset", side_effect=self.download) as download:
            setup_or_update(self.install, self.state, release=release)
        self.assertEqual(download.call_count, 1)
        self.assertEqual(download.call_args.args[0].name, "one.pak")
        self.assertEqual((self.install.ix_folder / "keep.pak").read_bytes(), b"keep")
        self.assertEqual(self.state.static_asset_pack, {})
        self.assertTrue(list((self.root / "SBUL-Backups").glob("*/previous/one.pak")))

    def test_interrupted_download_leaves_live_and_localization_unchanged(self):
        self.install.localization_path.write_text("localization = 0\n")
        def interrupted(asset, target, **kwargs):
            target.with_suffix(".pak.download").write_bytes(b"partial")
            raise OperationCancelled("cancelled")
        with patch("snowbreak_launcher.installer.download_asset", side_effect=interrupted):
            with self.assertRaises(OperationCancelled):
                setup_or_update(self.install, self.state, release=self.release)
        self.assertEqual(self.install.localization_path.read_text(), "localization = 0\n")
        self.assertEqual((self.install.ix_folder / "one.pak").read_bytes(), b"old")
        self.assertEqual(self.state.installed_release, "old")

    def test_clears_paks_readonly_before_commit(self):
        with patch("snowbreak_launcher.installer.clear_readonly_for_launcher_path") as clear:
            self.run_setup()
        clear.assert_any_call(self.install.paks_root, paks_root=self.install.paks_root)

    def test_fetched_release_and_status(self):
        with patch("snowbreak_launcher.installer.fetch_latest_release", return_value=self.release), \
             patch("snowbreak_launcher.installer.download_asset", side_effect=self.download):
            setup_or_update(self.install, self.state)
        self.assertTrue(uncensor_file_status(self.install.ix_folder, self.state)[0])
        (self.install.paks_root / "other").mkdir()
        self.assertEqual(mod_folder_warnings(self.install.paks_root), ["other"])


if __name__ == "__main__":
    unittest.main()
