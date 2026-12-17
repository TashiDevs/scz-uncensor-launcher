# Snowbreak Uncensor Launcher

[Download for Windows](https://github.com/TashiDevs/scz-uncensor-launcher/releases/latest/download/SnowbreakUncensorLauncher.exe) · [Manual install](https://github.com/TashiDevs/Snowbreak-AntiAmend/releases/latest) · [Discord](https://discord.com/invite/snowbreak-global)

Close Snowbreak and run the launcher. Choose **Install** or **Update**, then **Launch**.

![Snowbreak Uncensor Launcher](assets/images/sceenshot.png)

SBUL sets `localization = 1` and manages the entire `Game\Content\Paks\~ix` folder. Keep other mods separate. **Uninstall** clears `~ix`.

Before replacing `~ix`, SBUL backs it up in `SBUL-Backups\sbul-…\previous` beside the game directory. Close the game before restoring files.

<details>
<summary>Run or build from source</summary>

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe -m snowbreak_launcher
```

Run `.\build_exe.ps1` to build `dist\SnowbreakUncensorLauncher.exe`.

</details>

[GPL-3.0](LICENSE) · [Changelog](CHANGELOG.md)
