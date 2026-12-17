from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import tests.context  # noqa: F401
from snowbreak_launcher.models import GitHubAsset, GitHubRelease, InstallInfo, LauncherState
from snowbreak_launcher.update_logic import decide_next_state


class UpdateLogicTests(unittest.TestCase):
    def _install(self) -> InstallInfo:
        root = Path(tempfile.gettempdir()) / "SnowbreakFake"
        return InstallInfo(
            install_type="Standalone",
            game_root=root,
            paks_root=root / "Game" / "Content" / "Paks",
            ix_folder=root / "Game" / "Content" / "Paks" / "~ix",
            localization_path=root / "Game" / "cbjq" / "localization.txt",
        )

    def _release(self, tag: str) -> GitHubRelease:
        return GitHubRelease(tag_name=tag, html_url="https://example.invalid", assets=())

    def test_first_install_when_no_install_detected(self) -> None:
        decision = decide_next_state(LauncherState(), None, None, False)
        self.assertEqual(decision.ui_state, "ready_to_install")
        self.assertEqual(decision.action_label, "Choose Folder")

    def test_installed_current_ready_to_launch(self) -> None:
        state = LauncherState(installed_release="AntiAmend-current")
        decision = decide_next_state(state, self._install(), self._release("AntiAmend-current"), True)
        self.assertEqual(decision.ui_state, "ready_to_launch")
        self.assertEqual(decision.action_label, "Launch")
        self.assertTrue(decision.local_install_complete)

    def test_installed_outdated_ready_to_update(self) -> None:
        state = LauncherState(installed_release="AntiAmend-old")
        decision = decide_next_state(state, self._install(), self._release("AntiAmend-new"), True)
        self.assertEqual(decision.ui_state, "ready_to_update")
        self.assertEqual(decision.action_label, "Update")
        self.assertTrue(decision.local_install_complete)

    def test_tag_match_does_not_hide_added_or_changed_packs(self) -> None:
        state = LauncherState(installed_release="v1", installed_files={"one.pak": "a" * 64})
        for files in ({"one.pak": "b" * 64}, {"one.pak": "a" * 64, "more.pak": "b" * 64}):
            release = GitHubRelease("v1", "", tuple(GitHubAsset(n, 1, h, "") for n, h in files.items()))
            decision = decide_next_state(state, self._install(), release, True)
            self.assertEqual(decision.ui_state, "ready_to_update")

    def test_installed_current_with_obsolete_ix_files_ready_to_update(self) -> None:
        state = LauncherState(installed_release="AntiAmend-current")
        decision = decide_next_state(
            state,
            self._install(),
            self._release("AntiAmend-current"),
            True,
            cleanup_needed=True,
        )
        self.assertEqual(decision.ui_state, "ready_to_update")
        self.assertEqual(decision.action_label, "Update")
        self.assertEqual(decision.reason, "Cleanup needed.")
        self.assertTrue(decision.local_install_complete)

    def test_saved_state_with_missing_core_files_ready_to_install(self) -> None:
        state = LauncherState(installed_release="AntiAmend-current")
        decision = decide_next_state(state, self._install(), self._release("AntiAmend-current"), False)
        self.assertEqual(decision.ui_state, "ready_to_install")
        self.assertEqual(decision.action_label, "Install")
        self.assertFalse(decision.local_install_complete)

    def test_auto_update_flag_is_only_active_for_updates(self) -> None:
        state = LauncherState(installed_release="AntiAmend-old", auto_update_enabled=True)
        decision = decide_next_state(state, self._install(), self._release("AntiAmend-new"), True)
        self.assertTrue(decision.should_auto_update)


if __name__ == "__main__":
    unittest.main()
