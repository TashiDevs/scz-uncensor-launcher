from __future__ import annotations

import re
import shutil
import tempfile
from dataclasses import replace
from pathlib import Path

from .config import append_log, atomic_write, save_state
from .constants import MANAGED_FOLDER_NAME
from .detection import validate_ix_folder
from .github_client import ReleaseError, download_asset, fetch_latest_release, file_sha256
from .localization import ensure_localization_enabled
from .models import GitHubAsset, GitHubRelease, InstallInfo, LauncherState
from .permissions import clear_readonly_for_launcher_path
from .progress import ProgressEvent, WeightedProgress


def _is_reparse(path: Path) -> bool:
    if path.is_symlink():
        return True
    try:
        return bool(path.lstat().st_file_attributes & 0x400)
    except AttributeError:
        return False
    except FileNotFoundError:
        return False


def _validate_release(release: GitHubRelease) -> None:
    if not release.tag_name or not release.tag_name.strip() or not release.assets:
        raise ReleaseError("Release is missing a tag or PAK assets.")
    seen = set()
    for asset in release.assets:
        name = asset.name
        if (not name or name in (".", "..") or "/" in name or "\\" in name
                or Path(name).name != name or ":" in name or not name.lower().endswith(".pak")
                or name.casefold() in seen or not re.fullmatch(r"[a-fA-F0-9]{64}", asset.sha256)):
            raise ReleaseError(f"Invalid or duplicate release asset: {name!r}")
        seen.add(name.casefold())


def _activate(install: InstallInfo, state: LauncherState, updated: LauncherState) -> None:
    switch = install.localization_path
    if _is_reparse(switch):
        raise ValueError("Refusing to edit a linked localization file.")
    original = switch.read_bytes() if switch.is_file() else None
    message = ensure_localization_enabled(switch)
    try:
        append_log(message)
        save_state(updated)
    except Exception:
        if original is None:
            switch.unlink(missing_ok=True)
        elif switch.read_bytes() != original:
            atomic_write(switch, original)
        raise
    state.installed_release = updated.installed_release
    state.installed_files = updated.installed_files
    state.static_asset_pack = {}


def setup_or_update(
    install: InstallInfo,
    state: LauncherState,
    progress: callable | None = None,
    cancel_check: callable | None = None,
    *,
    release: GitHubRelease | None = None,
) -> LauncherState:
    reporter = WeightedProgress(progress, cancel_check)
    _progress(progress, "Checking latest uncensor release...", 0.02)
    reporter.check_cancelled()
    release = release if release is not None else fetch_latest_release()
    _validate_release(release)
    if not install.paks_root.is_dir():
        raise FileNotFoundError(f"Paks folder does not exist: {install.paks_root}")
    if _is_reparse(install.paks_root) or _is_reparse(install.ix_folder):
        raise ValueError("Refusing to replace a reparse point.")
    validate_ix_folder(install.paks_root, install.ix_folder)
    if install.ix_folder.exists() and not install.ix_folder.is_dir():
        raise ValueError("Managed path is not a folder.")

    for asset in release.assets:
        if _is_reparse(install.ix_folder / asset.name):
            raise ValueError(f"Refusing reparse asset: {asset.name}")
    downloads, current = core_assets_needing_download(install.ix_folder, release)
    names = {asset.name for asset in release.assets}
    obsolete = obsolete_managed_items(install.ix_folder, names)
    updated = replace(state, installed_release=release.tag_name,
                      installed_files={asset.name: asset.sha256.lower() for asset in release.assets},
                      static_asset_pack={})
    reporter.check_cancelled()
    if not downloads and not obsolete and install.ix_folder.is_dir():
        _activate(install, state, updated)
        return state

    backup_root = install.game_root.parent / "SBUL-Backups"
    if _is_reparse(backup_root):
        raise ValueError("Backup folder must not be a reparse point.")
    backup_root.mkdir(parents=True, exist_ok=True)
    if backup_root.stat().st_dev != install.paks_root.stat().st_dev:
        raise ValueError("Backup and game folders must be on the same volume.")
    work = Path(tempfile.mkdtemp(prefix="sbul-", dir=backup_root))
    staged = work / "new"
    staged.mkdir()
    backup = work / "previous"
    moved_old = False
    installed_new = False
    retain_work = False
    try:
        total = len(release.assets) + 1
        for index, asset in enumerate(release.assets):
            reporter.step("Download", f"Preparing {asset.name}...", index, total, current_file=asset.name)
            target = staged / asset.name
            if asset.name in current:
                source = install.ix_folder / asset.name
                if _is_reparse(source):
                    raise ValueError(f"Refusing reparse asset: {asset.name}")
                shutil.copy2(source, target)
            else:
                download_asset(asset, target, progress=_download_progress(reporter, index, total),
                               cancel_check=cancel_check)
            if not _file_matches_hash(target, asset.sha256):
                raise ReleaseError(f"SHA-256 mismatch for staged asset: {asset.name}")
        reporter.step("Install", "Installing verified files...", len(release.assets), total)
        clear_readonly_for_launcher_path(install.paks_root, paks_root=install.paks_root)
        # No cancellation checks or progress callbacks during commit and rollback.
        if _is_reparse(install.ix_folder):
            raise ValueError("Refusing to replace a reparse point.")
        if install.ix_folder.exists():
            append_log(f"Previous files backup path: {backup}")
            install.ix_folder.rename(backup)
            moved_old = True
        staged.rename(install.ix_folder)
        installed_new = True
        _activate(install, state, updated)
        if moved_old:
            # Never recursively clean a backup. Only remove an empty directory.
            retain_work = True
            try:
                backup.rmdir()
            except OSError:
                pass
            else:
                retain_work = False
        return state
    except BaseException:
        try:
            if installed_new:
                install.ix_folder.rename(staged)
            if moved_old:
                backup.rename(install.ix_folder)
        except OSError as exc:
            retain_work = True
            raise RuntimeError(f"Rollback failed; recovery files remain in {work}") from exc
        raise
    finally:
        if not retain_work:
            shutil.rmtree(work, ignore_errors=True)


def mod_folder_warnings(paks_root: Path) -> list[str]:
    if not paks_root.exists() or not paks_root.is_dir():
        return []
    warnings: list[str] = []
    try:
        children = list(paks_root.iterdir())
    except OSError:
        return []
    for child in children:
        if not child.is_dir() or child.name.lower() == MANAGED_FOLDER_NAME.lower():
            continue
        warnings.append(child.name)
    return sorted(warnings, key=str.lower)


def obsolete_managed_items(ix_folder: Path, current_release_names: set[str]) -> list[Path]:
    if not ix_folder.exists() or not ix_folder.is_dir() or not current_release_names:
        return []
    current = {name.lower() for name in current_release_names}
    obsolete: list[Path] = []
    try:
        children = list(ix_folder.iterdir())
    except OSError:
        return []
    for item in children:
        if item.is_file() and item.name.lower() in current:
            continue
        obsolete.append(item)
    return sorted(obsolete, key=lambda path: path.name.lower())


def uninstall_all_managed_files(install: InstallInfo, state: LauncherState) -> int:
    validate_ix_folder(install.paks_root, install.ix_folder)
    if _is_reparse(install.paks_root) or _is_reparse(install.ix_folder):
        raise ValueError("Refusing to uninstall through a reparse point.")
    removed = 0
    install.ix_folder.mkdir(parents=True, exist_ok=True)
    for item in install.ix_folder.iterdir():
        if _is_reparse(item):
            if item.is_dir() and not item.is_symlink():
                item.rmdir()
            else:
                item.unlink()
        elif item.is_dir():
            clear_readonly_for_launcher_path(item, ix_folder=install.ix_folder)
            shutil.rmtree(item)
        else:
            clear_readonly_for_launcher_path(item, ix_folder=install.ix_folder)
            item.unlink(missing_ok=True)
        removed += 1
        append_log(f"Uninstalled from ~ix: {item.name}")
    state.installed_release = None
    state.installed_files = {}
    state.static_asset_pack = {}
    save_state(state)
    return removed


def uncensor_file_status(ix_folder: Path, state: LauncherState) -> tuple[bool, list[str]]:
    if not state.installed_release or not state.installed_files:
        return False, []
    present = [
        name
        for name, expected_hash in sorted(state.installed_files.items())
        if Path(name).name == name and ":" not in name and name.lower().endswith(".pak")
        and _file_matches_hash(ix_folder / name, str(expected_hash))
    ]
    return len(present) == len(state.installed_files), present


def reconcile_install(install: InstallInfo, state: LauncherState, release: GitHubRelease | None) -> bool:
    """Recognize manual installs and compare saved and published manifests in one pass."""
    validate_ix_folder(install.paks_root, install.ix_folder)
    if not release or not release.assets:
        return uncensor_file_status(install.ix_folder, state)[0]

    published = {asset.name: asset.sha256 for asset in release.assets}
    actual = {}
    for name in published.keys() | state.installed_files.keys():
        if Path(name).name != name or ":" in name or not name.lower().endswith(".pak"):
            continue
        path = install.ix_folder / name
        if path.is_file() and not _is_reparse(path):
            try:
                actual[name] = file_sha256(path)
            except OSError:
                continue
    if all(actual.get(name) == digest for name, digest in published.items()):
        state.installed_release = release.tag_name
        state.installed_files = published
        state.static_asset_pack = {}
        return True
    return bool(state.installed_release and state.installed_files) and all(
        name in actual and actual[name] == digest for name, digest in state.installed_files.items()
    )


def core_assets_needing_download(ix_folder: Path, release: GitHubRelease) -> tuple[list[GitHubAsset], dict[str, str]]:
    downloads: list[GitHubAsset] = []
    current_hashes: dict[str, str] = {}
    for asset in release.assets:
        target = ix_folder / asset.name
        if target.is_file():
            try:
                actual_hash = file_sha256(target).lower()
            except OSError:
                actual_hash = ""
            if actual_hash == asset.sha256.lower():
                current_hashes[asset.name] = actual_hash
                continue
        downloads.append(asset)
    return downloads, current_hashes


def _download_progress(reporter: WeightedProgress, step: int, total_steps: int) -> callable:
    def report(name: str, downloaded: int, total: int) -> None:
        local = downloaded / total if total else 0.0
        reporter.step(
            "Download",
            f"Downloading {name}",
            step,
            total_steps,
            step_fraction=local,
            current_file=name,
            bytes_downloaded=downloaded,
            bytes_total=total,
        )

    return report


def _progress(progress: callable | None, message: str, fraction: float = 0.0) -> None:
    append_log(message)
    if progress:
        progress(ProgressEvent(phase="Check", message=message, fraction=fraction))


def _file_matches_hash(path: Path, expected_hash: str) -> bool:
    if not path.is_file() or not expected_hash:
        return False
    try:
        return file_sha256(path).lower() == expected_hash.lower()
    except OSError:
        return False
