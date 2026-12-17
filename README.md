# Snowbreak Uncensor Launcher

For support, ideas or questions join the Snowbreak Global Discord server: https://discord.com/invite/snowbreak-global

A small Windows launcher for installing and updating Snowbreak: Containment Zone uncensor files.

It detects your Snowbreak install, sets the hidden localization switch, manages the `Game\Content\Paks\~ix` mod folder, downloads the current uncensor files, and can launch the game afterward.

Mod downloads come from [TashiDevs/Snowbreak-AntiAmend](https://github.com/TashiDevs/Snowbreak-AntiAmend/releases/latest), our fork of [ahalpha’s original mod](https://github.com/ahalpha/Snowbreak-AnitAmend).

![Screenshot of the app](assets/images/sceenshot.png)

## Download

Close Snowbreak, download [SnowbreakUncensorLauncher.exe](https://github.com/TashiDevs/scz-uncensor-launcher/releases/latest/download/SnowbreakUncensorLauncher.exe) and run it. Choose **Install** or **Update**, then **Launch**. If all nine current packs are already installed and localization is enabled, you can launch immediately.

For manual installation, follow the [AntiAmend download instructions](https://github.com/TashiDevs/Snowbreak-AntiAmend/releases/latest). Keep all official game files installed.

Windows may warn about the EXE because it is a fresh unsigned community build. The launcher does not need administrator rights.

## What It Changes

The launcher sets `localization = 1` in `localization.txt` and manages the entire `Game\Content\Paks\~ix` folder. Keep other mods in separate folders.

Before replacing a nonempty `~ix`, SBUL verifies the new packs and moves the old folder to `SBUL-Backups\sbul-…\previous` beside the game directory. This also clears untracked files from old installs. To recover them, close the game and copy the files you need from that backup. **Uninstall** removes everything in the active `~ix` after confirmation.

## Run From Source

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe -m snowbreak_launcher
```

## Build EXE

```powershell
.\build_exe.ps1
```

The EXE is created at:

```text
dist\SnowbreakUncensorLauncher.exe
```

## License

GPL-3.0. See `LICENSE`.
