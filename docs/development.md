# Development and packaging

Run from the repository root on Windows. The development configuration uses Python 3.14 x64. The Python distribution uses the normalized prerelease version `0.1.16b1`. The desktop and installer display 0.1.16 Beta.

## Verify a checkout

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[desktop,test,bundle]"
.\.venv\Scripts\python.exe -B -m pytest -q -rs -p no:cacheprovider
```

Tests use disposable folders under `.work`. A test that creates a physical symbolic link can skip on Windows accounts lacking that privilege. Run repair tests under ordinary Windows permissions. Record any failure to lock a directory and stop release validation until it is understood.

## Build a local Windows installer

Use a fresh checkout. Install NSIS and pass the full path to its compiler if it is outside PATH. Run the verification commands first.

```powershell
.\packaging\build.ps1 -Compiler "C:\Program Files (x86)\NSIS\makensis.exe"
```

The script renders an application icon, builds a PyInstaller folder, generates an uninstall manifest, then compiles an unsigned per-user installer. Do not commit generated files. Review the exact packaged dependencies, license notices, and redistribution requirements separately before distributing any binary.

## Before sharing

Use synthetic files for screenshots. Never submit private logs, reports, game data, launcher profiles, backup journals, credentials or workspace paths. A useful issue includes the application version, a minimal reproduction and expected versus actual results. Report any possible data loss before retrying an edit.
