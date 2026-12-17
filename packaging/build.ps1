# Run from checkout root with PyInstaller, PySide6 and Pillow installed.
param([string]$Compiler = "makensis.exe")
$ErrorActionPreference = "Stop"
$env:PYTHONPATH = "$PWD"
$py = ".\.venv\Scripts\python.exe"
& $py -B packaging\icon.py
if ($LASTEXITCODE) {throw "Icon creation failed"}
& $py -B -m PyInstaller --onedir --windowed --icon "$PWD\packaging\ROTWORKS.ico" --name ROTWORKS --specpath .work\win16 --workpath .work\win16\work --distpath .work\win16\dist rotworks_desktop.pyw
if ($LASTEXITCODE) {throw "Application build failed"}
& $py -B packaging\manifest.py
if ($LASTEXITCODE) {throw "Manifest failed"}
& $Compiler /V2 packaging\setup.nsi
if ($LASTEXITCODE) {throw "Installer build failed"}
